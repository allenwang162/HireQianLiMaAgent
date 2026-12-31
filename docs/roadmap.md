# HireQianLiMa development roadmap

APP-027 routes returning Workday drafts with prior transfer attempts to manual attachment review. Chat cannot control a detached browser or authorize another upload from that prompt.

APP-027 adds chat continuation after sign-in and supports scoped answers on recognized Workday forms. Live multi-page Workday progression and broader question coverage remain open.

RES-031 applies the Carlito layout to current tailored drafts. Verified the two-page PDF, extracted text, heading rules and Word styles. Saved artifacts and unmodified originals retain their own formatting.

APP-025 now recognizes the Huntington Workday header, structured employer name and rendered requisition. Direct intake and tailoring were verified live. The intermediate branded site still needs a resolver.

URL-002 now handles the signed-in LinkedIn paragraph layout. Live Agent intake reached the resume choice on an employer page linking to iCIMS. APP-026 adds a v13 pilot for the verified Peraton iCIMS path. Isolated tests cover field mapping, redacted diagram review by a simulated model, profile and PDF transfer checks, login interruption and explicit recovery after a DNS failure. The live employer link failed hostname resolution. Validate live access, questions, file transport and vision compatibility before expanding the origin list. Arbitrary desktop actions, general multi-step completion and screenshot history are still pending.

URL-001–003, RES-030 and APP-025 add a persistent browser route alongside the existing direct adapters. A signed-out Agent paste reached the login interrupt. Synthetic tests cover the signed-in browser chain, checkpoint restoration, approval and one upload. Next verify authenticated employer transitions and actual Workday upload and parser variants with owner consent, plus native Word pagination. Lever, Easy Apply and generic form automation remain out of scope for the current adapter.

UX-019 keeps five primary destinations visible and groups the remaining workflows under More tools. The Application toolbar handles managed browser edits. Take control remains a separate confirmed handoff.

APP-024 introduces chat review for professional application responses. Initial coverage includes agentic delivery, production testing, Azure experience, motivation and a project story. General question interpretation remains planned.

APP-023 provides a confirmed manual handoff of the prepared employer tab. Synthetic checks cover cancellation, same-tab field preservation and revocation of agent controls. Automated submission and receipt reconciliation remain separate work.

APP-022 verifies the Ashby attachment and supports exact posting-specific city and eligibility choices. One live form reached review with the attachment and all requested selections visible. Other form variants need separate verification.

UX-018 adds a combined chat request for PDF tailoring and reviewed form preparation. Synthetic coverage checks restoration and transfer cancellation. Live employer verification of this shortcut remains pending.

The [living product requirements](requirements.md) specify the canonical expected behavior, stable requirement IDs, acceptance criteria and verification states. This roadmap tracks delivery order; update both documents when requirements or milestones change, following the requirements change-management procedure.

## Conversational workspace v12.0–12.3

RES-016 adds opt-in repair in Agent for similarity, opening, evidence-plan and Astra response format failures. Initial generation remains a single call. No automatic retry.

APP-019 adds post-upload contact verification and access to the open managed form. Synthetic tests passed. Delayed employer-side parsing still requires visual review.

UX-016 and UX-017 keep the posting, PDF and managed application view in one workspace. APP-020 enables supported text edits after autofill. Other controls remain in the managed browser. Live employer validation of the new view is pending.

UX-015, ONB-001, RES-015 and MEM-020 are implemented for local testing. Synthetic Edge coverage includes onboarding, inspection through a simulated feed, salary memory, tailored PDF recovery, approval and original reuse. Read-only Ashby and Greenhouse browser snapshots are best effort. Live site coverage, reuse of the inspection window for preparation, broader question handling and submission remain future work.

## Completed in initial foundation
- Local FastAPI upload UI and endpoint for base PDF/DOCX resumes.
- Private, immutable base versions and persistent active-version pointer.
- Environment template, Git ignore rules, and synthetic tests.
- Local-only development setup; not a production-ready deployment.

## Phase 1 implementation progress

- Implemented Python module launcher, typed career preferences, reviewed resume candidate facts, revisioned answer bank, LangGraph read-only chat, optional OpenAI adapter and metadata-only LangSmith opt-in.
- SQLite is the chosen primary private embedded datastore for development and installed desktop releases. SQLAlchemy retains the previously tested PostgreSQL 16.2 adapter only as an optional legacy compatibility extra. Standard install needs no separate database.
- Fresh Python installation and synthetic API/HTTP tests verified; see [Phase 1 foundation evidence](phase1-foundation.md). Remaining: validate Mac launch/packaging and live integrations if owner enables them, future migrations, downstream matching/answer applicability, usage accounting and long-running workflow checkpoints.

## Phase 2 in progress

