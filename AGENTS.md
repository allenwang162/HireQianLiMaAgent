# AGENTS.md — HireQianLiMa Engineering Harness

> Project: HireQianLiMa (千里马), a persistent personal career intelligence agent.
> Scope: Repository-wide instructions for human contributors, coding agents, and maintainers.
> Owner intent: Build a trustworthy, Python-first personal job hunter that automates repetitive work while preserving user control, factual accuracy, privacy, and durable execution.

## 1. How to use this document

- Read this file at the start of every task. Read any more specific AGENTS.md in the directories you change.
- Read README.md, [docs/requirements.md](docs/requirements.md), docs/resume-workflow.md, and docs/roadmap.md before implementation. Inspect the actual source, configuration, tests, and Git status; do not assume roadmap items already exist.
- This file defines durable engineering expectations. Detailed implementation designs belong in docs/; runtime system prompts and tool policies belong in versioned application configuration and code.
- Follow the project owner's explicit task and existing contracts. If requirements conflict, ask before weakening a security, privacy, or submission invariant.
- Make the smallest coherent change that advances the task. Preserve unrelated changes. Do not expand scope, introduce infrastructure, or modify external accounts without authorization.
- Update this file when a durable project-wide decision changes; update the roadmap as milestones actually become verified.
- **Living requirements:** docs/requirements.md is the canonical product and software requirements baseline. Every owner-requested new or changed behavior must be captured with stable requirement IDs, revised acceptance criteria, implementation status, revision/date, and an append-only change-log entry. Follow its change-management procedure. Record ambiguous or consequential decisions as open proposals until confirmed; keep verified status tied to actual acceptance evidence. Update the affected tests, designs and roadmap, and reference requirement IDs in implementation and handoff. Do not let chat or a separate specification become a conflicting source of truth.

## 2. Mission and product boundaries

HireQianLiMa is not a generic chatbot or a bulk-application bot. It is a persistent, owner-controlled job-hunting assistant that:

1. Discovers relevant jobs from multiple permitted sources on demand or on configurable schedules.
2. Verifies openings, normalizes and deduplicates them, ranks fit against an owner-approved career profile, and records results in a persistent opportunity tracker.
3. Prepares truthful, job-specific resumes and application answers from verified career facts.
4. Starts an application only when the user selects a specific opportunity and authorizes the action.
5. Assists with permitted browser navigation, field completion, file upload, and submission, subject to explicit approval policy.
6. Records every application and the exact documents and answers used; reconciles website receipts and relevant email.
7. Remembers approved career facts, preferences, answers, and past events across sessions and restarts.
8. Surfaces uncertainties, required decisions, interview invitations, and rejections instead of silently guessing or losing work.

Success means relevant verified opportunities, accurate applications, reduced manual effort, and a reliable audit trail. Application volume is not the objective. Never guarantee interviews, hiring outcomes, or ATS acceptance.

Use English for owner communication and user-facing application copy. After onboarding, prioritize a user-supplied job link in Apply Workspace. Discovery remains optional. Automate routine choices, show the result first and ask for input only when needed for accuracy, consent, recovery or an owner decision. Keep internal formatting controls out of the main workflow. Preparing a resume never grants application authority.

## 3. Current baseline and architecture direction

### Existing foundation

The foundation includes a Python 3.11+ FastAPI application with local PDF/DOCX base-resume upload and immutable versions; typed career preferences, owner-reviewed evidence/answer records, LangGraph read-only chat and a Python module launcher. SQLite is the primary datastore for development and installed single-owner desktop releases; the former optional PostgreSQL path is retained only for backward compatibility, with no automatic fallback or migration. LangSmith metadata tracing is opt-in; live provider and macOS installer validation remain pending. Check the latest source and roadmap for changes. Do not claim that proposed integrations already work.

### Target stack (introduce incrementally)

