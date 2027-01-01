# Resume workflow requirements

RES-031 uses Carlito regular and bold for the current focused résumé layout. The PDF embeds both fonts. Word uses installed fonts. Navy headings have a 1.5 pt rule. Employer dates replace the separator with a right-aligned column when the row fits. Earlier saved files are immutable. Reopen the preview before approving a changed layout.

RES-030 applies the existing evidence plan, rewrite validation and owner review to browser-resolved jobs. Build a neutral specialty line from shared source and posting terms, with a generic fallback. Reject application wording and numeric total-experience claims. Compare extracted text against ordered rows in both saved artifacts. The PDF fits within two pages without padding short sources. DOCX pagination depends on the installed renderer and fonts. Original uploads remain unchanged.

APP-024 uses approved career facts by default. The optional reviewed PDF source uses professional sections from the exact archived job attachment. Generated answers remain proposals until the owner approves them. They never promote new career facts.

APP-023 provides a confirmed manual handoff of the prepared employer tab. Synthetic checks cover cancellation, same-tab field preservation and revocation of agent controls. Automated submission and receipt reconciliation remain separate work.

APP-022 distinguishes file storage from employer attachment. Ashby preparation requires a verified form identity, a successful PDF transfer, a matching file-link acknowledgment and a visible filename in the resume field. Stop on uncertain attachment and check the existing form before retrying. No submission is authorized.

UX-018 allows a disclosed explicit tailoring request with one verified job link to skip the initial choice. Bare links retain that choice. A combined apply request carries only a presentation preference through repair and PDF review. Saving and employer transfer require separate approval. Existing original files and scoped approved answers remain available.

- Upload an existing PDF or DOCX as the trusted master resume.
- Store original files and version metadata privately; never commit them.
- On upload, create a version and activate it as the source for future tailoring.
- Future implementation: parse the selected base version, extract structured career facts, and let the user review or correct the facts before reuse.
- For each authorized application, retrieve the active base version, preserve its ID, analyze the job description, select relevant verified facts, generate a job-specific resume, validate factual accuracy and formatting, and store the generated document separately.
- Never overwrite the original resume or invent missing qualifications. Save both the base version ID and exact submitted resume version ID with each application.
- Support replacing the active base resume without altering historic application evidence. Future UI should support explicitly choosing and deleting unused base versions.
- Preserve a two-page ATS-friendly template unless the user configures otherwise.
- Store all personal career data, application answers, email and browser state under private storage or a private database. Never include unredacted private data in tracing or logs.

ONB-001–002 now follow model selection or explicit offline choice. Local extraction proposes name, email and phone from the active file. The owner can correct or leave fields blank. Confirmation stores contact details against that immutable version and opens the Agent job prompt by default. A replacement requires review again.

## ONB-003–004 · career-preferences-v1

The dashboard offers **Import and suggest roles** for a configured provider and a separate local import. This action authorizes a single request using the selected resume, without a separate fact-approval step. Raw local uploads and page refresh do not grant permission. Reconnection can resume explicitly authorized analysis. An existing resume can be analyzed from Resume import. The server checks the session and active version, bounds excerpts to 28 lines of 350 characters, filters likely contact lines and sends no profile, chat, credentials in prompts, or original document. Filtering cannot guarantee anonymity. No blind retries or provider fallback.

The model ranks five titles and references numbered excerpts and optional outlook categories. The server checks the count, normalized uniqueness and reference bounds. These checks do not establish semantic fit. Each draft persists in the private workspace by version. Review contact, roles, industries and seniority together. A stale preference snapshot is rejected. Discovery highlights literal confirmed target titles only.

### Market data attribution

