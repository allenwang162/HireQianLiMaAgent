"""Local-only conservative resume candidate extraction; every line is unverified."""
from pathlib import Path
from zipfile import ZipFile
from defusedxml.ElementTree import fromstring
from pypdf import PdfReader


def candidates(path: Path, limit: int = 50, preserve: bool = False) -> list[tuple[str, str]]:
    lines = []
    if path.suffix == ".pdf":
        reader = PdfReader(path)
        if reader.is_encrypted or len(reader.pages) > 20:
            raise ValueError("Use an unlocked resume of at most 20 pages.")
        for i, page in enumerate(reader.pages, 1):
            lines.extend((line, f"page {i}") for line in (page.extract_text() or "").splitlines())
    elif path.suffix == ".docx":
        with ZipFile(path) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > 2_000_000:
                raise ValueError("DOCX text is too large.")
            root = fromstring(archive.read(info))
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        for i, paragraph in enumerate(root.iter(ns + "p"), 1):
            lines.append(("".join(t.text or "" for t in paragraph.iter(ns + "t")), f"paragraph {i}"))
    else:
        raise ValueError("Unsupported resume format.")
    seen = set()
    result = []
    for line, locator in lines:
        clean = " ".join(line.split())
        if preserve and len(clean) > 4000:
            raise ValueError("Paragraph too long.")
        if (preserve and clean) or (3 <= len(clean) <= 2000 and clean not in seen):
            seen.add(clean)
            result.append((clean, locator))
        if len(result) >= limit:
            break
    return result