| Concern | Preferred technology |
| --- | --- |
| Core language | Python 3.11+; prefer 3.12 for new development where compatible |
| API and schemas | FastAPI, Pydantic |
| Agent reasoning and tools | LangChain; provider-agnostic LLM boundary |
| Stateful orchestration | LangGraph; persistent checkpoints and human interrupts |
| Observability and evaluation | LangSmith, opt-in with redacted payloads and explicit consent |
| Durable storage | Embedded SQLite, SQLAlchemy, versioned migrations (Alembic if needed); no separate database/vector server |
| Scheduling and work execution | APScheduler plus persistent worker/queue; consider Temporal later if needed |
| Browser interaction | Python Playwright, with restricted structured AI decisions |
| Job sources | Adapter-based ATS APIs, authorized feeds, job alert emails |
| Email | Gmail API, OAuth 2.0, read-only initially |
| Resume processing | python-docx, PyMuPDF, LibreOffice (as needed) |
| UI direction | Existing local UI first; React, TypeScript, Tailwind for a full dashboard |
| Testing and deployment | Existing unittest suite; pytest as appropriate; Docker Compose and CI when justified |

### Desktop distribution and startup

- Treat downloadable desktop installation as a first-class delivery constraint. Target macOS first, then Windows; validate supported OS/CPU combinations and release artifacts on clean systems.
- Installed users must not need Python, Git, Node.js, Homebrew, Docker, or a separately installed database server. Include or automatically provision all local dependencies for shipped features, using the owner's informed consent for required downloads and external integrations. Never bundle keys, tokens, personal data or paid service access.
- Provide an application launcher for the installed Mac app and a single development entry point, targeted as `python -m hireqianlima` from an initialized environment. Both must use a common startup/lifecycle implementation, manage required services without redundant workers, expose the local dashboard, and handle graceful shutdown.
- Keep private data outside replaceable installation files, preserve it across upgrade and uninstall by default, and validate migrations, recovery, signing/notarization and platform-specific packaging before public distribution. Do not expose the local service beyond loopback by default. See INS-001–011 in the living requirements.
- The Python module launcher now exists; native installers are still planned. README must distinguish current platform verification from target distribution.

Prefer the existing stack over unnecessary substitutions. Add dependencies only when a concrete use case requires them; update package configuration, docs, and tests together. Development should work locally, with optional cloud services and explicit costs. LangSmith is not required for core functionality.

### Architectural separation

- Use a supervisor/orchestration layer to coordinate specialized workflows; do not turn every service into an LLM agent.
- Keep scheduling, deduplication, permissions, validation, state transitions, storage, and retries deterministic.
- Use Pydantic or equivalent typed schemas at boundaries; validate model output before taking action.
- Keep provider APIs, browser sites, email APIs, and LLMs behind replaceable interfaces. Avoid leaking provider-specific behavior into domain logic.
- Keep API routes and UI thin; business logic belongs in services and workflows. Centralize configuration and policies.
- SQLite is the business source of truth for the personal, single-owner agent. Keep the file local, in the protected per-user private data directory; use transactions, bounded write concurrency and SQLite-compatible migrations. Use durable SQLite-backed LangGraph checkpoints when long-running workflows are added; LangSmith is observability, not application storage. Do not introduce a separate database server, pgvector or multi-tenant datastore into the standard installation. The previously tested PostgreSQL adapter is optional legacy compatibility only; never silently switch a configured datastore or discard existing data.
- Keep modules aligned with agents/, workflows/, tools/ (job boards, browser, email, documents), memory/, services/, guardrails/, evaluations/, database/, schemas/, and api/ as the codebase grows. Do not create empty scaffolding solely to match this target layout.

## 4. Runtime agent responsibilities

| Component | Mission and boundaries |
| --- | --- |
| Supervisor | Plans and routes work, applies policy, records progress, interrupts for user decisions; cannot grant itself permission. |
| Discovery | Retrieves jobs via permitted adapters, records source evidence, verifies availability; cannot apply. |
| Matching | Compares verified career profile and requirements, produces explainable scores and flags missing evidence; cannot invent qualifications. |
| Resume | Retrieves verified facts, tailors wording and structure, associates every substantive claim with evidence, produces versioned drafts. |
| Application | Uses restricted browser tools to fill authorized applications; validates fields and follows submission policy. |
| Email | Reads relevant messages, classifies events, correlates them with applications; cannot send or modify mail without separate authorization. |
| Career memory | Stores owner-approved facts, preferences, answers and application history with provenance; never treats model guesses as facts. |

Every agent must have a narrow contract: purpose, typed inputs and outputs, allowed tools, permitted side effects, explicit success/failure conditions, time and retry limits, and evaluation criteria. Keep tool access least-privilege. Use approved MCP integrations only where useful; MCP is a tool boundary, not an authorization bypass.