[Manual job discovery](phase2-discovery.md) includes multi-board reads, optional public search, application-page checks, ranked results, local decisions, history imports and partial-source reporting (JOB-001–012, JOB-014–018). Next validate live authorized search, expand source resolution and pay coverage, add authorized history sync, then durable scheduling. Keep application automation separate.

## Phase 4 in progress

[Application preparation](application-preparation.md) covers v11.0–11.1 (APP-018) for direct Ashby and Greenhouse postings. Verified contact fields and saved PDFs are supported. Account handoff, multi-step navigation, custom answers, submission, receipts and recovery remain future work.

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

## Owner-requested onboarding sequence (revision 1.7)

1. LLM-001–003 model setup is implemented with synthetic provider tests and local browser checks. Live account validation remains pending.
2. UX-009–010 and ONB-001–002 add the sidebar, model-first progress, resume review and the original discovery home (superseded by UX-013). JOB-015 has one optional Greenhouse board with first-seen tracking. Synthetic tests and desktop UI smoke are recorded in Phase 1 evidence.
3. ONB-003–004 add market-informed role drafts on resume import and confirmed title indicators. Synthetic tests and browser smoke passed. Next evaluate live recommendation quality with approved data and extend discovery to matching, verification and additional permitted sources. Mac packaging remains a separate release gate.

ONB-002 now separates Full Legal Name and Preferred Name. Synthetic restart and legacy record checks passed.

ONB-005 replacement extraction is implemented with synthetic same-filename and mock provider regression coverage. Live model validation remains pending.

LLM-004, ONB-006 and UX-011 now support remembered macOS connections, authorized recovery and corrective messages. Native synthetic storage and mocked workflow checks passed. Live OAuth renewal and signed-app Keychain isolation remain open.

UX-012 uses the complete portrait PNG in a white sidebar with sage navigation and retains the emblem for the browser icon. Native desktop icons remain part of installer work.

JOB-019 adds experience-first comparison with private priorities and provisional résumé evidence. Owner evaluation on real matches remains pending.

JOB-020–021 replace the starter board set with public index discovery, a seven-day initial search and persisted new-only scans. JOB-021 now targets up to 20 qualified results across employers. Validate broader ATS coverage, delayed indexing and ranking recall before calling Phase 2 complete.


JOB-022–027 add the checkpointed LangGraph workflow, employer registry, verified-entry and review states, optional evidence-based assessment, deterministic point breakdowns, application events and in-process daily reports. Synthetic graph recovery and browser checks passed. Remaining work includes authorized email and LinkedIn connections, live model evaluation, broader eligibility parsing, Workday and Dayforce coverage, scheduler recovery outside the running application and calibration against owner feedback.

## Phase 3 in progress — Apply Workspace

The link-first path takes priority while Phase 2 remains available. ONB-001, UX-013 and RES-004–009/011–012 cover intake, local review, optional model selection of approved highlights and versioned downloads. Synthetic verification covers both file formats and restart retrieval. Next validate section-aware editing, evidence-linked rewrites, complex layouts and two-page pagination. Live employer and provider validation remains open. Phase 4 browser assistance and submission authorization are separate.

UX-013 and RES-008 now prioritize automatic PDF preview, optional adjustments and one-click local approval. Synthetic checks verify the downloaded PDF matches the preview. Browser-specific PDF viewer compatibility and multi-column source layouts still need broader validation.

RES-007 now handles Symbol list bullets during PDF preview and DOCX export. Other unsupported glyphs still require validation.

Phase 3 RES-013 adds original-file approval alongside automatic tailoring. RES-007 aligns generated PDF and DOCX styles. Verify pagination on additional Word versions.

Phase 3 RES-007 and DEC-006 enforce two pages for tailored PDFs using Noto Sans and a second spacing pass. Oversized drafts stop for review. Additional work remains on complex PDF extraction and evidence-grounded rewriting.

RES-007 now uses the job title alone under the name in tailored PDF and DOCX headers.

Phase 3 UX-013–014 separates link intake and resume review from Application history. Durable saves mark readiness without submission. Phase 4 will need explicit linkage between actual submissions, artifacts and receipts.

Phase 3 RES-014 adds a constrained rewrite conversation with source-linked edits, PDF regeneration, comparison, undo and owner approval. Simulated provider tests cover both adapters. Live quality evaluation, additional section support and broader semantic validation remain open.

RES-014 supports local removal of trailing requisition IDs from resume headers with undo and review. Posting snapshots retain their source title.

UX-013 and RES-013 simplify review to automatic layout, optional original file, Rewrite and Save resume. Contact detection and optional highlight reduction run locally.

RES-015 introduces one-job AI drafting and RES-013 adds job-only uploads. Live rewrite quality and ATS readability evaluation remain pending.

The first live RES-015 trial returned a structured response but failed the combined quality gate. No revised document was accepted. The revised prompt and more specific rejection messages require a fresh live evaluation.

