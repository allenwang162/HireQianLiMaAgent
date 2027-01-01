# Application preparation through v14.5

APP-048 lets the pinned browser recognize an existing Workday draft when the application method disappears from its URL. The agent compares the saved route locally without navigating away. Live attachment verification remains pending.


## Workday manual control (APP-047)

Workday handles ordinary same-site draft requests in the dedicated tab during both manual and assisted editing. Keep that tab open. Wait for saves to finish before choosing **Continue** or **Check saved attachment**. Both return control to the agent for job and attachment verification. QianLiMa still blocks known submission routes. Only the owner may submit after review.


## v18.0 Workday recovery (APP-045)

Agent chat looks for a unique visible Continue Application link on a matching Candidate Home row. It reuses the dedicated application tab and checks the site, location and job slug. Sign in directly if prompted. Keep the existing draft open. A blocked save permits attachment inspection only. A matching PDF alone does not confirm other fields were saved. Navigation supports recognized footer buttons and pauses for ambiguous controls or personal review. The network filter still restricts mutations and submission. Live completion remains unverified.


## Multi-page Workday forms (APP-030)

After upload, Agent looks for the active step and a unique Workday footer button. It can follow **Next**, **Continue** and **Save and Continue** on recognized pages. Each transition requires a fresh approval and identity check. The agent records an attempt before clicking and checks for a different rendered step. It never presses Enter, clicks a submit control or automatically retries a stalled transition.

The agent uses approved contact information on My Information and matching saved answers on supported fields. If a question is unfamiliar, use **Take control** and return with **Continue**. Complete personal disclosures yourself and move to the next step before returning. Review is the stopping point. A completed local check is not evidence that Workday saved a draft.

This feature does not enable arbitrary requests to employer servers. Unsupported upload and server-side draft operations, changed requisitions and unrecognized layouts can still interrupt the workflow.

## Remembering manual answers (MEM-021)

When Agent asks about a supported field, **Take control** lets you enter the answer in Workday. **Continue** checks the same visible field and saves your validated edit to the local answer bank. **Use once** advances without saving. A LinkedIn, GitHub or portfolio URL can be reused across applications. An annual USD salary applies only to that posting.

Only the active question is watched. Login details, unrelated fields and other steps are outside this feature. If a script supplies or changes the value, Agent can check the completed field without treating that value as your reusable answer. A missing or replaced field requires review.

## Alternating control in chat (APP-029)

When a supported form needs help, **Take control** brings the dedicated browser forward. Sign in, handle the challenge, or fill the requested field there. Select **Continue** or type **Done** in Agent. The agent checks the same step before doing anything else. It can ask again if the page still needs attention. Keep credentials and codes in the browser.

For Workday, an unrecognized screen before upload pauses the workflow on that tab. Navigate to **Autofill with Resume** and leave file selection to the agent. For supported manual answers, choose **Continue** to remember the answer within the stated scope or **Use once** to keep it out of memory. After upload, returning from a field prompt only rechecks the review step. An uncertain transfer still requires separate attachment review. Final submission stays manual.

## Direct Workday links (URL-004)

Paste the employer link in Agent. The posting panel requests a local live image while the dedicated browser checks the job. During sign-in and verification, use the private browser directly. If the page loads without a recognizable employer, the agent reports that separately from a navigation timeout.

The resolver compares visible employer text with the careers site name or structured hiring organization. The displayed job ID must match the URL. When multiple supported labels remain, **Check with AI** shares the candidate labels, title and up to 1,500 characters of public description with the connected model. The model may select an existing label or decline. It cannot supply a new URL, select a browser action or grant application permission. **Enter details** creates a manual posting eligible for tailoring only.

## Agent Browser (APP-028)

For a previous Workday transfer, choose **Open Agent Browser** in Agent chat. The right panel refreshes the verified tab locally. Select **Take control** to bring the native browser forward and pause the preview. Complete verification in that browser. Return to chat and type **Done** or choose **Continue**. The agent checks the job, approved résumé and tab again. Only recognized fields in an active application workflow support automatic continuation.

If the original browser is unavailable, recovery uses a separate persistent profile in private storage and opens the verified job URL. It never copies login credentials or takes a lock from another browser. Locate an existing draft in Candidate Home. If the draft is missing or ambiguous, choose **Empty or unsure**. Recovery can check for an attachment on a recognized form. It cannot verify file contents from an attachment indicator, restore unsaved edits, create a replacement application or retry an upload.

The preview uses local JPEG frames with input controls masked. Other visible page text may still be personal. Frames stay out of SQLite and model prompts. Handoff tokens and Playwright pages are process-local. A restart requires opening the browser again. Do not close the dashboard during a handoff.

## Chat handoffs (APP-027)

At a login or challenge, complete the browser step yourself and reply “Done” or “I’m signed in”. The workflow rechecks the job. A completion message grants no new approval.

After a supported Workday upload, the agent checks for uniquely labeled, editable annual USD salary, LinkedIn, GitHub and portfolio inputs. It can use approved answers or ask one question at a time. Choose **Fill once** to avoid saving, **Fill and remember** to save after readback, or **Skip for now** to leave it for manual review. Salary is posting-specific. Approved public links can be reused on matching applications. After a manual edit, “Done” has the same effect as **Continue**.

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