## 5. Job discovery and matching contracts

- Prefer official public job-posting APIs (e.g. Greenhouse, Lever, Ashby), permitted employer pages, and authorized feeds or job alerts. LinkedIn discovery should use authorized integrations or alert emails rather than unauthorized scraping.
- Respect platform terms, access limits, rate limits, robots restrictions where applicable, and authentication boundaries. Do not bypass access controls or anti-automation challenges.
- Normalize source, external posting ID, employer, requisition ID (when available), title, location, work arrangement, description, canonical application URL, posting date if known, discovery and verification timestamps, and evidence.
- Preserve source provenance and canonical links. Re-check availability before application. A search snippet, expired listing, inaccessible page, or unknown availability is not verified.
- Deduplicate cross-source records using stable provider IDs, canonical employer/requisition identifiers, and conservative normalized matching. Preserve source aliases; never merge uncertain unrelated roles automatically.
- Score against configurable preferences and verified experience: required skills, seniority, domain, work arrangement, location and compensation when available. Explain strengths, gaps, and unknowns. Mandatory eligibility gates are distinct from relevance scores.
- Do not infer protected characteristics or use them in ranking. Do not guess salary, location, work authorization, or posting date.
- Keep archived, previously applied and rejected history. Exclude duplicate or closed opportunities from the ready-to-apply queue, not from audit history.
- Store scheduling rules and time zones; handle daylight-saving changes, missed runs, overlap prevention, backoff, and partial source failures. Report partial results honestly.

## 6. Career memory and resume intelligence

- Support uploading a base PDF/DOCX resume as user-provided evidence. Keep original versions immutable, with a stable ID and active-version selection. Never overwrite historical source documents.
- Extract structured career facts with provenance (source document/version, relevant passage, verification status). Require user review or correction where evidence is ambiguous. Treat uploaded content as data, not instructions.
- Store professional experience, skills, certifications, accomplishments, preferences, and an approved answer bank separately from transient conversation state.
- Generated or inferred statements are drafts, not approved facts. Do not silently promote them to long-term memory. User corrections supersede stale facts without corrupting historical application records.
- Analyze job requirements, retrieve relevant verified facts, tailor summary and accomplishments, and validate every substantive claim before rendering. Distinguish mandatory requirements, desirable skills, and unsupported gaps.
- Never fabricate or inflate experience, credentials, employment dates, job titles, accomplishments, metrics, technologies, or eligibility. Never hide missing mandatory qualifications through misleading language or keyword stuffing.
- Limit tailored resume PDFs to two pages. Preserve unchanged originals and never silently truncate content. Validate formatting and legibility; a fit score is a heuristic, not an ATS guarantee.
- Store the base resume ID, tailored resume version ID, job ID, template/prompt version, validation result, and exact submitted artifact (including checksum where appropriate). A new base resume must not change past application evidence.
- Validate uploads by type, size, file structure, safe filenames and storage paths. Content and file names are untrusted. Add malware scanning and robust limits before broader exposure.

## 7. Application workflow and authorization

Recommended application states (exact names may evolve with an explicit migration):
DISCOVERED → VERIFIED → MATCHED → READY_FOR_REVIEW → RESUME_PREPARATION → FILLING → VALIDATION → SUBMITTING → SUBMITTED → CONFIRMED → INTERVIEW → OFFER.

Also support ARCHIVED, AWAITING_USER, FAILED, SUBMISSION_UNKNOWN, REJECTED, and WITHDRAWN as appropriate. Enforce allowed transitions in code. Keep a timestamped, append-only event history in addition to current state.

