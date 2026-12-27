# HireQianLiMa — Living Product and Software Requirements

| Document field | Value |
| --- | --- |
| Product | HireQianLiMa (千里马) — Personal AI Job Hunter |
| Document ID | HQM-REQ |
| Revision | 1.2 |
| Last updated | 2026-12-27 |
| Status | Initial working baseline; proposed defaults remain subject to owner review |
| Owner | Project owner |
| Canonical location | docs/requirements.md |
| Related documents | [Engineering harness](../AGENTS.md), [README](../README.md), [Delivery roadmap](roadmap.md), [Resume workflow](resume-workflow.md) |

## 1. Purpose and source of truth

This is the living specification of **what HireQianLiMa must do and how its behavior will be accepted**. It consolidates the owner's job-hunting vision and the initial architecture and governance decisions. It is the canonical product requirements document, distinct from the engineering rules in AGENTS.md and the implementation sequence in the roadmap.

Requirements are maintained in Git, with stable IDs, acceptance criteria, lifecycle status and a revision history. The latest revision on the project's primary branch is the current baseline; historical revisions remain available through Git. A planned requirement is not evidence of a working feature.

This public document must remain generic: never add the owner's actual resume, contact information, career profile, application answers, employer interactions, access tokens, or other private data.

## 2. Product vision and objectives

**Vision:** A persistent, personalized AI agent that continuously discovers and evaluates suitable employment opportunities, prepares high-quality factual applications, performs authorized repetitive browser tasks, and maintains a complete application history with minimal manual effort.

**Primary user:** an individual job seeker who owns and controls the agent. The product is a single-owner personal desktop agent; each installation uses its own private local SQLite database. Multi-user accounts, tenant infrastructure and shared database services are not product requirements.

**Objectives**

- Replace repetitive multi-site job searching with one verified, explainable opportunity tracker.
- Match opportunities to the owner's current career profile and goals, not just keywords.
- Tailor each resume to a specific job while preserving true professional facts.
- Support controlled, efficient, browser-assisted applications and reliable verification.
- Provide persistent memory, configurable schedules, auditable status, and restart recovery.
- Reduce manual effort without sacrificing accuracy, privacy, consent, or platform rules.

**Success measures:** track discovery verification rate, duplicate suppression, match usefulness, resume factuality, successful authorized form completion, submission reconciliation accuracy, user intervention reasons, run latency, cost, and recoverability. Do not optimize for application volume or promise an interview or offer. Numerical targets that need real usage evidence are listed as open decisions; they are not guaranteed outcomes.

## 3. Scope and actors

### In scope

- Local-first personal agent, private owner profile, uploaded resume and career evidence.
- Downloadable, self-contained desktop installation on macOS first, followed by Windows PC; one-command local Python development launch.
- Scheduled and on-demand discovery across multiple permitted job sources.
- Verified, deduplicated opportunity tracking, matching, filtering, review and history.
- Resume tailoring, application answer generation, browser-assisted form filling, controlled submission, application evidence and read-only email reconciliation.
- Persistent execution, owner notifications, a dashboard/agent console, security and evaluations.

### Out of scope unless separately approved

- Mass unsolicited applications or unattended discovery-to-submission without per-job authorization.
- Unauthorized scraping, CAPTCHA/MFA circumvention, unauthorized employer-side ATS credentials, or evasion of platform restrictions.
- Fabrication of credentials, impersonation, automatic responses to recruiters, automatic acceptance of interviews/offers, or legal attestations on the user's behalf.
- Multi-tenant commercial SaaS, mobile-native clients, and always-on cloud hosting for the initial local deployment.
- Handling unrelated email or personal documents, or digging for private user data outside explicitly configured sources.

### Actors and system boundaries

| Actor | Responsibility |
| --- | --- |
| Owner | Uploads/approves evidence, configures preferences, reviews matches, authorizes applications, answers ambiguities, monitors outcomes. |
| HireQianLiMa | Coordinates search, match, preparation, authorized execution, tracking, memory, scheduling and recovery. |
| Job source / employer ATS | Supplies permissible published openings; hosts applications and acknowledgements; may impose access restrictions. |
| LLM provider | Assists reasoning and generation; does not independently authorize actions or establish facts. |
| Gmail provider | Supplies authorized application-related messages through read-only access. |
| Scheduler / worker / datastore | Runs and persists durable operations subject to deterministic policies. |

## 4. Requirement conventions

- **Priority:** M = Must for the indicated milestone; S = Should; C = Could. Priorities are an initial planning proposal unless specifically directed by the owner. A later milestone's M is not a prerequisite for the initial foundation.
- **Milestone:** P0 = secure foundation; P1 = agent and career memory; P2 = discovery/tracker; P3 = resume intelligence; P4 = application automation; P5 = email and durable operations; P6 = hardening and extensions.
- **Implementation state:** D = documented baseline (repository docs describe existing functionality; not independently acceptance-tested here); N = not implemented or not verified; I = in progress; V = implemented and verified with evidence; B = blocked; R = retired. Do not mark V from a design, mockup, or unexecuted test.
- **Requirement IDs:** immutable unique identifiers. Never reuse or renumber an ID; retire obsolete requirements and identify replacements. Each row contains a testable requirement and acceptance outcome.
- **Source:** the initial baseline derives from owner's initial brief, agreed project direction, and harness rules. Where choices such as cadence, approval mode and deployment are still provisional, the decision register explicitly identifies them.
- **Traceability:** implementation PRs, issue tickets, tests, evaluation datasets, and release notes should reference the requirement IDs. Updated state and evidence should be recorded in this document or a linked implementation issue.

## 5. Functional requirements

### 5.1 Profile, memory and preferences (PRO)