### Workday registration during Take control (APP-031)

Select Take control at the login prompt. Only the owner enters credentials, acknowledges notices and clicks Create Account. A trusted click with two visible password inputs opens an eight-second, single-use allowance for recognized registration paths under the verified Workday tenant and career site. Continue or closing the page revokes the allowance. After a document reload, use Continue to recheck and take control again. Chat polls a boolean blocked-request signal. A warning may concern an unrelated request. Check email or Sign In before repeating registration.

APP-031 supports the Workday candidate client’s form-encoded POST to the verified career site’s register path, including an empty locale. Only fetch and XMLHttpRequest qualify on this route. The filter checks the media type without reading form contents.

APP-031 recognizes the specific Workday account creation control with a visible password field. Generic controls still require two visible password fields. During takeover, Agent chat continues watching after unrelated blocks and reports a fixed diagnostic category only. Permission to send a request does not establish that Workday created an account. No passwords, request bodies or URLs are included in these diagnostics.

APP-031 reports separate request-origin, page-origin, frame, redirect and query failures. For recognized posting paths, chat offers a separate official posting link with query and fragment removed. The owner can register there, then sign in within the dedicated browser and select Continue. No browser session is copied.

## Workday chat and handoff

APP-032–034 support numbered question pages and exact-label native binary controls. Each group is bound to the current browser controls. A changed page requires rechecking. Only explicitly remembered preferences carry over. A verified empty error page can refresh once before transfer. Review stays with the owner.

APP-035 recognizes the Workday Candidate Profile prompt as a manual login step. The owner chooses whether to use a reusable profile or another sign-in method. Live profile authentication remains unverified.

APP-036 allows an owner-authorized recheck after Workday classification stops before transfer. Recheck identity, description, compensation, history and the approved version. Live post-login verification is pending.

APP-036 checks visible title, employer origin and role path on Workday. A location variant requires the same origin, site, role slug and requisition plus a verified backlink or the route recorded on the approved application transition. Conflicting links always stop the flow. The owner sees the failed check without session details.

## Agent Browser v15.3 (APP-037)

Workday preparation uses a dedicated browser profile. After sign-in, choose **Continue** in chat. The agent checks the job and application step again. When multiple tabs match, select the correct tab in chat or keep only that draft open and choose **Continue**. Tab numbers follow creation order. After upload starts the agent stays with the original draft. Only the owner submits. Live coverage varies by employer.

APP-036 and APP-037 use the Agent Browser URL directly. ROUTE_BOUND records a verified application transition and ROUTE_CONFIRMED indicates that the signed-in route matched it. Only a digest tied to the workflow and approved version is retained for this comparison. Query strings and fragments are excluded. Live upload validation remains pending.

### Workday draft interruptions (APP-038)

A successful scan and visible filename do not prove the draft saved the file. During field takeover, chat monitors blocked draft and attachment requests. Check Candidate Home in a separate tab for an existing draft before retrying. Do not start a duplicate. The activity log records fixed operation categories only. Unknown routes remain blocked.

### Guided Computer Use (APP-039)

Workday preparation saves a private Applications/company_requisition/version/title.pdf copy from the approved artifact. Rendered contact labels and optional consented visual mapping guide blank-field entry. The dedicated tab can send recognized same-site JSON draft operations for one draft identifier. Unrecognized writes still pause preparation. After a restart choose Check existing draft in chat. Locate the existing application in the same browser tab before continuing. Do not assume that a scan persisted an attachment. Submission remains manual.

On **Check existing draft**, QianLiMa verifies the posting before clicking Apply. A unique Continue Application can reopen the draft. New application choices, an uncertain attachment, sign-in or a challenge require owner help.

When an employer provides a recognized Candidate Home link, recovery checks a separate tab for the exact requisition and title. An inconclusive result never establishes that no draft exists.

**Upload approved PDF once** is a separate choice after a previous scan on the supported Huntington upload screen. Continue alone does not authorize a repeat. The agent verifies the approved version and single empty control again and records the attempt before sending the PDF. The employer may retain the earlier scan.

When the upload check fails, chat reports a fixed explanation without exposing filenames or field contents. Static upload instructions, empty alerts and clearly labeled application step trackers outside the upload area do not establish an active upload.

### Saved attachment recovery (APP-040)

APP-042–044 recheck the step and labeled slot on recovery, require matching PDF content before automatic advancement, and keep unfamiliar travel thresholds specific to this application. See [coverage and limits](job-application-workflow.md#coverage-and-limits).

After an interrupted Workday transfer, **Check saved attachment** opens the verified posting or rechecks the existing dedicated tab. Open the existing draft’s resume section. Only a recognized same-origin PDF link with an exact match to the latest approved artifact allows review to resume. Filename-only, unavailable, different and redirected documents do not authorize autofill or repeat upload. The agent never submits. Draft writes require recognized JSON operations. Fixed log codes distinguish scope, route, ID, format and body rejections.

On a verified Huntington My Experience page, **Check saved attachment** can offer **Upload approved PDF once** for a single empty Resume/CV section. The attempt is recorded before selection. An unreadable file or scan response alone cannot resume autofill.