RES-016 uses separate analysis, writing and fresh-context review calls on the selected provider. Version 6 keeps factual and safety checks blocking while allowing optional editorial suggestions. A live dashboard run verified the running horse panel and elapsed timer, followed by a two-page preview with four edits and an optional suggestion after two reviews. This verifies one case. Consistency across postings remains open.

RES-015 v7 adds job-specific expertise selection, duplicate wording checks and explicit formatting-only labels. A synthetic two-posting test covers distinct PDF content using the same base. Live comparison across roles remains pending.

UX-013, RES-013 and RES-015 now run tailoring directly after link intake. The original-file choice applies to one import. A headless browser test with synthetic responses verified the horse, PDF review, opt-out, duplicate prevention and recovery. Run `node tests/apply_intake.cjs` with Playwright available to Node and optionally set `BROWSER_PATH` to a Chromium executable.

RES-011 supports Temporal careers links via the existing Ashby adapter. Synthetic coverage includes exact identity, duplicate imports, closed listings and host restrictions.

RES-016 v7.1 retries malformed reviews without regenerating the draft. Synthetic tests forced recovery and exhaustion. A live two-page preview passed on the first review, so live retry behavior remains unobserved.

RES-015–016 v8 combines analysis and writing in one call. Optional AI Review checks the current PDF without rewriting. Synthetic browser and API checks verified consent and retry isolation. A live two-page draft passed after a prompt adjustment. The successful run took 28.3 seconds including import. The sub-20-second goal remains open.

RES-005/006/008 v8.1 adds technology retention, posting-overlap checks and partial or missing evidence in first-draft review. Synthetic checks passed. Full live generation and screening outcomes remain unverified.

RES-007 and RES-015–017 v9 rebuilds editable passages and labeled expertise with source citations, approved career fact revisions and a revised two-page layout. Synthetic checks and a live single-posting preview passed. Broader job coverage, generation reliability, latency, and owner acceptance of the comparison remain open.

RES-018–019 (v10.1 and v10.2) add a local source index, curated PDF comparison intake and owner-controlled fact review in Agent chat. API checks cover provenance and restart persistence. Automated comparison of arbitrary new PDFs and employer-specific assignment of approved claims to experience bullets remain future work.

ONB-007 / RES-018–019 (v10.2.1) indexes the original on upload and offers optional, source-linked career questions. Fresh Edge onboarding passed with a simulated model and offline. Restart and replacement checks passed. Extraction uses English text patterns and has limited coverage of unconventional layouts.

RES-020 (v10.3) links ranked job requirements to cited evidence, plans section coverage and preserves role-local bullet ordering across both formats. Synthetic validation, the expandable browser matrix and a live two-page preview were checked. Classification remains model judgment requiring owner review.

RES-021 (v10.4) links reviewed project evidence to individual positions, supports reassignment in chat, and checks scope during drafting. Synthetic API, browser and live generation checks completed. A live draft required manual removal of two editorial asides. The new filter blocks those patterns, and broader semantic verification still requires owner review.

RES-022 (v10.5) uses compact Astra draft responses and low reasoning effort. The first live run missed the under-20-second goal. Further work should measure provider latency and first-pass validation across postings before claiming the target.

RES-022–023 (v10.6) adds shorter evidence references, flexible bullet presentation and revised typography. Two single-call previews passed validation but both exceeded 20 seconds. Consistent latency and comparison quality remain open.

RES-024 (v10.7) adds engineering decision and outcome guidance to both writer prompts. The first benchmark passed validation and showed more implementation detail. Earlier roles and consistent sub-20-second delivery remain open.

RES-025 (v10.8) ranks complementary project evidence and suggests role-specific word budgets. The live retry increased project coverage. First-pass reliability and the RES-022 latency goal remain open.

RES-022 (v10.9) reduces Astra response metadata while retaining the role allocation plan. The first live run preserved project coverage. Provider time alone exceeded the target.

RES-026 (v10.10) introduces focused experience sentences and the noto-v7 layout. A live comparison showed shorter bullets and unchanged project citation counts. Evaluate bullet density across additional roles.

RES-027 (v10.11) balances bullet counts by role and average length. The live benchmark met the ranges. Individual long bullets and consistent latency remain open.

RES-028 designates tailor-v10.11 and noto-v8 as the frozen comparison baseline. Preserve this reference when testing subsequent versions. Cross-role first-pass reliability and latency remain open.

RES-029 (v10.12) adds objective-based evidence selection and explicit participation and mapping guidance. Three first attempts passed in one comparison. Broader reliability, scope precision and latency remain open.

The working version for owner testing is v10.12. Keep v10.11 frozen for comparisons under RES-028. Phase 4 preparation has begun.

APP-021 supports recognized names, public profile links, owner-provided pronouns and pronunciation, motivation and a short evidence-based project story. Synthetic checks cover chat and reusable answers. Employer-specific dropdowns and declarations remain manual.