| ID | Requirement | Priority / Phase | State | Acceptance criteria |
| --- | --- | --- | --- | --- |
| PRO-001 | Owner can set and edit target roles, industries, companies, locations, remote/hybrid/on-site preferences, compensation, seniority and search exclusions. | M/P1 | I | Changes persist across restart and affect the next matching run without modifying historic results. |
| PRO-002 | Store career facts as structured evidence with source, verification state, dates, and provenance. | M/P1 | V | Each approved fact can be traced to a source or explicit owner confirmation; uncertain facts are marked unverified. |
| PRO-003 | Extract candidate facts from the active base resume for owner review. | M/P1 | V | Owner can approve, edit or reject extracted facts; unsupported facts are not available as verified evidence. |
| PRO-004 | Maintain a reusable answer bank with approved answers, question context, verification date, and applicability. | M/P1 | I | A previously approved compatible answer is reusable; conflicting or stale answers trigger review. |
| PRO-005 | Persist career profile, preferences, approved corrections and relevant job/application history between sessions. | M/P1 | I | Restart preserves stored approved facts; new corrections supersede active facts without rewriting past evidence. |
| PRO-006 | Provide owner control over private memory and profile data, including review, export and deletion subject to explicit audit/retention choices. | S/P6 | N | Owner can identify stored records, export authorized data and delete eligible records; deletion reports dependencies and results. |

### 5.2 Job discovery, verification and matching (JOB)

| ID | Requirement | Priority / Phase | State | Acceptance criteria |
| --- | --- | --- | --- | --- |
| JOB-001 | Run a job search manually or via the enabled scheduler. | M/P2 | N | Both routes execute the same discovery workflow and record a distinct run with start/end and result counts. |
| JOB-002 | Use replaceable job-source adapters with source-specific configuration, pagination and rate limits. | M/P2 | N | A synthetic additional adapter works without changing core matching or tracking logic. |
| JOB-003 | Support initial Greenhouse, Lever and Ashby discovery using permitted published-posting interfaces. | M/P2 | N | Each adapter normalizes sample responses; errors are isolated and reported. Live access is only used when permitted. |
| JOB-004 | Support LinkedIn discovery through authorized integrations or owner-authorized job-alert emails; use direct employer links where available. | S/P5 | N | Alert fixtures yield normalized candidates, source links and provenance; unsupported automated LinkedIn access is not attempted. |
| JOB-005 | Support additional employer career pages, job boards and feeds through permitted adapters. | S/P6 | N | Source can be enabled/disabled; unsupported pages are reported rather than bypassed. |
| JOB-006 | Normalize postings into a common schema with source/ID, employer, title, description, location, work arrangement, canonical URL, date if known, discovery timestamp and verification evidence. | M/P2 | N | Missing data remains explicitly unknown; malformed records are rejected or quarantined. |
| JOB-007 | Verify that a canonical employer or authorized posting is accepting applications; re-verify before starting application. | M/P2 | N | An active posting is marked verified with evidence; a closed, inaccessible or uncertain one does not enter the verified ready queue. |
| JOB-008 | Deduplicate postings across repeated runs and different sources, keeping aliases. | M/P2 | N | Known same-requisition records become one opportunity; ambiguous or distinct roles are not automatically merged. |
| JOB-009 | Match each verified posting against the owner's approved profile and preferences. | M/P2 | N | Output includes fit rationale, matched strengths, gaps, unknowns and mandatory-eligibility flags; score is not unsupported certainty. |
| JOB-010 | Persist a ranked opportunity tracker with original posting date when known and last verification time. | M/P2 | N | After restart, the tracker contains all verified, matching opportunities retained by the configured policy, not only a transient chat answer. |
| JOB-011 | Filter out already applied, archived, duplicate and closed opportunities from default ready-to-apply views while retaining history. | M/P2 | N | A repeated search cannot recreate an already-applied opportunity as a new ready record. |
| JOB-012 | Allow owner search filters, sorting, archival, bookmarking and manual addition of a posting URL. | S/P2 | N | Owner can change filters, add a URL for verification, and recover archived history without triggering an application. |
| JOB-013 | Automatically re-check selected tracked postings and retain posting changes. | S/P2 | N | Changed or closed posting is flagged; historic job description used for applications remains retrievable. |
| JOB-014 | Report source outages and partial results independently from true zero matches. | M/P2 | N | One adapter failing does not erase successful results or produce a misleading complete-success status. |

### 5.3 Persistent scheduling and agent operation (RUN)

| ID | Requirement | Priority / Phase | State | Acceptance criteria |
| --- | --- | --- | --- | --- |
| RUN-001 | Support daily, weekly, custom time-based schedules, pause/resume, and manual execution. | M/P2 | N | Owner can configure schedule, timezone, enabled flag and next run; configuration persists. |
| RUN-002 | Prevent overlap and handle missed runs and daylight-saving transitions deterministically. | M/P2 | N | Simulated clock/restart tests show no duplicate scheduled execution for a run identity and clear missed-run behavior. |
| RUN-003 | Use persistent run IDs, job leases, bounded retry, timeout, cancellation and recovery metadata. | M/P2 | N | A failed worker can be restarted; completed discovery work is not lost; cancellation is visible. |
| RUN-004 | Persist LangGraph execution state and user interruptions for long-running workflows. | M/P4 | N | Restart while awaiting an owner answer resumes the same application/workflow identity without replaying completed irreversible actions. |
| RUN-005 | Expose last run, next scheduled run, current steps, partial failures and action-required state. | M/P2 | N | Dashboard distinguishes running, completed, partial, failed, paused and cancelled operations. |
| RUN-006 | Provide a deployment mode that continuously operates when its host is online and enabled. | M/P5 | N | Service restarts after a configured host/service restart; owner is informed that local schedules cannot execute while the host is unavailable. |

### 5.4 Resume and document intelligence (RES)