[All Bright Outlook Occupations](https://www.onetonline.org/find/bright?b=0) by the U.S. Department of Labor, Employment and Training Administration, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The 2026-12-27 snapshot in `backend/outlook.json` converts 391 occupation codes, titles and categories into JSON and changes category separators. This U.S. 2025–2035 reference describes projected growth, openings or emerging occupations. It makes no assertion about location, local vacancies or employer demand today.

### Acceptance evidence · 2026-12-27

macOS arm64, Python 3.14.5. Synthetic tests in test_recommendations.py cover consent, stale requests, invalid model output, draft isolation and reuse, selected field updates and confirmed target title indicators. Full suite passed 30 tests with optional PostgreSQL skipped. Browser check with synthetic DOCX and mock response showed five titles, expandable evidence, industry, seniority and confirmation leading to Discovery. Real model ranking quality and additional geographic coverage remain unverified.

ONB-002 keeps the existing `name` field as the editable Full Legal Name candidate. Resume text alone cannot establish legal identity. Preferred Name is optional, editable and stored separately as `preferred_name`. Missing values display blank.

ONB-005 · 2026-12-27. Replace resume starts a fresh review. An explicitly labeled Preferred Name is a draft. Local extraction creates pending evidence keyed to the new version. The model option refreshes suggested preferences and offers restoration of saved values. A failed model call allows manual review or retry. The synthetic test_replace_reextracts_and_keeps_prior_confirmation covered same-name DOCX replacement, rejection of invalid files, contact changes, evidence deduplication, prior approval preservation and new mock suggestions. Regression suite passed 32, optional PostgreSQL skipped.

ONB-006. An analysis request is scoped to the active version, provider and model. Restore, retry or activation can claim a waiting request before sending excerpts. Authorization rejection can return to waiting. A timeout, invalid result or interrupted attempt requires review and explicit retry. Local-only imports and replacement files never inherit earlier consent. Older imports without recorded consent offer Connect and analyze or connection alone.

## Phase 3 — link to resume (RES-004–009, RES-011–012, UX-013)

Greenhouse, Lever, Ashby and supported Workday and Dayforce paths use existing read-only adapters. Unsupported, unavailable and unverified postings need a pasted description. A manual snapshot cannot establish availability. Identical imports reuse a snapshot. Verification dates refer to import only. Local tracker aliases, employer requisitions and imported receipt references can pause preparation. There is no live inbox or LinkedIn history lookup.

English heading and keyword rules suggest requirement groups, potential gaps and up to three lines to emphasize in place. Review the original description for context, especially when adapters flatten or limit text. Owner-approved facts supply up to six extra verbatim highlights. A separate, explicit model request can nominate up to four by index. Original wording is retained. The agent detects header lines and selects highlights and emphasis automatically. Review the preview for accuracy before saving. Correct facts in career evidence and reopen the job. Replace the base to fix source errors.

Pasting a supported HTTPS link starts import and AI tailoring automatically. Select Use my own resume before pasting to skip tailoring for the next import. Skip bypasses extraction and model suggestions. Original PDFs display inline and DOCX files download for review. Approval checks the active base ID, checksum and application history before archiving the unchanged file. The next import defaults to tailoring. The PDF appears with Rewrite and Save resume below. Changes regenerate the preview. The dashboard sends its SHA-256 digest on Save resume. A mismatch blocks saving. UX-014 derives Ready to apply from a committed resume version for that exact snapshot. Unsaved edits do not replace the previous version. Matching application records or receipts supersede readiness. Application history retrieves imported snapshots and all saved versions independently of the active resume. A saved file is preparation evidence only. It does not establish which file was submitted.

New v9 drafts use noto-v5, with 10.5-point body text when space allows, earlier page breaks for subsequent employers and job titles kept with their first bullet. Existing drafts retain their layout. Both versions use a single-column template displaying the job title directly below the name without a label, with a compact contact row, section headings and hanging bullet indents. A leading Symbol U+F0B7 followed by whitespace becomes a standard bullet in body and highlight lists before validation. PDF and DOCX extracted text must match the intended paragraphs ignoring whitespace. Wrapped PDF text is rejoined heuristically. Skill categories and adjacent bullets within the same role are ordered by job keyword overlap. A compact spacing pass retries overflow. For new drafts, the agent drops optional highlights in reverse relevance order if needed. If the base content still exceeds two pages, it asks for a shorter source or the unchanged original. Saved drafts never lose highlights automatically. Originals are exempt. Word pagination can vary. Complex layouts, unsupported glyphs and scans may need a simpler source document. Text extraction cannot establish factual correctness. Original visual styling is not preserved.

Additive private tables store job snapshots, selection metadata, reviewed version metadata and exact file bytes in the configured datastore. Version records reference the base, selected evidence revisions, prompt, model and SHA-256 checksums. Downloads verify integrity. No browser, registration, upload or submission permission follows from export.

RES-007 uses embedded Noto Sans, US Letter pages, 50-point side margins, a centered 20-point name, 12-point navy headings and 9.5-point body text. DOCX requests the same family. Word font substitution and page breaks can vary by viewer. The PDF is the authoritative paginated artifact. See backend/fonts/OFL.txt for font attribution and license.

## Conversational rewriting (RES-012, RES-014)

Rewrite opens a local greeting on a tailored preview. Recognized requests to remove a trailing job reference from the title use title-cleanup-v1 locally, even offline. The displayed title is stored with the draft and used by later turns. The original job title and requisition remain unchanged. For other edits, each Send authorizes a single call to the current model with the job title, first 12,000 description characters, the request, up to four preceding rewrite exchanges, and editable paragraphs with source and current wording. These excerpts may contain personal information. Contact filtering is best effort. The separate chat, profile, tracing and external actions are disabled for this request. The app keeps the conversation in the open review only. Provider data policies still apply.

The rewrite-v1 prompt requests a reply and up to eight paragraph replacements. Only recognized summary prose, bullet items and selected approved highlights can be edited. The backend checks source IDs, numbers, qualifiers and vocabulary using a limited set of substitutions. This conservative check can reject legitimate phrasing and cannot prove semantic equivalence. The owner must compare changes and confirm accuracy. Correct employment details and new evidence in the source resume or career facts first.

Each valid change creates a private selection linked to its parent, job, source fingerprint, model and prompt version. Draft selections include replacement text, but no dialogue. Clarifications and rejected edits keep the current PDF. Undo retrieves the parent without a model call. A saved draft with matching evidence reopens with its edits. Leaving the review discards conversational context and unsaved work is not automatically restored. Save checks the PDF digest and creates a new archive version. No rewrite changes the original file, approves a career fact or submits an application.

## Job-specific first drafts (RES-015–017)

After the sharing notice, pasting a job URL, submitting a typed URL with Enter or submitting manual details authorizes one tailor-v10.12 run on the connected model unless the original-file choice is checked. Opening My jobs never starts a model call by itself. Starting a new run requires an explicit action. Drafting uses one model call. AI Review is an optional separate request. A separate request context is used at each stage. The reviewer uses the same model as the writer, so errors may be correlated. No tools, general chat history, traces or application actions are enabled.

1. The same response supplies requirement quotations and edits. Local checks reject unverified quotations and require at least two distinct matches.
2. The writer receives the complete posting, editable targets and indexed base body and approved facts. Contact filtering is best effort. The summary may combine cited passages. Each bullet must cite itself first. Within a recognized experience section, a dated heading followed by at most one title line and consecutive editable bullets defines a role group. Other bullets in that group and approved projects linked under RES-021 may supply additional evidence. If groups exist, require at least one edited pair in which one bullet also cites the other. If no safe combination is possible, stop without approval. Unrecognized or isolated bullets can cite only themselves. Numeric literals must remain on the original bullet in order. The reviewer checks ownership, duplication, attribution and inferred connections against the cited passages. Grouping is heuristic and requires owner review. No original file is sent.
   For seven or more consecutive labeled entries under a recognized technical skills heading, the writer chooses four to six source IDs in relevance order. The renderer uses the evidence-linked replacements for those topics in PDF and DOCX. It suppresses a recognized redundant professional headline in a three-line header on new AI drafts. Older drafts retain their layout.
3. The app compares normalized replacement text against other job selections with the same source fingerprint locally. A duplicate set blocks preview even if the headline or order differs. This check does not detect all paraphrases. The reviewer assesses whether the opening and examples address distinctive job requirements. Local checks enforce source references, numeric constraints, coverage, meaningful changes and the two-page render limit. These checks cannot prove factual equivalence or predict screening results.
4. On explicit AI Review only, the reviewer sees the proposed replacements, evidence and posting in a fresh request without writer conversation or previous verdicts. It assesses factual grounding, relevance and readability. Missing qualifications are reported separately from defects. Review checks the job, current selection, model session, evidence fingerprint and preview checksum. Malformed review output gets one review-only retry with identical data and a safe format hint. Provider errors stop the operation. Feedback is transient, clears on PDF changes and never updates the draft.
5. Drafting errors require explicit retry. Local checks include numeric consistency, some unsupported skill and qualifier checks, control characters, contact patterns, source overlap and token similarity. They cannot verify every semantic claim. The owner must compare the PDF with their source and confirm accuracy before saving. Successful draft selections persist criteria, citations and changes privately.

Original files and job-only uploads do not enter the pipeline. Follow-up Rewrite uses the separate conversational editor. A saved version is preparation evidence only.

While a request is pending, the workspace displays a green galloping horse and elapsed time. Reduced motion uses a still horse. The timer measures elapsed time only. The panel clears on success or failure.

RES-011 recognizes HTTPS links on temporal.io with a /careers/{UUID} path. The app looks up that exact UUID on the Temporal Ashby board and checks its listed application page. Missing or unverified jobs fall back to manual entry.

### Evidence coverage (RES-005, RES-006, RES-008)

The same drafting call reports up to six important gaps as verbatim job excerpts. Related source IDs indicate partial evidence. Empty source lists indicate missing evidence. The preview presents these separately from the resume in Review job matches. These are model judgments. Local checks verify excerpts and source IDs, not the truth of each inference. No model suggestion is promoted into career memory.

Reconstructed text must retain recognized technologies shared between the posting and the labeled skill list. New initial edits containing a contiguous eight-token posting sequence absent from their cited passages fail local validation. This heuristic can flag legitimate terminology and cannot detect all unsupported paraphrases.

### Career evidence in v9 (RES-015–017)

SQLite holds the reviewed career facts. Each run builds a fresh index from the immutable base body and the latest approved, contact-filtered records. The writer sees local aliases and categories. The selection binds cited fact aliases to record IDs and revisions and saved versions include these references. Facts can support summary and expertise. Employment bullets may also cite reviewed role-specific projects under RES-021. Drafts and comparison documents never become verified facts automatically.

A partial set of edits fails validation. Up to 40 replacements are supported, subject to provider and input limits. The author must review accuracy because source links alone cannot establish entailment. Unrecognized sections, contact fields, employment headings and credentials remain under local control.

### Master career profile and local review (RES-018, RES-019)

Career memory shows original source passages separately from confirmed facts. The v10.1 local comparison service takes curated candidate statements and short excerpts. It checks each reference against its PDF page before storing the original index and pending facts together in SQLite. It retains source labels, page numbers, excerpts and document hashes. It does not activate alternate resumes. Matching an excerpt verifies provenance only. Conflict labels flag changes of scope for owner review. Duplicate detection uses normalized text, with semantic consolidation during curation. The original index recognizes standard English section names and pipe-separated employment dates. Replacing the original switches the active index, leaving earlier comparison context and confirmed facts intact.

In v10.2 use **Add a fact** or start a message with **Remember:** to draft one statement locally. Include employer and project where applicable. The regular chat model has no write authority. Local proposals and review actions bypass model history. **Confirm and remember** approves the displayed wording. **Edit** allows correction before confirmation. **Ignore** rejects a claim while keeping an audit record. **Later** defers it within the session. Decisions use the existing revision checks. Revisit Career evidence for corrections or withdrawal. Approved facts remain subject to existing workflow-specific sharing permissions and sourcing rules.

### First upload and optional questions (ONB-007, RES-018/019)

Every new base upload, including replacements, indexes the specific immutable version locally into SQLite. English section and date patterns identify role headings, titles, source skills, experience, projects and education. Date ranges can use a pipe or whitespace before the dates. The contact filter is best effort. Unreadable files, files over 300 extracted lines and unrecognized sections may require manual entry. Previously indexed profiles are preserved.

The local planner chooses up to three distinct prompts about tools, scope, outcomes, an example or an unclear role. It displays the supporting passage. When authorized role suggestions exist, passages cited by those suggestions receive priority. No additional model request is made. Questions are optional and are not chat history. Confirm contact details and open either Career memory or Apply Workspace.

Answer with a self-contained fact. Review answer saves a pending record linked to the source question. Confirmation and correction use normal revision checks. Skip permanently closes that question for the upload. The question resolution and optional pending fact share a transaction. Replaced versions cannot accept further answers. Existing confirmed records remain separately reviewable.

### First-draft matrix and plan (RES-020)

One structured model response returns ranked supported criteria, related or missing requirements, expertise choices and criterion-linked edits. Each supported posting excerpt has a priority, direct or transferable classification and source list. Each must share evidence with at least one associated edit. An unproven excerpt with related evidence is unconfirmed. One without evidence is a gap. Neither can serve as an edit criterion. Only original passages and approved career facts enter the evidence pool. The model selects important requirements, so coverage is not exhaustive. Classification and meaning require human review.

The opening addresses criterion zero. Expertise follows selected order. Within each recognized group of employment bullets the renderer applies criterion rank and then writer order. Other sections retain original order. The plan is attached to the selection and shown with supporting passages under Review job matches. It describes the first draft only. Optional AI Review and owner approval remain separate.

### Verified role projects (RES-021)

During review, choose a work history entry or keep the default general evidence setting. Confirmed records can be relinked in Master career profile. Each link pins the base version and heading index. Changing text without reconfirming the link clears it. Older reviewed comparison facts can qualify if their original version matches, their scope uniquely matches an employer and the statement starts with an explicit matching employer attribution. Ambiguity requires manual linking. The application does not modify prior records during inference.

Only the approved evidence aliases for the corresponding dated role are eligible on its experience bullets. Contact filtering and the original numeric constraints still apply. The initial plan reports distinct cited fact and bullet counts. Citation checks cannot establish every semantic relationship between projects, clients and outcomes. Review the exact draft before saving.

### First-draft latency (RES-022)

For GPT-6.3 Astra through ChatGPT, v10.12 requests low reasoning effort and compact JSON rows. The request includes role groups and project links once. The validator retains the complete permission map. The decoder reconstructs expertise order from the edit rows and validates the standard draft before applying all existing evidence, coverage, duplicate, and export checks. Other providers and optional review retain their existing request formats.

Time from the saved posting preview request through validated PDF delivery, including generation and rendering. Exclude link retrieval and optional review. Record failures and retries separately. Never count a cached preview or a later success as a first-pass result.

### Accomplishment layout (RES-023)

In v10.6 Astra supplies space-separated source IDs for each edit. Each reviewed passage can contain two independent actions. The noto-v6 renderer separates sufficiently long sentence pairs with recognized action verbs into adjacent bullets. Both share the parent passage’s citations and remain one editable unit. PDF and DOCX use the same text and order. The regular layout uses 11-point body text, blue employer headings and bold role titles. A compact layout remains available to meet the PDF page limit.

### Engineering accomplishments (RES-024)

Both v10.7 writer prompts ask for an engineering constraint, the decision and mechanism, and a documented result or operating scale where supported. Missing links must be omitted. Keep related decisions and outcomes together and separate distinct projects. The existing evidence, metric and role checks still apply. Review causal claims manually because literal source checks cannot establish causality.

### Evidence selection and space allocation (RES-025)

Before writing, v10.8 ranks reviewed projects within each verified role by uncovered job terms, giving extra weight to title and technology matches. It recommends up to two IDs per original bullet, capped at ten per role. The full evidence remains available. Each linked role receives a target of 30 words per passage plus a share of up to 120 additional words proportional to distinct matched terms, capped at 50 words per passage. These are writing targets, not enforced lengths. The audit records the plan. Each bullet receives its original numeric literals in order and the local validator checks them again. Term matching may miss synonyms.

### Compact citations (RES-022, RES-025)

V10.9 uses the first explicit source ID as the destination of each Astra edit. An empty source list fails validation. A criterion has one planned anchor ID. Gap rows carry space-separated IDs or an empty string. Python expands the rows before running the existing validation and export steps. Role allocation and evidence availability remain unchanged. Compare the first validated preview with the prior version for coverage, depth and readability. Time the provider stage separately to identify service latency.

### Focused experience bullets (RES-026)

V10.10 requests one or two standalone action sentences per experience edit, aiming for 16–24 words each. Noto-v7 splits recognized action sentences in edited bullets before PDF and DOCX rendering. Short fragments stay attached. Each group retains its original edit, citations, employer and sequence. Word counts guide writing and never trigger truncation. Earlier templates retain their existing layout.

### Role bullet budgets (RES-027)

V10.11 assigns 7–8 bullets to the first employment group, 5–6 to the second and 2–3 to each earlier group in résumé order. Noto-v8 chooses a count near 23 words per bullet within those ranges and prioritizes splitting independent action pairs that improve length balance. It keeps all original edits, even if there are too many passages or too few independent actions to meet the target. The 20–26 word target applies to the average. Review individual outliers in the PDF.

### Frozen comparison baseline (RES-028)

Use the frozen v10.11 writer, noto-v8 rendering and GPT-6.3 Astra with low reasoning effort. Keep the saved posting and approved evidence constant per role. Measure sequential fresh requests from preview entry through PDF generation or rejection. Exclude provider setup and link retrieval. Report any retry separately. Keep snapshots, private timings and PDFs outside Git. A successful export still requires review for role fit and factual accuracy.

### Job-specific positioning (RES-029)

V10.12 counts posting phrases associated with hands-on delivery, enterprise adoption and cross-team leadership. It ranks original bullets and approved facts by related vocabulary and requested technologies. Up to eight recommendations guide the opening and prioritize relevant projects within verified roles. The writer derives the objective from the posting when no category matches. These hints never establish qualifications. The plan stores the focus and recommended IDs.

The writer receives participation verbs per approved project and must pair each criterion with an explicit matching citation. Existing rejection checks remain active. Human review should check the scope of adoption metrics and ownership claims, especially when an internal project is being used as evidence for a customer-facing role.


## Agent v12.0–12.3 (UX-015, MEM-020)

RES-016 keeps the most recent repairable draft in server memory. A single-use random reference expires after 15 minutes or on restart. Repair requires the same model session, job and source fingerprint. The model receives prior output as untrusted data with validation feedback. For malformed Astra drafts, send only the failed output and a safe format diagnostic for re-encoding. Validate the result as a complete draft. It can propose replacement edits and a corrected evidence plan. All original evidence, coverage, similarity and rendering checks still apply. No automatic call, approval or submission occurs.

APP-019 routes explicit apply phrases through per-version confirmation. The browsing tab remains independent. After attachment, the managed browser rechecks previously matched fields and restores only empty controls. Conflicts remain for human review. Edit in browser checks the job, version and page identity and never triggers a new upload.

UX-016 and UX-017 keep the original link available on demand. Posting and resume views share the right panel with a view of the authorized form. Frames are scoped to the active job and approved version, checked against the expected page and returned without caching. After fill the panel overlays available text fields on a review snapshot. APP-020 checks a temporary field token, the job and version, label, control type, visibility and previous value before changing a field. The panel verifies the resulting text on blur. Refresh invalidates old tokens. Edit in browser restores the managed browser for direct edits. Switching views never uploads a file.

Agent is the default after model choice. The direct Apply Workspace still supports its disclosed automatic paste flow. In Agent, a link authorizes inspection only. Existing verified job adapters supply text. A restricted temporary browser checks supported Ashby and Greenhouse headings for an optional snapshot. A missing snapshot never grants new permissions. Inaccessible links can be replaced by employer links or manual text.

The current question determines what yes means. The salary question stores an annual USD preference. The tailoring question authorizes one job-specific draft. Choosing the original bypasses model writing. Review and save bind the checksum to the job. The local focus checkpoint holds references to the active base, posting, layout, checksum and saved version. Reopening renders an existing draft or loads the archived file. A new base invalidates the focus. Transient conversational instructions are not a durable approval record.

Preparation uses a new isolated window and separate authorization. A browser-isolated listener accepts trusted owner edits to recognizable annual USD base range controls in the verified main document. It does not read unrelated answers, transfer preferences to the page, or approve terms. Changes from page scripts and stale writes cannot supply a new salary preference. Use Preferences for unsupported formats.

APP-021 maps exact recognized labels to reviewed contact information, unambiguous resume links and approved facts. Project stories select short first-person facts from one employer and retain the 150-word cap. Reusable profile answers and intentional blanks are stored in the answer bank. Motivation and personal written replies are keyed to the posting. Unknown supported fields appear one at a time in chat. Answers require a matching blank control in the active review session. No inferred pronouns, consent, eligibility or submission.

RES-032 adds fast writer instructions and a targeted repair for aggregate tenure or application wording in browser workflow edits. The final export check still covers the complete draft.
