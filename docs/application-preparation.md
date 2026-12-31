# Application preparation through v13

APP-027 routes returning Workday drafts with prior transfer attempts to manual attachment review. Chat cannot control a detached browser or authorize another upload from that prompt.

## Chat handoffs (APP-027)

At a login or challenge, complete the browser step yourself and reply “Done” or “I’m signed in”. The workflow rechecks the job. A completion message grants no new approval.

After a supported Workday upload, the agent checks for uniquely labeled, editable annual USD salary, LinkedIn, GitHub and portfolio inputs. It can use approved answers or ask one question at a time. Choose **Fill once** to avoid saving, **Fill and remember** to save after readback, or **Skip for now** to leave it for manual review. Salary is posting-specific. Approved public links can be reused on matching applications. After a manual edit, “Done” checks the original field without saving its contents.

A dashboard reload retains the question while the same browser control is available. If the server restarts or the field changes, review manually. Answer handling returns to review without repeating file transfer. Unknown fields, uncertain transfers and final submission remain with the owner.

APP-025 accepts a direct Workday link when a branded intermediate page cannot be read. The Huntington adapter checks the rendered posting header, employer evidence and requisition against the posting URL. On localized autofill pages, it requires the same tenant, career site, requisition and visible title. Sign-in and account creation are owner actions.

For the signed-in LinkedIn layout, URL-002 checks the visible company link and role against the document title and locates About the job. The Peraton adapter reads the official responsibilities and qualifications, checks the visible requisition against the linked iCIMS job ID and stops before account access. After saving, choose Prepare application to authorize an attempt on this job.

## Hybrid Computer Use pilot (APP-026)

The LangGraph flow checks the official URL, observed Apply destination, job ID, description, salary, tracking history and approved document before form work. Access is limited to the recognized tenant and posting path. An unavailable hostname pauses before transfer. Check the official posting and choose Review and retry for a fresh check. A timeout or uncertain file transfer does not authorize a second upload.

Playwright reads visible input types, assigned labels, autocomplete hints and geometry. If enabled by the Agent confirmation, the connected OpenAI or ChatGPT model can pair numbered fields and nearby labels in a locally rendered blank diagram. Only recognized contact labels and positions appear in the image. Real page screenshots and field values are excluded. The model returns integer pairs only. Invalid output, unknown labels, duplicate mappings, unsupported providers and conflicting controls leave work for the owner. This mode can incur provider charges.

The browser checks form identity again, moves the pointer and fills supported blank controls. The existing answer bank supplies approved values within scope. File selection requires an unambiguous resume field and the current approved PDF. Only recognized dedicated upload paths are allowed. Review any unmatched fields and attachments yourself. This pilot does not automate passwords, CAPTCHA, account creation, consent, multi-page progression or submission. It does not control the rest of the desktop.

## Browser resolution and review (URL-001–003, APP-025)

Agent paste and Apply Workspace call the same intake. LinkedIn and Workday enter the resolver directly. Other unsupported links offer browser inspection. Recognized direct adapters keep their existing checks. A visible job and Apply control, a human checkpoint, a closed or applied notice, or bounded timeout determine progress. An observed LinkedIn safety link is decoded before navigation. No sign-in or CAPTCHA automation is allowed.

The private directory contains browser_profiles/job-resolution (dedicated persistent credentials), job-checkpoints.sqlite3 (LangGraph thread), and the job_workflows table in the business database. Treat all three as sensitive. Stop the application before moving or resetting these together. Only workflow identifiers and routing state enter checkpoints. The local trace masks titles and paths except numeric job views, omits queries and records observed states, wait conditions and elapsed milliseconds. Resolution tracing to LangSmith is disabled.

The graph pauses for owner choice, human authentication and PDF approval. On resume it rechecks identity and history before controlled transfer. Workday preparation requires a matching employer, role and requisition in the form. Only a recognized same-origin multipart endpoint may receive the exact approved file once. Uncertain transfers require manual inspection. Parsed contact fields are compared against the reviewed profile. Only exact posting-scoped answers can fill LinkedIn or expected salary. Unknowns remain for the owner. No Next, Submit, Enter, or CAPTCHA solver is part of the adapter. Unsupported tenants may need manual completion in a regular browser.

Run the isolated UI fixtures with `HQM_BROWSER_TEST=1 python -m unittest discover -s tests -p test_resolution.py` using Edge. Set `HQM_TRACE_TEST=1` for sanitized fixture traces. These tests intercept employer navigation and simulate model responses.

APP-001–005, APP-007–008, APP-017–018 cover the first preparation workflow.

A same-origin Apply request authorizes one job and one current PDF. The service checks local application history and imported receipts, reloads the official job, compares identity and content, and verifies the archived checksum. It checks the current local packet again before filling, before upload and at review. A per-process guard keeps one window active for each imported job. Each window uses an isolated browser with no shared session or downloads.

Ashby uses the dedicated résumé field and upload-handle operation. Greenhouse prepares signed upload fields and uses native browser upload progress. APP-022 also permits narrowly matched Ashby draft saves, city lookup and a single file-link operation bound to the returned upload handle and form identity. The form must acknowledge the link and display the filename. During managed preparation the submit event and submission endpoints are blocked. The application contains no submit action. A storage response alone cannot confirm attachment. Treat any interrupted transfer as uncertain and check before repeating. Closing a session cannot revoke remote storage.

Fill recognized blank fields only. For Ashby, match approved posting-specific answers to exact US location and eligibility questions. Preserve existing selections and flag conflicts. Greenhouse first/last fields require a two-part name. Check the phone country and any remaining fields manually. Challenges, unsupported destinations, changed postings and duplicate history stop preparation. Account creation, unapproved sensitive answers, navigation to another step and submission are outside this release. The private preparation event table records job and version IDs, timestamps, phases and field names. Review events are distinct from application history and cannot confirm a submission.

Run `HQM_BROWSER_TEST=1 python -m unittest discover -s tests` with Edge for the offline fixture test. The synthetic pages intercept navigation and simulate storage. Live runs require separate job-specific authorization. Never use real application documents in the regression suite.


## Manual browser handoff (APP-023)

The Agent conversation offers Take control for reviewed sessions. Confirmation binds the current job and version. The service checks the current page and local packet, brings the same tab forward, detaches salary tracking and invalidates form views, pending questions and edit tokens before releasing the managed submission guard and HTTP routing. The owner can then use the employer site directly. The isolated window stays tied to the running dashboard. A handoff event provides no evidence of submission. Check the employer receipt before preparing another application.


## Written answer review (APP-024)

Recognized professional text areas take priority over optional profile questions. Requesting a draft shares the question, role title and approved facts with the selected model. The separate PDF option includes professional sections of the reviewed file. Model calls exclude chat history and tracing. The application checks quoted excerpts against the source and checks numeric claims against those excerpts. The owner must still verify meaning and scope. Missing evidence requires owner input.

Drafting and editing in chat leave the form untouched. Approval rechecks the live job, version and empty text area before filling and saving a posting-specific answer. Skipping advances without saving a blank preference. Consent, eligibility, demographics and legal statements are outside this drafting feature.