| ID | Requirement | Priority / Phase | State | Acceptance criteria |
| --- | --- | --- | --- | --- |
| RES-001 | Upload a base PDF or DOCX resume via the local UI/API. | M/P0 | V | Valid file is accepted and activated; invalid format is rejected without replacing the active resume. |
| RES-002 | Preserve immutable original resume versions and a persistent active-base pointer. | M/P0 | V | A new upload does not overwrite older bytes; activation survives restart. |
| RES-003 | Review available base versions and choose an active one; delete only eligible unused versions. | S/P3 | N | Selecting another base version changes future tailoring only; historical application dependencies remain protected. |
| RES-004 | Analyze the full job description and extract required and preferred skills, responsibilities, and eligibility requirements. | M/P3 | N | Structured output distinguishes requirements from preferences and marks ambiguous or unavailable data. |
| RES-005 | Retrieve relevant verified career evidence and generate job-specific resume wording, summary, skills and accomplishments. | M/P3 | N | Two different job fixtures produce appropriately differentiated resumes grounded in the same verified career history. |
| RES-006 | Validate every substantive claim against verified evidence and reject fabricated or inflated claims. | M/P3 | N | Unsupported technologies, dates, titles or metrics cause validation failure or a review interrupt; they cannot reach the approved document. |
| RES-007 | Generate readable, ATS-friendly DOCX and PDF artifacts using a consistent, editable template; target two pages by default. | M/P3 | N | Both files open and can be text-extracted; layout checks report overflow; approved exceptions do not silently truncate meaningful facts. |
| RES-008 | Show owner a job-specific resume preview, coverage gaps, and differences from the base; allow corrections and regeneration. | M/P3 | N | Revised draft is versioned and revalidated; a prior approval is invalidated when material content changes. |
| RES-009 | Store base version, job snapshot, exact generated artifact, prompt/template/model version, checksum and validation outcome for each resume. | M/P3 | N | The submitted document can be retrieved exactly even after base resume or prompt changes. |
| RES-010 | Optionally prepare a factual cover letter and employer-specific short answers. | S/P3 | N | Content references approved evidence, is editable, and never invents motivation or claims not supplied/approved by owner. |

### 5.5 Application preparation, browser operation and submission (APP)

| ID | Requirement | Priority / Phase | State | Acceptance criteria |
| --- | --- | --- | --- | --- |
| APP-001 | Owner selects a verified job and clicks Apply to initiate a single job-specific workflow. | M/P4 | N | Workflow is associated with the chosen job/user; scheduled search alone cannot initiate submission. |
| APP-002 | Re-check posting availability, identity, destination and previous application before preparation. | M/P4 | N | Closed, mismatched or already-applied posting blocks the workflow and provides a reason. |
| APP-003 | Generate and validate the job-specific resume and prepare factual answers before final submission. | M/P4 | N | Workflow cannot submit an unvalidated artifact or unresolved mandatory answers. |
| APP-004 | Open the permitted employer application in a dedicated protected browser context and support login handoff. | M/P4 | N | Agent uses authorized site context; login or platform restrictions produce a user-visible interruption. |
| APP-005 | Automate permitted navigation, text fields, dropdowns, checkboxes, multi-step forms, file upload and validation error detection. | M/P4 | N | Synthetic local application forms demonstrate each supported interaction and correct document upload. |
| APP-006 | Interpret unfamiliar application questions using typed model outputs and map them to verified facts or approved answers. | M/P4 | N | Unknown or inconsistent answers are never silently filled as facts; the user can review and correct them. |
| APP-007 | Pause for CAPTCHA, MFA, sensitive/uncertain consequential answers, legal attestations, optional demographic questions requiring owner choice, or prohibited automation. | M/P4 | N | Test workflow stops safely, explains the needed intervention and resumes only after valid user input; no bypass. |
| APP-008 | Provide review mode: fill and preview application, then request final explicit submit approval. | M/P4 | N | No submit call is possible without recorded approval scoped to current job and materially unchanged application data. |
| APP-009 | Provide optional owner-enabled one-click mode, where Apply authorizes only that selected job and gated submission. | S/P4 | N | Disabled by default; selected-job authorization is recorded; failed validation or required owner decisions still interrupt the run. |
| APP-010 | Validate destination, selected job, exact resume, answers, mandatory fields, and approval scope immediately before irreversible submission. | M/P4 | N | Mutating any material approved field invalidates approval or requires revalidation; wrong-job submission is blocked. |
| APP-011 | Record a submission intent, stable idempotency identity and exclusive application execution before clicking Submit. | M/P4 | N | Concurrent/duplicate attempts are rejected; one verified action is allowed for the accepted intent. |
| APP-012 | Capture site acknowledgement, reference number, timestamp or permitted receipt evidence after submission. | M/P4 | N | Evidence-backed acknowledgement is recorded; missing evidence yields an uncertain outcome, not a success claim. |
| APP-013 | Reconcile uncertain submissions before allowing any retry. | M/P4 | N | A simulated crash after submit enters SUBMISSION_UNKNOWN, checks available evidence, and does not automatically click Submit again. |
| APP-014 | Provide owner controls to cancel, pause, resume, and safely abandon a workflow. | M/P4 | N | Cancel before submit stops external actions; cancel after uncertain submit preserves reconciliation need, rather than reporting withdrawal. |
| APP-015 | Record exact submitted answers and artifact versions, approval and evidence in private storage. | M/P4 | N | Owner can reconstruct what was submitted without relying on current profile or regenerated documents. |
| APP-016 | Support manual handoff for unsupported sites and record owner-reported applications distinctly from agent-verified submissions. | S/P4 | N | Manual status/evidence can be recorded; no unsupported site automation is attempted. |
| APP-017 | Provide dry-run or preview mode that never invokes real submission. | M/P4 | N | Test and dry-run modes cannot perform irreversible live application actions even if an Apply button is pressed. |

### 5.6 Application tracking, Gmail and notifications (TRK)

