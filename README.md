# HireQianLiMaAgent

Python-first personal job hunter. Initial foundation: secure local configuration and base resume intake.

## Project documentation

- [Living product requirements](docs/requirements.md) — scope, stable requirement IDs, acceptance criteria, current implementation status and revision history.
- [Engineering harness](AGENTS.md) — repository-wide agent instructions, security, architecture and quality rules.
- [Delivery roadmap](docs/roadmap.md) — implementation milestones.
- [Resume workflow](docs/resume-workflow.md) — base resume and tailoring design.

## Desktop installation (planned)

HireQianLiMa will be a downloadable desktop application, starting with macOS and later Windows PC. The installer will supply the local Python runtime and required application/service dependencies, without requiring a separate developer toolchain. First-run setup will guide configuration and authorization of optional online services. No installer is published or verified yet; see [INS-001–011](docs/requirements.md#58-desktop-installation-and-local-launch-ins).

## Local development

Python 3.11+ is required for development. The target simplified command is `python -m hireqianlima` after initializing the development environment (INS-003); this entry point is planned, not implemented. Use the existing foundation launch steps below in the meantime.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env
chmod 600 .env
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 to upload a PDF or DOCX and activate it as the base resume. New uploads create independent versions; they do not overwrite old documents. The agent will use the active base version for job-specific tailoring once that workflow is implemented.

## Privacy

The repository is public by design. Only source code, tests, docs, and placeholder configuration belong in Git. Real secrets are in a local ignored `.env`. All resume versions and metadata default to the ignored `.private/` directory; for stronger separation, set `PRIVATE_DATA_DIR` to a dedicated absolute path outside the repo. Never store real user profiles, email contents, application records, generated resumes, browser session state or database backups in tracked paths.

The local UI is intended for a single trusted user on loopback only. Do not expose it over your LAN or the internet before implementing authenticated access, HTTPS, request-body limits and malware scanning. Basic file format checks are not malware scanning. Keep tracing off until payload redaction and consent are configured. File permissions restrict local access but do not encrypt data at rest; use OS disk encryption and encrypted backups. Git ignore does not protect previously tracked files or prevent forced adds. Review `git diff --cached` before every commit and rotate any exposed secret.

## Tests

```bash
pip install -e '.[test]'
python -m unittest discover -s tests -v
```
