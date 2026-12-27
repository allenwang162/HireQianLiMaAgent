# Phase 1 — Agent foundation

## Scope and architecture

- `hireqianlima/__main__.py`: loopback-only Python launcher, delegates to the existing FastAPI backend.
- `backend/config.py`: explicit offline/OpenAI choice, private data location, database URL, cloud context consent and tracing opt-in.
- `backend/database.py`: SQLAlchemy Core schema v1 (profile, versioned evidence/answer records, chat turns). SQLite in the private data directory is the primary datastore in all standard modes. The prior PostgreSQL URL support uses the optional legacy `postgres` package extra and remains explicitly configured; the two stores are not synchronized.
- `backend/schemas.py`: validated career preferences, evidence, review and chat contracts.
- `backend/extraction.py`: conservative local extraction of up to 50 candidate text lines from a text-based PDF or DOCX. Sources record the immutable resume ID and page/paragraph; all are pending. No OCR and no automatic approval.
- `backend/chat_workflow.py`: LangGraph START → load_context → respond → END. Read-only workflow; approved evidence only, typed response, one locally persisted turn after completion. Offline response is deterministic; optional OpenAI via LangChain. No application/browser/email tools. Chat turns are retained in the domain database; LangGraph durable checkpoints for long-running applications are not yet implemented.
- `backend/main.py` and `dashboard.py`: local REST endpoints and browser dashboard; mutation origin check, bounded field inputs and generic validation errors.

## Database and persistence

Schema version 1 bootstraps an empty database non-destructively and refuses unknown versions. Future versioned migrations (e.g. Alembic) must be added before changing schema. A failed configured database connection stops startup; no silent SQLite fallback. Owner decision DEC-014: embedded SQLite is the production desktop datastore as well as the development default. Future job tracking and persistent LangGraph/checkpoint work must use local SQLite-compatible persistence. PostgreSQL is not needed in the installed package.

Career facts and answer records begin pending. An owner review supplies expected revision, decision, and optional correction; a new immutable revision retains source and review metadata. Stale reviews are rejected. Only current approved revisions may be supplied as career context. The answer bank is storage/review only; automatic reuse applicability/conflict checks will be needed with form automation.

## External services and privacy

Offline is default. Enable OpenAI explicitly with model and key; messages are sent only in that mode. Extra context (approved profile/answers or recent chat) requires separate opt-in flags. Model output is bounded and validated; no provider tool authority. No automatic promotion of model outputs to verified facts.

All automatic LangGraph/LangChain tracing is disabled within the chat workflow. With both LangSmith opt-in and key, the explicit trace adapter emits an allowlisted metadata-only run, omitting SDK runtime metadata. No resume, profile, prompt, message or response content is included. This deliberately prioritizes privacy over full production trace diagnostics. Do not add payload tracing until consent and redaction are verified.

Storage is private by default; secrets are configured in ignored .env. This is not a production-secure authenticated app. Keep it on loopback and use disk encryption/secure backups as appropriate.

## Acceptance evidence (2026-12-27)

- Installed the Python project in a fresh Python 3.12 environment from declared dependencies.
- Ran `python -m unittest discover -s tests -v` with synthetic inputs, including a disposable local PostgreSQL 16.2 service: 15 tests passed (see test_foundation.py, test_resume_api.py, test_resume_store.py). PostgreSQL test is skipped without the explicitly named disposable test database.
- Started `python -m hireqianlima --port 18086` on Linux loopback, requested health/dashboard, saved synthetic preferences, posted offline profile chat, and cleanly stopped the service. Dashboard JavaScript passed Node syntax check.
- OpenAI provider and LangSmith payload contracts tested with mocks; no live cloud call, credentials or real personal data were used.
- Browser UI interaction smoke was blocked because a Playwright browser executable was not installed; HTTP/API tests passed, browser rendering and macOS launch/installer require validation on their target platform.
- SQLite-primary revision 1.2: installed standard `.[test]` dependencies in a fresh Python 3.12 environment, confirmed `psycopg` absent, and ran the regression suite (14 passed, 1 optional legacy PostgreSQL test skipped). No PostgreSQL service was required.
- No Docker Compose or distribution package build was executed. PostgreSQL was tested using an isolated temporary server, not Docker Compose.

Requirement evidence: RES-001–002 (resume regression), PRO-002–003 (reviewed source provenance, pending PDF/DOCX extraction), PRO-001/004–005 (partial: saved preferences and answer/evidence restart, not downstream matching/answer validation/job history), INS-003 (Linux launcher; Mac and future managed services pending), UX-007 (local chat slice); NFR-PRV-001/OBS-002/AIQ-002/COST-001 (partial: mock provider/metadata checks, no live cost/eval). Exact verified states remain in the living requirements.

## Remaining Phase 1 and follow-up

- Review extracted evidence and configure an actual provider locally; validate live opt-in LangSmith metadata only if desired.
- Add richer structured career fact categorization/retrieval, answer applicability and budget/accounting as requirements progress.
- Validate Mac launch; package foundation installer with embedded SQLite (INS-001/002/004, DEC-014). Add migrations before schema evolution.
- Next product slice: discovery adapters, job verification, matching against profile and persistent tracker. No scheduled jobs or applications are implemented yet.
