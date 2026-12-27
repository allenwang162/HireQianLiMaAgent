# HireQianLiMa development roadmap

The [living product requirements](requirements.md) specify the canonical expected behavior, stable requirement IDs, acceptance criteria and verification states. This roadmap tracks delivery order; update both documents when requirements or milestones change, following the requirements change-management procedure.

## Completed in initial foundation
- Local FastAPI upload UI and endpoint for base PDF/DOCX resumes.
- Private, immutable base versions and persistent active-version pointer.
- Environment template, Git ignore rules, and synthetic tests.
- Local-only development setup; not a production-ready deployment.

## Next milestones
1. LangGraph and optional LangSmith integration; persistent career profile, schema and approved answer bank.
2. Job discovery adapters (Greenhouse, Lever, Ashby, authorized feeds/alerts), verification, matching, deduplication, tracking dashboard, scheduler.
3. Resume parsing, reviewed career facts, retrieval, job-specific tailoring, factual validation and document export.
4. Permitted browser application automation, approval gates, field validation, upload, safe submission and reconciliation.
5. Gmail read-only OAuth integration, confirmations, interview/rejection tracking, durable recovery and notifications.
6. Authentication, PII-safe tracing, encrypted storage and backups, malware scanning, evaluation, testing and deployment.

## Proposed stack
Python, FastAPI, LangChain/LangGraph, LangSmith, PostgreSQL, SQLAlchemy/Alembic, Pydantic, optional pgvector, APScheduler with persistent workers, Playwright, Gmail API, python-docx/PyMuPDF/LibreOffice and React/TypeScript for the full dashboard.

Decisions remain subject to testing and user review. No real resumes, secrets or personal data belong in this public repository.