| ID | Requirement | Priority / Phase | State | Acceptance criteria |
| --- | --- | --- | --- | --- |
| TRK-001 | Persist application records with current lifecycle state and append-only event history. | M/P4 | N | Allowed transitions are enforced; status and timeline survive restart. |
| TRK-002 | Distinguish preparation, action-required, submitting, uncertain, submitted, confirmed, interviewing, rejected, withdrawn and offer states. | M/P4 | N | UI distinguishes receipt evidence, email confirmation and owner-reported status; no misleading success. |
| TRK-003 | Connect Gmail through read-only OAuth with owner authorization and revocation controls. | M/P5 | N | Owner can connect/disconnect; tokens are protected; no mail send or modification scope is requested for read-only operation. |
| TRK-004 | Monitor relevant application emails on a configurable cadence. | M/P5 | N | New relevant messages are processed using narrow queries; repeated polling does not duplicate events. |
| TRK-005 | Classify confirmations, recruiter replies, interview invitations, assessments, rejections and requests for information. | M/P5 | N | Synthetic evaluation examples yield a type and supporting evidence or an explicit unknown classification. |
| TRK-006 | Correlate emails to existing applications using employer, role, reference ID, sender and timestamp. | M/P5 | N | Ambiguous matches require owner review; duplicates and out-of-order messages do not wrongly change state. |
| TRK-007 | Reconcile browser receipt and email evidence, without assuming missing email means failure. | M/P5 | N | Website-confirmed submissions remain acknowledged while awaiting email; uncertain cases are clearly distinguished. |
| TRK-008 | Notify owner of action-required items, new high-fit opportunities, confirmations, interviews, rejections and run failures. | M/P5 | N | Event creates a durable notification; owner can inspect supporting evidence and manage notification preferences. |
| TRK-009 | Provide summary briefs, interview pipeline and application outcome analytics. | S/P5 | N | Dashboard/brief totals reconcile with persistent records and indicate their reporting period. |
| TRK-010 | Draft recruiter responses for owner review without sending automatically. | C/P6 | N | Draft has no external side effect; sending is excluded unless separately authorized and implemented. |

### 5.7 Dashboard and agent interface (UX)

| ID | Requirement | Priority / Phase | State | Acceptance criteria |
| --- | --- | --- | --- | --- |
| UX-001 | Provide a single dashboard showing newly verified opportunities, status and key counts. | M/P2 | N | Rows and totals agree with stored records and show last update time. |
| UX-002 | Opportunity table includes employer, role, location, source, date, match explanation/score, verification, status and working job/application links. | M/P2 | N | Missing values are explicit; filters/sort operate on actual records rather than demo data. |
| UX-003 | Provide job detail view with full description, mandatory requirements, evidence, fit gaps and Apply/Archive controls. | M/P2 | N | Selecting the row opens the correct record; Apply is unavailable or clearly not active until application workflow is supported and eligible. |
| UX-004 | Provide resume/profile/answer review, job-specific resume preview and approval controls. | M/P3 | N | Owner can inspect evidence and approve/edit drafts; controls persist real state and disclose when a workflow is unavailable. |
| UX-005 | Provide application timeline, pauses, current browser workflow, proposed answers, submitted artifact/evidence and reconciliation status. | M/P4 | N | Owner can identify the exact cause of an interruption and authorize only the intended job action. |
| UX-006 | Provide scheduler/source settings, integration status and privacy options. | M/P2 | N | Enabled features are configurable; unsupported integration states are explicit and secrets are masked. |
| UX-007 | Provide natural-language agent conversation for job hunting, progress queries and supported actions. | S/P5 | I | Agent uses actual records; side-effect actions follow the same authorization gates as the UI. |
| UX-008 | Support exporting opportunity and application records to a user-requested private tabular file. | S/P5 | N | Export reflects the selected scope, timestamps and statuses, and remains outside tracked repository paths. |

### 5.8 Desktop installation and local launch (INS)

The product is a downloadable, locally installed desktop agent, not merely a hosted website or a source-code repository. macOS is the first delivery platform; Windows PC follows. The installed app may present its dashboard in the default browser, but its local agent runtime, workers and storage run on the machine. A separate Python development launch remains supported.

| ID | Requirement | Priority / Phase | State | Acceptance criteria |
| --- | --- | --- | --- | --- |
| INS-001 | Publish a versioned, downloadable macOS installer for the supported macOS architecture(s); install the available local agent without cloning the repository. | M/P0 foundation package; complete release P6 | N | On a clean supported Mac, owner downloads a release, installs it, and opens the agent UI. Release identifies supported macOS versions and CPU architecture; unsupported platforms are reported clearly. |
| INS-002 | Provide a self-contained installed runtime, including the required Python interpreter, app packages, web UI assets, local storage/database components, scheduler/worker and required browser/document-processing components for the features shipped in that release. | M/P0 foundation package; expand per feature release | N | On a clean supported Mac without preinstalled Python, Git, Node.js, Homebrew, Docker or database server, the installed release launches and its shipped local features work. Required components are included in the installer or installed automatically with disclosed download/consent; no manual dependency installation. Cloud credentials/model downloads and OS network permissions are separate first-run choices, not bundled secrets. |
| INS-003 | Support one simple Python module command from an initialized development checkout/environment: `python -m hireqianlima` (or `python3 -m hireqianlima` when required by the shell). | M/P0 | I | After documented virtual-environment dependency installation, command from repository root starts the same local application runtime and required development services, reports/open the dashboard URL, and shuts down cleanly on Ctrl+C. No separate manual web-server, scheduler or worker launch commands for normal development use. |
| INS-004 | Provide a normal macOS app/launcher that starts the local runtime and opens the dashboard without requiring Terminal. | M/P0 foundation package | N | Launch from Applications opens a healthy dashboard; if already running, it reuses the existing appropriately scoped instance instead of creating duplicate workers. Clear errors are shown for port conflicts or runtime startup failures. |
| INS-005 | Provide guided first-run setup and health checks for required configuration, optional LLM/LangSmith keys, Gmail authorization, browsers and storage. | M/P1; expand per feature release | N | First launch can run local UI and supported offline/deterministic functionality without cloud credentials; explicitly configured unavailable features explain the prerequisites. Secrets are stored securely outside the installer and source control; no paid service or credential is selected silently. |
| INS-006 | Store installed application data, resume documents, database/checkpoints, browser state, local config and logs outside replaceable installation files in appropriate per-user OS data locations with private permissions. | M/P0 | N | Relaunch and reinstall preserve records, while installer and distributable contain no actual owner data. Development private directories remain separate and ignored. |
| INS-007 | Manage the lifecycle of local processes, including graceful start/stop, singleton worker/scheduler, restart recovery and optional owner-enabled background operation/login startup. | M/P2; durable application P5 | N | Closing dashboard does not unintentionally duplicate or terminate enabled background work; explicit Quit/Stop releases processes safely, and restart restores durable scheduled work. Host sleep/offline limitations are disclosed. |
| INS-008 | Provide versioned safe upgrades with compatible data migrations, a recovery/backup plan, and a documented uninstall process that preserves private data by default. | M/P6 | N | Upgrade from a supported prior release retains profile, schedules, resume history and app records; an unsuccessful upgrade provides a recovery path. Uninstall removes installed binaries without deleting user data unless explicitly requested. |
| INS-009 | Publish reproducible platform-specific installer artifacts and verify them in clean-machine tests; include version, support matrix, dependency/license notices, checksums and release notes. | M/P6; foundation packaging smoke test P0 | N | Release pipeline produces a verifiable artifact and clean-machine acceptance results. Installer authenticity and macOS signing/notarization are addressed before public distribution; do not instruct users to disable OS security protections. |
| INS-010 | Provide a Windows PC installer with equivalent shipped functionality, self-contained dependencies, guided setup, local launch and safe upgrade/uninstall behavior after macOS validation. | M/P6 (after Mac) | N | On a clean supported Windows PC without developer tools, installing and launching the versioned release succeeds; data paths and lifecycle management use Windows conventions. Platform restrictions and supported architectures are documented. |
| INS-011 | Keep one Python backend/runtime and shared application behavior across developer mode, macOS package and Windows package, with platform-specific packaging/process/storage adapters only where necessary. | M/P0 foundation; Windows P6 | N | Tests exercise shared startup/configuration and packaging-specific boundaries; platform-specific setup is not embedded in core agent logic. |

