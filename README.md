# HireQianLiMaAgent

Python-first personal job hunter. Phase 1 foundation includes private resume intake, persistent career preferences, reviewed career evidence, answer bank and LangGraph-based local chat.

## Project documentation

- [Living product requirements](docs/requirements.md) — scope, stable requirement IDs, acceptance criteria, implementation status and revision history.
- [Engineering harness](AGENTS.md) — repository-wide agent instructions, security, architecture and quality rules.
- [Delivery roadmap](docs/roadmap.md) — implementation milestones.
- [Phase 1 foundation](docs/phase1-foundation.md) — architecture, setup, tests and known limitations.
- [Resume workflow](docs/resume-workflow.md) — base resume and tailoring design.

## Run locally (macOS development)

Python 3.11+ is required; 3.12 is recommended. From the cloned repository:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[test]'
test -f .env || cp .env.example .env
chmod 600 .env
python -m hireqianlima
```

Open http://127.0.0.1:8000. Stop the local service with Ctrl+C. Use `python -m hireqianlima --port 8001` if the default port is in use. The equivalent backend command is `uvicorn backend.main:app --host 127.0.0.1 --port 8000`.

The default mode needs no model key, cloud account, Docker or external database. SQLite is the primary database for this single-owner application in development and desktop distribution. The private `career.sqlite3` file persists career data and chat; immutable resume files remain separate. No database installation or Docker is required. Leave `DATABASE_URL` unset or blank for normal SQLite use.

The dashboard lets you upload a PDF/DOCX, edit job preferences, extract candidate text lines from the active resume, review/approve or correct career facts and answer-bank drafts, and chat. The agent cannot yet search jobs, tailor documents, fill applications or monitor email.

## Storage and compatibility

By default, the database resides at `.private/career.sqlite3` (or `PRIVATE_DATA_DIR/career.sqlite3` when configured). Back up the private data directory with the application stopped, protect the backup and keep it outside Git. A new Mac will need a separately authorized transfer of this directory to carry over local state; Git does not transfer it.

The former PostgreSQL backend is retained only for existing configured environments, not recommended for new installs. To continue using it, install `pip install -e '.[postgres,test]'` and retain the existing private `DATABASE_URL`. The optional Compose file remains for legacy developer use. Do not unset a working PostgreSQL URL unless you intentionally want a separate SQLite database; no automatic migration or deletion occurs. Standard desktop packaging excludes this extra.

## Optional AI chat and LangSmith

Offline mode is deterministic and reads the saved local profile; it is not a general LLM. For OpenAI chat explicitly configure `AI_PROVIDER=openai`, a supported `OPENAI_MODEL`, and your own `OPENAI_API_KEY` in .env. Model calls may incur fees; one bounded request per chat turn is attempted, without automatic retries or switching providers. The current message is sent to OpenAI when this mode is enabled. Only if you separately enable `AI_SHARE_PROFILE=true` does it send approved career context, and only `AI_SHARE_CHAT_HISTORY=true` sends recent conversation turns. Never enter secrets in chat.

LangSmith is off by default. To opt in, configure `LANGSMITH_API_KEY` and `LANGSMITH_TRACING=true`. Phase 1 sends only the generated run identifier, mode, outcome and duration, with automatic graph/prompt tracing disabled; it never intentionally sends chat messages, resume text or career data in telemetry. The integration is mock-tested, not live-account verified.

## Desktop installation (planned)

A downloadable macOS installer comes first, followed by Windows PC. The future package supplies the local runtime and required application/service dependencies instead of requiring developer tools. Guided first-run setup will handle optional online credentials. No installer has been published or clean-Mac verified. The Python module launcher is implemented and Linux smoke-tested.

## Privacy

The repository is public by design. Real secrets stay in the ignored .env or secure local storage. Resume versions, SQLite records and other sensitive data default to .private/; optionally set PRIVATE_DATA_DIR to a protected external path. PostgreSQL records also contain private data; secure the database and backups. Never commit real data, database dumps, screenshots or raw traces. Local disk permissions are not encryption.

Single-user development is loopback-only; do not expose the API to a LAN or internet. Broader exposure requires authentication, HTTPS, request limits, malware scanning and other hardening. Basic file validation and text extraction are not malware scanning. Review staged changes before committing and rotate exposed secrets.

## Tests

```bash
pip install -e '.[test]'
python -m unittest discover -s tests -v
```

The optional legacy PostgreSQL round-trip test is skipped by default. To run it, install `pip install -e '.[postgres,test]'` and set `HQM_TEST_DATABASE_URL` to a disposable, synthetic-only PostgreSQL database named exactly `hqm_phase1_test`. All other tests require no external services or real credentials.