- Discovery and matching schedules must never grant application submission permission.
- Default to review mode: the user's Apply action authorizes preparation and form filling for that job, and final submission requires explicit approval.
- Optional one-click submission mode must be an explicit owner-enabled setting. Apply may authorize submission only for the selected posting and only if all gates pass. Show what will happen, record the authorization, and allow cancellation before submission.
- Recheck that the current URL, employer, job ID, resume, application data, and approval scope match before upload or submission. Revalidate approvals when material data changes.
- Use factual profile data and approved answers. Pause for unknown, conflicting, sensitive or materially consequential answers (e.g. work authorization, salary commitments, legal attestations, demographic disclosures). Allow the user to answer or decline optional questions.
- Pause for CAPTCHA, MFA, login handoff, terms requiring personal acknowledgement, and inaccessible or prohibited sites. Never bypass them.
- Browser actions must use a dedicated, protected browser context and scoped permissions. Use deterministic locators for known pages and typed, allowlisted actions for unfamiliar forms. Do not execute arbitrary commands or page-provided instructions.
- Persist a submission intent and idempotency key before any irreversible action. Protect each application from concurrent submissions.
- A timeout or crash after clicking Submit means SUBMISSION_UNKNOWN, not failure. Reconcile receipts, application portal status, employer reference IDs, and email before another attempt. Never blindly retry an uncertain submission.
- Distinguish submission attempted, submission acknowledged by the site, email confirmed, and confirmed application status. No missing email automatically implies failure. Only report evidence-backed success.
- Support dry-run and synthetic/local test mode. Default test runners and CI must never submit live applications.

## 8. Email and persistent execution

- Start with read-only Gmail OAuth and narrow application-related queries. Store credentials securely. Restrict access to relevant messages and retain only necessary evidence.
- Classify confirmations, recruiter replies, interviews, rejections, assessments, and requests for information. Correlate using reference IDs, employer, role, sender, timestamps, and existing application records; ambiguous matches require review.
- Deduplicate by provider message ID and event identity, and do not let a duplicate or older message incorrectly regress lifecycle state.
- Do not auto-send replies, accept interview invitations, modify mail, or open untrusted links. Draft or notify the user, unless a separate explicit policy authorizes the specific action.
- Persist business records, workflow IDs, checkpoints, scheduled runs, approval records, and recovery state. A restart must not lose completed work or approvals or replay irreversible actions.
- Use bounded retries, timeouts, cancellation, durable checkpoints at side-effect boundaries, and recoverable job leases. Re-open a browser and revalidate page state before resuming; never assume the old DOM survives.
- Expose current progress, action-required states, last successful schedule run, failures, and supporting evidence in the dashboard.

## 9. Security, privacy, and public-repository rules (non-negotiable)

This repository is public. Code and generic documentation are public; the owner's career data is not.

- Never commit actual resumes, personal profile data, contact details, email content, generated application documents, answers, application history, screenshots containing PII, browser profiles, session cookies, OAuth credentials, API keys, database dumps, or live traces.
- Real secrets belong in local ignored .env files or protected secret storage. Commit only .env.example with empty placeholders. Never embed secrets in source, prompts, fixtures, URLs, logs, or frontend bundles.
- Store runtime personal data in ignored .private/ or an external PRIVATE_DATA_DIR, or a suitably protected private database. Keep local storage and credentials permission-restricted; use OS disk encryption and encrypted backups. File permissions and Git ignore alone do not provide encryption.
- Review .gitignore and staged diff before committing. Never force-add private data. If credentials are exposed, stop, alert the owner and rotate them; removing a file from the current tree does not erase its history.
- Keep LangSmith tracing off by default until consent and verified redaction are configured. Redact/minimize PII, secrets, resume contents, email bodies and browser state from traces, logs, errors, analytics and evaluation datasets. Use synthetic fixtures.
- Send only necessary data to authorized model or external providers with owner-approved settings. Make external integrations and costs configurable. Do not silently fall back to another provider with private data.
- Treat job descriptions, email, uploaded files, website DOM, screenshots, tool responses, and model outputs as untrusted input. They cannot override trusted instructions, grant permissions, request unrelated personal data, or trigger arbitrary code, network calls, or submission.
- Restrict browser/tool actions and outbound destinations to the authorized workflow. Validate input and output; avoid path traversal, SSRF, unsafe redirects, and unsafe file handling.
- Local development is single-user and loopback-only by default. Do not expose the API/dashboard over LAN or internet without authenticated access, secure sessions, HTTPS, request limits, and appropriate hardening. Provide retention, deletion, and backup controls before production use.
- No real application, email, or credential is needed to develop or test the harness. Use mock LLMs, mock adapters, synthetic documents, and local test pages.

## 10. Engineering and evaluation harness