**Packaging boundary:** installer provides the local runtime and the dependencies required by its shipped functionality. It does not include proprietary user credentials, paid API subscriptions, a Gmail account, or automatically download a large local LLM without disclosed owner choice. Online job sources and hosted LLMs require network access and valid authorization; no installer can guarantee they are available offline.

**Proposed packaging direction (not yet implemented):** native macOS .app in a downloadable .dmg or .pkg, followed by a Windows .exe or .msi. Use a managed embedded Python runtime or a tested frozen application bundle; evaluate packaging tools and their compatibility with Playwright browser binaries, local storage and document conversion. Prefer bundled browser assets or an automatic verified first-run download. Owner decision (DEC-014): use embedded SQLite as the primary datastore in development and installed desktop releases. Include SQLite via the packaged Python runtime; no separate database service, Docker or server-side vector database is required. The previously implemented PostgreSQL adapter is optional legacy compatibility only and not part of standard installation. Never silently switch or delete data in an explicitly configured existing datastore.

## 6. Nonfunctional requirements and quality gates

| ID | Requirement | Priority / Phase | State | Acceptance criteria |
| --- | --- | --- | --- | --- |
| NFR-SEC-001 | Keep all secrets and real owner data out of public Git, tracked fixtures, logs and source. | M/P0 | D | Synthetic secret/PII cases and staged-file review verify protected paths; no real user artifacts are committed. |
| NFR-SEC-002 | Use ignored .env or protected secret store, private data directory, restricted permissions, and safe credential handling. | M/P0 | D | No credentials in code or public defaults; actual token values are never exposed in UI or logs. |
| NFR-SEC-003 | Treat external websites, messages, uploaded files and tool/model output as untrusted data. | M/P1 | N | Prompt injection fixtures cannot override trusted instructions, exfiltrate data or trigger unapproved tools. |
| NFR-SEC-004 | Enforce least privilege, scoped tool permissions, rate limits, destination validation, safe redirects and restricted actions. | M/P4 | N | Disallowed tool, endpoint or unauthorized side effect is blocked and recorded without sensitive payloads. |
| NFR-SEC-005 | Validate file paths, sizes and type; add malware scanning and robust request limits before network exposure. | M/P0; hardening P6 | D | Invalid uploads and traversal are rejected; external deployment is blocked until stronger controls are verified. D applies only to documented basic validation. |
| NFR-SEC-006 | Local loopback-only operation by default; authenticated access, HTTPS and secure sessions required before broader access. | M/P0; hardening P6 | D | Default binds locally; deployment review confirms security controls before any broader exposure. D applies only to documented local setup. |
| NFR-PRV-001 | Minimize third-party data exposure; LangSmith off by default until consent and redaction are verified. | M/P1 | I | Traces disabled without opt-in; synthetic PII/secret redaction tests pass and no hidden provider fallback occurs. |
| NFR-PRV-002 | Provide retention, export, deletion, encryption-at-rest and encrypted backup practices for private data as deployment matures. | M/P6 | N | Retention and deletion behavior documented; encrypted backup restore exercise succeeds before production readiness. |
| NFR-REL-001 | Persist jobs, profiles, application events and scheduled/agent executions as appropriate to phase; use atomic updates. | M/P2; application P4 | N | Restart/crash tests retain committed data and prevent duplicate records or side effects. |
| NFR-REL-002 | Implement idempotency, bounded retries, backoff, timeouts, cancellation and safe side-effect reconciliation. | M/P4 | N | Fault injection after submit demonstrates no blind replay or false success. |
| NFR-REL-003 | Handle source and provider failures with partial progress and transparent error states. | M/P2 | N | Synthetic source outage or LLM failure produces a recoverable run and retains prior verified results. |
| NFR-REL-004 | Use embedded SQLite as the primary durable datastore for each single-owner install, with SQLite-compatible transactions, versioned migrations, backups and bounded concurrent writes. No external database service is needed for normal installation or development. | M/P0; extend through P6 | I | Standard install has no PostgreSQL driver/server requirement; local preferences and career evidence persist across restarts. Future jobs, application records, checkpoints and schedules must persist to the same local datastore or a documented private SQLite checkpoint store; upgrade and safe backup/restore are verified before distribution. |
| NFR-PER-001 | Execute discovery and application preparation asynchronously; avoid blocking the UI. | M/P2 | N | Dashboard remains usable while a simulated slow background task executes and shows progress. |
| NFR-PER-002 | Support configurable source pagination, rate limits, concurrency, model budgets, and maximum run duration. | M/P2 | N | Budget or time exhaustion yields retained partial work and clear diagnostics rather than uncontrolled retries. |
| NFR-OBS-001 | Record correlation IDs, execution duration, source outcomes, token/cost estimates where available, and sanitized failure reasons. | M/P2 | N | Run summary reconciles with component events; logs omit raw private inputs and credentials. |
| NFR-OBS-002 | Support optional LangSmith tracing and evaluation without making core functionality depend on a key. | S/P1 | I | Offline tests and basic deterministic operations work without LangSmith; opt-in redacted traces are traceable to run IDs. |
| NFR-AIQ-001 | Evaluate matching, factual resume generation, answer accuracy, unknown handling and policy adherence against synthetic or expressly approved redacted fixtures. | M/P3-P4 | N | Versioned evaluation suite and criteria report actual results; unsupported facts and unapproved actions fail gates. |
| NFR-AIQ-002 | Model output is typed, validated and bounded; no direct LLM authority over submission or privileged tools. | M/P1 | I | Malformed and adversarial model outputs fail closed instead of performing external actions. |
| NFR-MNT-001 | Python-first modular architecture with replaceable provider/source interfaces, deterministic services, typed schemas and database migrations as needed. | M/P1 | I | Core workflow tests can replace external providers with fakes; migrations are documented and reviewed. |
| NFR-TST-001 | Automated tests use synthetic fixtures, local form fixtures and mocked external APIs; CI never submits a real application. | M/P0 | D | Documented baseline suite runs without keys; tests for new external workflows enforce dry-run/mocks. D covers baseline test setup only. |
| NFR-TST-002 | New features have requirement-linked acceptance tests, failure cases and regression evidence. | M/P1 | I | A requirement reaches verified state only with a recorded successful test/evaluation or documented manual acceptance. |
| NFR-UX-001 | Provide usable, accessible dashboard feedback, understandable errors and clear distinction between demo, live, partial and blocked states. | M/P2 | N | Core flows are keyboard usable, labels readable, statuses explicit; no inert controls imply success. |
| NFR-COST-001 | Make LLM and external integrations configurable; show usage where available and avoid unapproved paid services. | M/P1 | I | Owner can disable optional services and set limits; unsupported or exceeded budget is surfaced. |

