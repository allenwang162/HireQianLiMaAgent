# HireQianLiMa development roadmap

The [living product requirements](requirements.md) specify the canonical expected behavior, stable requirement IDs, acceptance criteria and verification states. This roadmap tracks delivery order; update both documents when requirements or milestones change, following the requirements change-management procedure.

## Completed in initial foundation
- Local FastAPI upload UI and endpoint for base PDF/DOCX resumes.
- Private, immutable base versions and persistent active-version pointer.
- Environment template, Git ignore rules, and synthetic tests.
- Local-only development setup; not a production-ready deployment.

## Phase 1 implementation progress

- Implemented Python module launcher, typed career preferences, reviewed resume candidate facts, revisioned answer bank, LangGraph read-only chat, optional OpenAI adapter and metadata-only LangSmith opt-in.
- SQLite is the chosen primary private embedded datastore for development and installed desktop releases. SQLAlchemy retains the previously tested PostgreSQL 16.2 adapter only as an optional legacy compatibility extra. Standard install needs no separate database.
- Fresh Python installation and synthetic API/HTTP tests verified; see [Phase 1 foundation evidence](phase1-foundation.md). Remaining: validate Mac launch/packaging and live integrations if owner enables them, future migrations, downstream matching/answer applicability, usage accounting and long-running workflow checkpoints.

## Next milestones

**Mac-first distribution and startup (INS-001–011):** Python module launcher is implemented; next establish a macOS app/installer packaging spike and clean-machine smoke test for the current foundation. Package each subsequent feature's dependencies and add guided first-run setup. The installed user must not separately install developer tools, Python, Docker or a database. Validate upgrade/data preservation and release signing/notarization before full public distribution. Windows PC packaging follows the verified macOS delivery.

1. Finish platform validation and Phase 1 remaining criteria; build on the new LangGraph chat, reviewed career profile and approved answer storage.
2. Job discovery adapters (Greenhouse, Lever, Ashby, authorized feeds/alerts), verification, matching, deduplication, tracking dashboard, scheduler.
3. Resume parsing, reviewed career facts, retrieval, job-specific tailoring, factual validation and document export.
4. Permitted browser application automation, approval gates, field validation, upload, safe submission and reconciliation.
5. Gmail read-only OAuth integration, confirmations, interview/rejection tracking, durable recovery and notifications.
6. Authentication, PII-safe tracing, encrypted storage and backups, malware scanning, evaluation, testing, complete versioned macOS installer and safe upgrades, then Windows PC installer. Validate platform compatibility and clean-machine installation; cloud deployment remains optional.

## Proposed stack
Python, FastAPI, LangChain/LangGraph, LangSmith, embedded SQLite, SQLAlchemy/versioned migrations, Pydantic, APScheduler with persistent workers, Playwright, Gmail API, python-docx/PyMuPDF/LibreOffice and React/TypeScript for the full dashboard.

SQLite is the owner-approved default; future checkpoints, job records and agent schedules must be designed for the local single-owner database. Consider SQLite-native search or local retrieval only when needed; no pgvector or external database service is required. Other decisions remain subject to testing and user review. No real resumes, secrets or personal data belong in this public repository.