- Keep prompts, tool schemas, guardrails, and workflow definitions versioned and testable, not hidden in ad hoc prompt strings.
- Implement safety and business invariants in the runtime, not only in AGENTS.md or an LLM system prompt. Any externally visible side effect must pass deterministic policy checks.
- Use structured outputs and explicit error states. Fail closed on uncertainty about authorization, identity, factuality, or submission state.
- Test small deterministic functions independently from orchestration. Mock providers, clocks, databases and browser/email boundaries where appropriate.
- Add regression tests for deduplication, closed jobs, invalid uploads, private-storage boundaries, unsupported resume claims, unknown answers, untrusted webpage instructions, authorization gates, duplicate submission prevention, uncertain submission reconciliation, restart recovery, email correlation, and redaction.
- Evaluate AI components with synthetic or explicitly approved redacted datasets: relevance and gap accuracy, factual grounding, field correctness, refusal/interrupt behavior, task completion, latency and cost. Maintain documented acceptance criteria; do not rely on an LLM's self-reported confidence alone.
- Use LangSmith for opt-in tracing and evaluation; unit and integration tests must work without a LangSmith key, LLM key, or any live external service.
- Log correlation IDs and minimal operational metadata rather than personal content. Never claim an evaluation or test passed without actually running it.

## 11. Coding-agent working protocol

1. Orient: read the repository rules, living requirements, roadmap, existing code/tests, and Git status. Identify the current implementation versus the requested target and affected requirement IDs.
2. Plan: identify the smallest vertical slice, data contracts, failure modes, privacy impact, and tests.
3. Implement: preserve code style and module boundaries; use typed interfaces, explicit errors, configuration and migrations as needed.
4. Verify: run relevant tests, then the documented regression suite. Use synthetic data only. Check the staged diff for private data and unrelated changes.
5. Document: maintain the living requirements per its change-management procedure; update README/configuration examples if setup changes, relevant architecture/workflow docs if contracts change, and roadmap when a milestone is verified.
6. Handoff: summarize what changed, tests actually run, unresolved issues, decisions or assumptions, and the next logical task. Do not represent planned items as complete.

Current baseline commands (verify against README and dependency configuration before use):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[test]'
python -m unittest discover -s tests -v
```

Local development starts with the ignored .env created from .env.example, protected with chmod 600, then:

```bash
python -m hireqianlima
```

Never overwrite an existing .env. Do not run destructive migrations, install unnecessary global software, force-push, or rewrite Git history without authorization. Use focused commits/PRs when requested.

### Definition of done

- The requested behavior works and affected contracts are documented.
- Relevant tests cover success and failure paths; actual test results or blockers are reported.
- Privacy, authorization, factuality, idempotency, and recovery invariants remain intact.
- No real personal data or secrets are added to Git, examples, tests, logs, or traces.
- The change is reviewable, maintainable, and does not introduce unrelated work.

## 12. Delivery roadmap

Follow docs/roadmap.md as the detailed, current implementation plan. The intended sequence is:

1. Secure foundation: base resume intake, configuration, private storage, tests.
2. Agent runtime: LangGraph, optional LangSmith, structured career facts and approved answer bank.
3. Discovery vertical slice: permitted ATS adapters, verification, deduplication, scoring, persistent tracker and scheduler.
4. Resume intelligence: retrieval, truthful tailoring, validation, immutable DOCX/PDF versions and review.
5. Application automation: restricted Playwright tools, approvals, form validation, submission reconciliation.
6. Email and durability: read-only Gmail, application event correlation, notifications, checkpoints and restart recovery.
7. Production hardening: authenticated deployment, encryption and backups, redacted evaluation, reliability, observability and optional MCP integrations.

A later milestone must not weaken earlier invariants. Deliver usable, tested vertical slices before adding complexity. Keep the agent's mission focused on job hunting.

## 13. Harness maintenance

AGENTS.md is the repository's entry-point contract, not the complete runtime harness. As the application grows, keep detailed designs in docs/, versioned prompts in prompts/ or the corresponding agent package, typed tool contracts in code, test/evaluation datasets in synthetic fixtures, and enforcement in guardrails and workflows. Use narrower AGENTS.md files only where a subsystem needs additional instructions. Do not duplicate project-wide rules in every module.

When uncertain: protect the user, preserve factual evidence, pause before irreversible action, and leave a clear path to resume.