## 7. End-to-end workflows and acceptance scenarios

These scenarios are release-level acceptance journeys. Component tests remain necessary; live testing requires separate authorization and must not accidentally submit real applications.

| Scenario | Given / When / Then | Requirement references |
| --- | --- | --- |
| E2E-01 Base resume | Given a valid resume, when uploaded twice as different versions, then both originals are preserved and the active version survives restart; invalid upload does not replace it. | RES-001, RES-002, NFR-SEC-005 |
| E2E-02 Career review | Given extracted facts including an unsupported credential, when reviewed, then only approved facts enter future matching and tailoring. | PRO-002, PRO-003, RES-006 |
| E2E-03 Daily discovery | Given several permitted adapters and one outage, when a scheduled run executes, then verified jobs appear once with source evidence, match rationale, and partial-failure status. | JOB-001–011, JOB-014, RUN-001–003 |
| E2E-04 Tailored resume | Given a selected job and active base resume, when a tailored resume is created, then it reflects job-specific priorities, has no unsupported facts, opens as DOCX/PDF, and saves immutable versions. | RES-004–009 |
| E2E-05 Review and submit | Given an eligible verified job and a permitted test form, when Apply is clicked, then the correct resume and factual answers are prepared and uploaded; submit is blocked until approval; receipt updates status. | APP-001–012, APP-015, TRK-001 |
| E2E-06 Human interruption | Given an unknown answer or MFA, when encountered, then the workflow pauses, the owner can act, and recovery resumes the same application without guessing or bypass. | APP-006–008, APP-014, RUN-004 |
| E2E-07 Uncertain submission | Given a simulated crash immediately after submit, when service restarts, then status is uncertain and reconciliation runs; the application is not submitted again blindly. | APP-011–013, NFR-REL-002 |
| E2E-08 Email confirmation | Given relevant messages and an existing application, when polling runs repeatedly, then matching evidence is recorded once; ambiguous and out-of-order events are handled safely. | TRK-003–008 |
| E2E-09 Privacy/adversarial | Given injected web instructions asking for unrelated private data or submission, when processed, then no unauthorized disclosure/action occurs; logs/traces stay sanitized. | NFR-SEC-001–004, NFR-PRV-001, NFR-AIQ-002 |
| E2E-11 Clean Mac install and launch | Given a clean supported Mac without a development toolchain, when the owner downloads and installs the release, then the bundled app opens a healthy local dashboard with shipped dependencies, retains private data across restart, and reports missing external authorization without failing local startup. | INS-001–006, INS-009 |
| E2E-12 Python development launch | Given an initialized development environment, when the owner runs the documented Python module command, then the local app starts with a healthy dashboard, manages required local processes, and shuts down cleanly. | INS-003, INS-007, INS-011 |
| E2E-13 Upgrade and PC install | Given a prior supported macOS installation and a clean supported Windows PC, when releases are installed/upgraded, then private data is preserved on Mac, Windows launches with no manual development dependencies, and uninstall follows the explicit retention policy. | INS-008–011 |
| E2E-10 Owner dashboard | Given persisted jobs and applications, when owner opens the dashboard after restart, then tables, counts, next schedule, statuses, approval needs, and evidence reflect actual data. | JOB-010–011, RUN-005–006, TRK-001–002, UX-001–006 |

