"""Private, immutable base-resume versions and an atomic active-version pointer."""
from __future__ import annotations

import json
import os
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

MAX_BYTES = 10 * 1024 * 1024


def _private_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name == "posix":
        path.chmod(0o700)


def _atomic_write(path: Path, data: bytes) -> None:
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


class ResumeStore:
    def __init__(self, private_root: Path):
        self.root = private_root.resolve() / "resumes"
        self.versions = self.root / "base"
        _private_dir(private_root.resolve())
        _private_dir(self.root)
        _private_dir(self.versions)
        self.pointer = self.root / "active.json"

    @staticmethod
    def validate_file(filename: str, content: bytes):
        name = Path(filename.replace("\\", "/")).name
        suffix = Path(name).suffix.lower()
        if not content or len(content) > MAX_BYTES:
            raise ValueError("Resume must be nonempty and at most 10 MiB.")
        if suffix == ".pdf":
            if not content.startswith(b"%PDF-"):
                raise ValueError("Invalid PDF header.")
        elif suffix == ".docx":
            try:
                with zipfile.ZipFile(BytesIO(content)) as archive:
                    if not {"[Content_Types].xml", "word/document.xml"}.issubset(archive.namelist()):
                        raise ValueError("Invalid DOCX structure.")
            except zipfile.BadZipFile as exc:
                raise ValueError("Invalid DOCX file.") from exc
        else:
            raise ValueError("Only PDF and DOCX resumes are accepted.")

        return name, suffix

    def upload(self, filename: str, content: bytes) -> dict:
        name, suffix = self.validate_file(filename, content)
        version_id = uuid.uuid4().hex
        version_dir = self.versions / version_id
        _private_dir(version_dir)
        document = version_dir / f"resume{suffix}"
        _atomic_write(document, content)
        record = {
            "id": version_id,
            "replacement": self.pointer.exists(),
            "original_filename": name,
            "format": suffix[1:],
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
            "size": len(content),
        }
        _atomic_write(version_dir / "metadata.json", json.dumps(record).encode())
        _atomic_write(self.pointer, json.dumps({"id": version_id}).encode())
        return record

    def active(self) -> dict | None:
        if not self.pointer.exists():
            return None
        version_id = json.loads(self.pointer.read_text())["id"]
        if uuid.UUID(hex=version_id).hex != version_id:
            raise ValueError("Invalid active resume ID.")
        return json.loads((self.versions / version_id / "metadata.json").read_text())

    def active_document(self) -> Path | None:
        record = self.active()
        if record is None:
            return None
        suffix = record["format"]
        if suffix not in {"pdf", "docx"}:
            raise ValueError("Invalid stored resume format.")
        return self.versions / record["id"] / f"resume.{suffix}"