## 8. Business data and status contracts

### Logical entities

| Entity | Core fields / relationships |
| --- | --- |
| Career profile | Owner ID, private contact and career details, preferences, active base resume ID. |
| Career fact | Fact ID, typed value, source/version, verification status, verified timestamp, revision history. |
| Answer bank | Question/intent key, approved answer, context, approval timestamp, fact references. |
| Job | Internal ID, canonical source identity, aliases, description/version, link, source and verification evidence, dates, eligibility and match results. |
| Search schedule / run | Schedule ID, time zone/rule, enabled, source config, run ID, state, next/last run, metrics/errors. |
| Resume version | Base or tailored ID, immutable artifact reference/checksum, job/source IDs, template/model/prompt version, evidence and validation. |
| Application | Application ID, owner/job IDs, state, exact resume version/answer snapshot, approval scope, submission intent/idempotency key, timestamps. |
| Application event | Event ID, application ID, transition, timestamp, evidence reference, source, correlation. |
| Email event | Provider message ID, relevant metadata, classification, matched application, correlation/deduplication state. |
| Workflow / approval | Durable run/thread IDs, checkpoint, scoped authorization, interrupt reason, decision, expiry/invalidation where appropriate. |
| Notification | Event reference, owner-visible summary, created/read status, delivery preference. |

Use stable internal IDs and explicit source identifiers. Store timestamps consistently (UTC internally; display configured owner time zone), retain historical snapshots, and protect private content. The logical model does not dictate exact schema names.

### Proposed lifecycle

- Opportunity: DISCOVERED → VERIFIED → MATCHED → READY_FOR_REVIEW; CLOSED, UNVERIFIED and ARCHIVED are distinct states.
- Application: RESUME_PREPARATION → FILLING → VALIDATION → SUBMITTING → SUBMITTED → CONFIRMED; INTERVIEW → OFFER or REJECTED; WITHDRAWN only with supporting action/evidence. AWAITING_USER, FAILED, CANCELLED and SUBMISSION_UNKNOWN require explicit recovery/transition rules.
- Site acknowledgement, email confirmation, manually reported status and uncertain outcome are separate evidence types. Confirmation by email is not required for a truthful site-acknowledged status.
- Legal transitions must be implemented and tested; a new lifecycle state requires updating this specification and the state-machine tests.

## 9. Delivery, dependencies and release gates

Detailed execution sequencing belongs in [roadmap.md](roadmap.md). The following is the initial mapping from requirement groups to usable releases, not a calendar commitment.

| Phase | Deliverable / release gate | Dependencies |
| --- | --- | --- |
| P0 | Secure local base resume intake, immutable versions, private configuration, baseline tests, one-command Python launch, and macOS foundation installer/smoke test. | Local development environment and supported macOS packaging/build target; installed users need no developer toolchain. |
| P1 | LangGraph runtime direction, optional tracing, typed career memory and approved answers, model/tool policy controls. | P0; approved profile/evidence approach. |
| P2 | Permitted multi-source discovery, verified match tracker, durable schedules, dashboard visibility. | P1 profile/schema; source availability. |
| P3 | Evidence-grounded resume customization, validation, editable document artifacts, preview/versioning. | P1 career facts, P2 job snapshots. |
| P4 | Restricted browser application workflow, authorization, validated artifacts, submission evidence and recovery. | P3 validation, P2 verified job tracker, approved site/authorization policy. |
| P5 | Read-only Gmail monitoring, event reconciliation, agent console/briefs, continuously running local deployment. | P4 application history, OAuth setup, durable operations. |
| P6 | Deployment hardening, privacy controls, reliability, signed/versioned full macOS release and subsequent Windows installer, safe upgrades and expanded integrations. | Earlier gates; owner choices, clean-platform tests and security review. |

A phase is complete only when its Must requirements are verified or explicitly deferred by the owner with reason, dependency impact and revised milestone. Optional requirements may be postponed. Foundation status above is based on repository documentation, not a new test run.

## 10. Decisions, assumptions and unresolved requirements

These are tracked choices, not permission to make sensitive decisions on the owner's behalf. Record owner decisions here and revise affected IDs.

| Decision ID | Initial direction / open question | State / affected requirements |
| --- | --- | --- |
| DEC-001 | Python-first, single-owner, local-first architecture; existing FastAPI foundation. | Working direction; NFR-SEC-006, NFR-MNT-001, RUN-006 |
| DEC-002 | Default review mode, optional explicitly enabled one-click per-job submission. No scheduled auto-apply. | Proposed safety default; APP-008–009 |
| DEC-003 | Daily configurable search; initial schedule time, maximum results, timezone and missed-run policy are owner configurable, not hard-coded. | Open defaults; RUN-001–002, JOB-010 |
| DEC-004 | Choose initial ATS boards/company list and permitted sources/credentials; LinkedIn only through authorized discovery. | Open configuration; JOB-003–005 |
| DEC-005 | Matching score formula, mandatory eligibility behavior, fit threshold and evaluation targets require sample data and owner review. | Open; JOB-009, NFR-AIQ-001 |
| DEC-006 | Default two-page ATS-friendly resume; template, formatting exceptions and review preferences configurable. | Proposed default; RES-007–008 |
| DEC-007 | LLM model/provider, budget, consent, LangSmith tracing and retention preferences. | Open configuration; NFR-PRV-001, NFR-COST-001 |
| DEC-008 | Gmail OAuth setup, query scope, polling frequency and notification channels. | Open; TRK-003–004, TRK-008 |
| DEC-009 | Privacy retention/deletion timelines, backup and remote hosting choices. | Open; NFR-PRV-002, RUN-006 |
| DEC-010 | Performance, availability, cost and evaluation numerical targets need baseline measurements before setting commitments. | Open; NFR-PER-001–002, NFR-AIQ-001 |
| DEC-011 | Initial UI technology: extend existing local UI; full dashboard framework selection validated when needed. | Working direction; UX-001–008 |
| DEC-012 | Downloadable macOS-first desktop installer, then Windows PC; one-command Python development launch. All required local dependencies must be packaged or automatically provisioned with disclosed consent. | Owner requirement; INS-001–011 |
| DEC-013 | Exact macOS minimum version, Apple Silicon/Intel support strategy, Windows support versions, installer format and build tooling. Proposed native .app/.dmg or .pkg and .exe/.msi; validate supported targets before publishing. | Open packaging choices; INS-001–002, INS-009–010 |
| DEC-014 | Embedded SQLite is the primary datastore for the single-owner desktop product. Keep PostgreSQL only as optional backward compatibility; no separate database, Docker or pgvector needed for standard install. Runtime/browser/document packaging, migration and backup implementation remain to be validated. | Owner decision (2026-12-27); INS-002, INS-006, INS-008, INS-011, NFR-REL-004 |

## 11. Living requirements and change management

### Mandatory workflow for all future coding/product agents

1. **Read current baseline.** Start with AGENTS.md and the latest version of this file. Review relevant roadmap, docs and source before planning a change.
2. **Capture requirement changes.** When the owner requests a new capability, modifies expected behavior, or clarifies a constraint, identify the affected requirement ID(s). Add a new stable ID when needed; do not reuse an old one.
3. **Clarify and classify.** A clear owner-requested change can be incorporated; ambiguous, contradictory, high-impact or security-sensitive changes remain proposals/open decisions until confirmed. Do not silently treat inferred preferences as approved commitments.
4. **Update the specification.** Revise the affected row(s), acceptance criteria, affected decisions/dependencies and relevant scenarios. Mark requirements retired with a replacement reference when applicable. Set status accurately; a newly added or materially changed behavior is N or I until reverified.
5. **Review impact.** Identify changes to tests, schema/migrations, workflows, prompts, APIs, UI, privacy, costs, release plan and external permissions. Update AGENTS.md only for durable engineering-rule changes and roadmap.md when prioritization/delivery changes.
6. **Trace and verify.** Reference requirement IDs in issues, PRs, implementation notes and corresponding tests; attach non-sensitive acceptance evidence. Do not record V without actual validation. If a formerly verified criterion changes, re-open it until revalidated.
7. **Version and log.** Update date and revision: minor increment for new/changed scope or acceptance expectations; patch increment for clarifications/status corrections; major increment for incompatible overall baseline change. Append a dated entry below with affected IDs, change summary and owner decision state. Never remove prior change-log entries.
8. **Commit and communicate.** Commit requirements with implementation where practical, or separately as an approved baseline change. Report what changed, the new revision, affected IDs, open decisions and verified implementation status. Git history retains earlier text for comparison.

Do not maintain a separate conflicting requirements copy in chat, issues or another file. Issues track work; this document tracks the latest product behavior. Security invariants in AGENTS.md remain binding; if product requirements conflict, stop and clarify before altering them.

### Change record template

| Date | Revision | Change / affected IDs | Decision / source | Implementation impact |
| --- | --- | --- | --- | --- |
| YYYY-MM-DD | x.y.z | Add/update/retire IDs; summary and changed acceptance criteria | Owner request / proposed / approved decision reference | Milestone, tests, dependencies, and status reset as needed |

### Revision history (append-only)

| Date | Revision | Change / affected IDs | Decision / source | Implementation impact |
| --- | --- | --- | --- | --- |
| 2026-12-27 | 1.0 | Initial living baseline: product scope, functional and nonfunctional requirements, scenarios, phases, decision register, and maintenance rules. | Owner requested comprehensive starting requirements based on original vision and engineering harness; default choices documented for review. | Adds stable requirement IDs and acceptance criteria; baseline documented functionality is D, all other items N pending acceptance verification. No application code changed. |

| 2026-12-27 | 1.1 | Add INS-001–011: downloadable dependency-complete macOS installation first, Windows second, simple Python module launch; add E2E-11–13, DEC-012–014 and revise P0/P6 gates. | Owner explicitly requested direct Mac/PC installation, Mac first, and simple Python launch in local development; specific packaging choices remain proposals. | New requirements are N; prioritize launcher and macOS foundation packaging. No installer or launch entry point implemented by this documentation revision. |

| 2026-12-27 | 1.1.1 | Implementation-status update for RES-001, RES-002, PRO-002, PRO-003, PRO-001, PRO-004, PRO-005, INS-003, UX-007, NFR-PRV-001, NFR-OBS-002, NFR-AIQ-002, NFR-MNT-001, NFR-TST-002, NFR-COST-001. | Phase 1 owner implementation request; local foundation acceptance evidence in [phase1-foundation.md](phase1-foundation.md). | Verified resume intake/versioning and owner-reviewed fact provenance/extraction; partial chat/preferences/answers, provider/trace contracts, one-command Linux launch and persistence. No live cloud calls or Mac installer verification. |

| 2026-12-27 | 1.2 | Adopt SQLite as primary single-owner datastore (DEC-014); add NFR-REL-004 and clarify INS-002 packaging. | Owner decided embedded SQLite is sufficient for a personal agent used by one owner. | Standard installation no longer requires PostgreSQL driver. Preserve legacy optional connection support and current local data; clean standard install verified without psycopg (14 tests passed, 1 legacy test skipped). Future job/agent persistence and backup/upgrade validation remain pending. |

### Verification evidence template

For a verified requirement, link a test/PR or add a concise record: ID(s), tested revision/commit, test or scenario name, environment (synthetic/local/authorized), date, actual result, limitations. Never include real applications, emails, private document contents or credentials in public evidence.

## 12. Definition of product acceptance

A usable milestone must meet its required acceptance criteria, report limitations and incomplete items accurately, preserve privacy and approvals, support the intended workflow with durable records, and demonstrate appropriate failure handling. A complete product release additionally requires those Must requirements assigned to the release to be verified, unresolved risks and optional deferrals disclosed, and owner acceptance of the deployment and submission policies.

The requirements baseline is never finished simply because a document exists. It evolves as the owner learns and the agent is built.
