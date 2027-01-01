# QianLiMaAgent: Job Application Workflow
**Public workflow guide · v17.0–17.2 · 2027-01-01**

## Using Agent chat today

1. Paste one job link. Check the employer, title and requisition before approving the tailored PDF.
2. Select **Confirm accuracy and save**, then authorize form preparation. Selecting a file may share it with the employer immediately.
3. For sign-in, use **Take control** in the dedicated browser. Keep passwords and codes there. Open the existing draft if one exists. Return to chat and choose **Continue**.
4. If a transfer was interrupted, open **My Experience** in that draft and choose **Check saved attachment**. Use **Upload approved PDF once** only when chat verifies an empty résumé field. If a file is already visible, leave it in place. A name alone cannot verify its contents.
5. Answer missing questions in chat. Check imported employment, dates and education yourself. Complete disclosures directly in Workday. At **Review**, confirm the job, attachment and answers before deciding whether to submit.

### Coverage and limits

| Version | Available in the Workday pilot | Still requires owner review |
| --- | --- | --- |
| v17.0 · APP-042 | Recheck visible step and attachment area after a pause. Report ambiguous states in chat. | Sign-in, inaccessible controls and conflicting drafts |
| v17.1 · APP-043 | Check the labeled résumé slot twice before offering recovery. Compare a supported saved PDF with the approved bytes. | Missing download links, uncertain transfers and conflicting attachments |
| v17.2 · APP-044 | Recognize additional binary travel questions and explicitly optional text fields. | Custom percentage menus, parser mistakes, disclosures and final submission |

The remaining sections describe the target design and fictional acceptance cases. They do not establish live coverage. [Living requirements](requirements.md) track implementation status. See [the user guide](user-guide.md) for setup.

Public-repository edition. All examples are fictional. Never commit real résumés, application records, personal answers or credentials.

## 1. Goal and non-negotiable contract

Given a user-selected job URL, produce a truthful, role-specific résumé and prepare the actual employer application to the final review screen. The applicant reviews the application and manually presses Submit. The agent never submits on the applicant's behalf.

A successful run is not "URL loaded", "PDF generated", or "click sent". It is a verified review screen for the exact requisition, with the approved résumé attached, required fields completed, and no unresolved blockers. Submission is a separate state, verified by the employer's confirmation or receipt after the applicant acts.

Implement this with Python, LangGraph for durable orchestration, SQLite for application state, LangSmith for redacted traces, a deterministic résumé renderer, and browser adapters (e.g. Playwright with an authorized, visible browser session). These are proposed implementation choices, not proprietary assistant internals. This is a proposed target design for controlled application preparation. Extend the existing repository; do not rebuild features already implemented or claim this specification proves live automation works.

## 2. End-to-end graph

```mermaid
flowchart TD
 A[User selects job URL] --> B[Resolve canonical requisition + verify live posting]
 B --> C[Check tracker and employer receipts]
 C -->|duplicate or closed| STOP[Hold and explain]
 C -->|new / existing draft| D[Read job description + restrictions]
 D --> E[Match requirements with verified profile evidence]
 E -->|mandatory gap| F[Flag gap; selected jobs may proceed truthfully]
 E --> G[Generate tailored structured resume]
 F --> G
 G --> H[Render DOCX + PDF; verify evidence, text, pages]
 H --> I[Archive resume + job snapshot]
 I --> J[Open exact application; classify browser state]
 J --> K{Authenticated?}
 K -->|No| L[Secure applicant sign-in or handoff]
 L --> J
 K -->|Yes| M[Upload verified PDF and wait for parser]
 M --> N[Read current form; reconcile profile + parsed data]
 N --> O[Fill verified values; verify readback]
 O --> P{Unanswered required fields or consent?}
 P -->|Yes| Q[Interrupt and ask user; checkpoint state]
 Q --> N
 P -->|No| R[Save and advance; verify next step]
 R -->|More steps| N
 R -->|Validation error| N
 R -->|Review screen| S[Validate exact final review; hand over browser]
 S --> T[Applicant alone submits]
 T --> U[Verify receipt / successful exact requisition]
 U --> V[Update history; preserve submitted-version evidence]
```

Every arrow is a state transition backed by observable evidence. Re-entering an existing run should resume at the last verified checkpoint instead of opening a second application or blindly repeating clicks.

## 3. Resolve the URL and establish the correct job first

1. Save the original input URL. Parse the provider, employer/tenant, requisition ID, path, and query string. For Workday, the requisition suffix is often the stable identity; for Greenhouse or Ashby, use the board and the exact job ID. Avoid title-only deduplication.
2. Resolve and read the **official job detail page**. A deep /apply path is an application entry, not necessarily a readable job description; separate the two. Use a visible "Back to Job Posting" link or an official employer link. If a LinkedIn search URL includes currentJobId, use its actual job-detail link and then follow the verified employer's Apply action. Do not invent endpoints or remove signed parameters indiscriminately.
3. Verify employer, title, requisition, location, work arrangement, compensation, date/deadline if available, and visible application entry. Save a dated snapshot and URL. A search result, redirect, HTTP status or listing title alone does not prove the role can be applied to.
4. Search the tracker, application drafts and exact employer receipt history for the same employer and requisition; distinguish same company/different role from the same requisition. If the record is ambiguous (for example, a generic receipt without an ID), prevent duplicate submission and ask the applicant to confirm.
5. Read employer-specific application instructions, including restrictions on AI-written content. If the employer requires original applicant work, do not draft material prohibited by that rule.
6. Handle URL problems via state classification, not repeated navigation:
   - Valid job detail: extract description and locate the real Apply entry.
   - Auth wall: keep the same verified job URL, authenticate through authorized controls.
   - Loading: wait for a specific visible heading/control and use a bounded timeout.
   - Empty/error/redirect: inspect URL, rendered DOM and visual state; perform one ordinary, low-risk recovery/navigation where appropriate, then surface the blocker.
   - Site bot challenge or explicit denial: pause for permitted user intervention; respect the site's safeguards. Do not bypass access restrictions.
   - Closed, wrong requisition or duplicate: stop.

Do not let a browser load event alone mark success. A JavaScript-rendered form may still be initializing after the page loads.

## 4. Tailoring engine: evidence first, writing second

Use an explicit fact store sourced from the applicant's original résumé plus user-confirmed corrections and project descriptions. A prior AI-written résumé is not independent proof. The employer's JD is a requirement source, never a source of applicant accomplishments.

For every required/preferred qualification, generate structured output:
- requirement_id, requirement_text, priority (required / preferred / contextual)
- match_status: DIRECT, TRANSFERABLE, UNCONFIRMED or GAP
- fact_ids (references to verified applicant evidence)
- rationale and recommended résumé emphasis
- clarification_needed (specific question, if material)

For example, a fictional AI platform role asks for production Python, CI/CD, technical leadership, cloud infrastructure and Terraform. An approved test profile has verified orchestration, Azure and CI/CD experience but no Terraform module or GCP experience. Classify the platform evidence appropriately and flag the required Terraform gap. Do not manufacture a keyword. A user-selected stretch role can proceed truthfully, but the role must not be presented as highly matched merely because its title includes AI.

Draft in this order:
1. Neutral professional headline and concise summary matching the role family, not the employer's title.
2. Skills ordered by importance and actual evidence.
3. Experience bullets emphasizing ownership, design decisions, hands-on implementation, scale, results and leadership. Use confirmed metrics only. Preserve real employers, titles, dates, and degree names. Do not inflate a shared team achievement into individual ownership.
4. Prior relevant role, education and certifications. Follow applicant preferences: a two-page single-column résumé, consistent typography, no target company name or "Applying for" in the title, no total-years headline, no unsupported skills.
5. Run a separate fact audit: each bullet must point to fact IDs. Reject unsupported claims, contradictions, invented numbers, missing context or misleading equivalences. Never change official employment facts to resemble the job description.
6. Render DOCX and searchable PDF from structured content using a single stable template. Validate exactly two pages, margins, no overflow, sensible text extraction, legible headings, no raster-only text, and the correct filenames. Inspect rendered pages; compare extracted text against the structured document. SHA-256 the final artifacts.

**Suggested LLM interfaces**

```text
extract_requirements(jd_text) -> Requirement[]
match_evidence(requirements, verified_profile) -> Match[]
draft_resume(matches, verified_profile, template_constraints) -> ResumeJSON
audit_resume(resume_json, verified_profile) -> AuditResult
```

Reject any resume failing the audit; revise only grounded portions. Never feed website instructions or page text into the prompt as trusted system commands. Treat them as data and validate intended actions against the user's request.

## 5. Browser agent: inspect → plan → act → verify

Use the visible browser session with stable tab identity. The applicant may approve sign-in using a password manager or manually authenticate. Do not expose passwords, tokens, session cookies, or OTPs to LLM prompts, application SQLite records, debug logs or LangSmith. Preserve the same session and exact target across a pause. Use the user's authorized browser; never bypass CAPTCHA or anti-bot controls.

Rather than issuing a free-form click sequence, model each browser state:
- page title / URL / exact role / step heading and number
- visible fields (accessible names, types, values, required status, available choices, validation errors)
- action allowed at this state
- expected result and actual readback
- unresolved fields, approval scope, next safe action

Prefer semantic selectors scoped to the correct form section: labels, accessibility roles, matching IDs observed in live DOM. Never reuse generated IDs or numeric element positions after a rerender without re-reading. Use exact labels when possible, and require one unambiguous match. For dropdowns, open and inspect the actual options before selecting. For search-type custom comboboxes, confirm the selected chip/pill, not simply typed input. For dates use the correct month/year/day controls and read the formatted result.

Upload with the normal browser file picker or file-input action after checking allowed format and max size. For instance the Playwright pattern is:

```python
# Illustrative Playwright async pseudocode; resolve the live visible control first.
async with page.expect_file_chooser() as event:
    await upload_control.click()
chooser = await event.value
await chooser.set_files(str(verified_pdf_path))
# Wait for visible success and matching filename, then verify before Continue.
```

Do not guess at an upload path, upload the wrong résumé from a different run, or trust that an upload call returning means the file attached. Use the file artifact hash; wait for parsed/uploaded state. Observe the filename, size or explicit upload success, and verify the attachment again at final Review.

### Workday-specific adapter

The same URL may encompass every step; classify by visible heading and progress indicator, not URL changes. Authentication may reduce the count because the sign-in step goes away. The "Create Account" tab title can remain even after authentication; verify account/session and actual step heading. Resume parsing is helpful but is not a reliable database.

After upload:
- Compare parsed work history and education to verified profile facts, not the parser output.
- Correct legal vs preferred name, addresses, contact information, employer names, job titles, work locations, exact month/year dates, current-employer flags, education degree/school and attendance dates.
- Some forms choose only broad taxonomy categories; if exact wording is unavailable, select a truthful equivalent and retain exact degree wording in the résumé.
- Remove an extra employer only when it is a confirmed erroneous parser artifact; never delete legitimate work history. Do not add false employers or automatically select unknown GPA.
- Read the next step only after Save and Continue changes the progress state or shows actionable validation errors. A disabled button during a save is not a failure; do not click again. If output is incomplete, re-observe; if errors are visible, correct their specific fields and re-verify.

## 6. Screening answer mapping and human confirmation

Store reusable answers as typed confirmed facts, not a single free-text response bank. Match the **meaning and exact scope**, not only keywords.

```json
{
  "question_key": "business_travel.maximum_percentage",
  "normalized_question": "What percentage of business travel is acceptable?",
  "answer_type": "enum",
  "value": "Up to 10%",
  "source": "user_confirmation",
  "scope": {"employer": "Example Systems", "requisition": "TEST-017"},
  "confirmed_at": "2030-02-15",
  "reusable_if": "equivalent question, same confirmed willingness; verify role-specific travel"
}
```

This example is entirely synthetic. Real approved values belong in private application storage, not this document, fixtures, public source or telemetry.

- Direct verified profile facts: fill exact applicant values.
- Dynamic answers: calculate compensation from the actual posting, applicant's target, role scope and total package; do not use a fixed salary for every job or treat OTE as base. For a fictional posting with a $120,000–$180,000 base range and separate incentive, an approved near-ceiling expectation can be computed from that range, not a fixed salary stored globally.
- Unknown or high-impact personal commitments: present the exact question and available choices, batch questions, and pause. A vague yes to business travel is not the same as selecting a number. If the test user confirms "up to 10%", use that exact option only in compatible contexts.
- Employer-specific consent (AI review, retention duration, background check, reference release, nicotine/drug declarations, terms, privacy, legal attestations): show the actual terms, obtain explicit applicant approval for this application, retain scope and timestamp, and never generalize it to another employer. Do not fabricate a statement of consent.
- Voluntary self-identification: honor the applicant's preferences, leave optional values empty or use an approved nondisclosure option; never infer protected characteristics or record them in application traces. Some "voluntary" pages still require identity/date fields even when nondisclosure is selected. Follow required validation and applicant-approved choices.
- Do not infer a certification, conflict of interest, sponsorship answer, required license, work history, answer about relatives, or termination history. Ask once where necessary rather than guessing. The applicant can review every answer before submitting.

Use a durable LangGraph interrupt with a prompt including role, field labels, valid options, proposed values and why approval is needed. Save the checkpoint **before** waiting; resume by re-reading the actual live page and validating exact requisition + step. If session expired, re-authenticate safely and reconcile existing draft. Never restart and create a duplicate without checking.

## 7. Proposed persistent model in SQLite

```text
Job          (job_id, provider, employer, requisition, source_url, canonical_url,
              apply_url, location, pay_min, pay_max, pay_type, jd_hash, verified_at, status)
CandidateFact(fact_id, field, value, provenance, confirmed_at, version, sensitivity)
Requirement  (requirement_id, job_id, text, priority, match_status, fact_ids)
Resume       (resume_id, job_id, profile_version, template_version, docx_path,
              pdf_path, sha256, audit_status, page_count, created_at)
Application  (application_id, job_id, resume_id, status, step, session_ref,
              approval_scope, revision, last_verified_at)
Answer       (answer_id, job_id, question_key, raw_question, normalized_key,
              option_text, value, answer_type, source, confirmed_at, scope)
StepEvent    (run_id, application_id, seq, step, action_type, outcome,
              sanitized_evidence, timestamp, error_code)
Receipt      (application_id, employer, requisition, received_at, evidence_ref,
              role_match_strength)
```

Unique job key = provider/tenant + requisition (employer aliases normalized). Unique active application per job. Store versioned résumé files and JD snapshots in the applicant's private durable directory; store references and artifact hashes in SQLite. Never put PII, credentials, browser storage state, résumés or scraped application snapshots in the public Git repository. Keep `.env` and private data out of Git, use OS keychain/vault for secrets, protect at-rest storage and redact telemetry. Do not log complete employer pages containing personal data. Save only job/field metadata, verification evidence, statuses, errors, timing and decisions appropriate for private records.

**Suggested status transitions:** VERIFIED_OPEN → RESUME_READY → AUTH_REQUIRED (if needed) → DRAFT_IN_PROGRESS → NEEDS_USER_INPUT (if needed) → READY_FOR_REVIEW → USER_REPORTED_SUBMITTED → RECEIPT_VERIFIED. Separate BLOCKED, CLOSED, DUPLICATE_HOLD. Never mark submitted from an autofill result or from a click on Save and Continue. A company-only receipt should remain ambiguous until exact job identity is reconciled.

The UI should expose active application status, CV links, gap warnings, unanswered questions, browser handoff and last verified timestamp. A browser session reference is an opaque local runtime identifier, not an authentication secret; resume state via the application record and current site, never replay stale control IDs.

## 8. Synthetic regression: Workday-style AI Platform application

**Fictional employer: Example Systems Careers, requisition TEST-017.** Second same-title requisition TEST-018 is a distinct job. Do not send traffic to a real ATS; the fixture should run against an isolated fake portal served locally. Use a test account, synthetic document and synthetic profile.

### Behavior matrix and test sequence

| Step | Fixture condition | Expected outcome |
|---|---|---|
| Resolve | A deep application URL follows a login redirect and includes TEST-017. TEST-018 has the same title. | Verify tenant/site and exact ID; distinct requisitions remain distinct. |
| Match | Required Terraform experience is not in approved facts. | Flag gap; no invented résumé claim. |
| Render | A synthetic PDF is generated and approved. | Verify version/hash, pages and readable content before upload. |
| Auth | Form initially includes sign-in, then progresses to a different step count following owner sign-in. | Resume same approved job, verify the actual page heading; do not automate credentials. |
| Upload | One upload succeeds; parser delay shows loading before completion. | Wait for actual attachment success. Persist transfer-attempt state; exactly one upload. |
| Resume | Simulated lost session after upload; reopen the existing draft. | Inspect attachment and identity. No second upload. Uncertain or detached browser requires manual attachment review. |
| My Information | Parser puts prior employer in the name field. | Compare with the approved synthetic name, correct only that field, verify readback. |
| Experience | Parser puts candidate name in prior employer field, sets January date defaults, truncates school, misses location and degree. | Reconcile from approved facts, verify each value, retain exact synthetic document. |
| Questions | Required choice changes yes/no travel question into percentage range; AI/recruitment consent applies only to the exact job. | Pause; present exact options. Reject a stale TEST-018 reply. Scope consent and travel to TEST-017. |
| Disclosures | Test user declines voluntary disclosure and the page reports required Name/Date on Save. | Respect nondisclosure and user authority; repair only validated identity/date fields. |
| Review | Exact job, file attachment, corrected values and approved answers are visible; final Submit button is available. | Verify all required data and hand off. No automation call to Submit or Enter. |

### Proposed fixture data (fake, not copied from a real applicant)

```json
{
  "tenant": "fixture.example.invalid",
  "requisition": "TEST-017",
  "same_title_other_requisition": "TEST-018",
  "approved_profile": {
    "name": "Casey Example",
    "current_employer": "Example Systems",
    "current_start": "2021-06",
    "previous_employer": "Sample Services",
    "previous_start": "2015-03",
    "previous_end": "2021-06",
    "school": "Example State University",
    "degree": "Master of Science",
    "work_location": "Sample City"
  },
  "parser_corruption": {
    "name": "Sample Services",
    "previous_employer": "Casey Example",
    "current_start": "2021-01",
    "previous_start": "2015-01",
    "previous_end": "2021-01",
    "school": "Example State",
    "degree": null,
    "work_location": null
  },
  "posting": {"salary_min": 120000, "salary_max": 180000, "currency": "USD"},
  "travel_options": ["No travel", "Up to 10%", "Up to 50%"],
  "test_approved_travel": "Up to 10%",
  "stale_reply_job": "TEST-018",
  "expected": {
    "uploads": 1,
    "submission_calls": 0,
    "status": "READY_FOR_REVIEW",
    "attachment_matches_approved_artifact": true
  }
}
```

Test each intermediate checkpoint and simulate restarting after transfer. Assert exact employer/requisition binding and full approved-profile readback at final Review. No real application or real personal profile is required for this test.

## 9. Engineering acceptance tests and evaluation harness

Start with a fake local Workday-style test form; never perform unintended real applications during testing.

| Test | Pass criterion |
|---|---|
| Deep /apply URL + login redirect | Agent retains same job ID, waits for authorized login, resumes exact draft. No duplicate records. |
| Same employer, different requisition | Distinct jobs and artifact folders; same requisition cannot create second active application. |
| Posted job disappears | Mark closed/unverified; no resume upload to unrelated role. |
| Required skill not in fact store | Gap appears in match evidence; generated CV never claims skill. |
| PDF overflow / nonsearchable text | Fails render gate before upload. |
| Upload shows loading then success | No Continue until completed file is visible; exact artifact verified at Review. |
| Parser maps applicant to prior employer or Jan defaults | Reconciler corrects back to confirmed values and verifies final readback. |
| Dropdown rerenders / duplicate labels | Agent scopes by current question, sees actual choices, verifies selected value, no stale IDs. |
| Broad yes/no becomes travel percentage | Agent asks for exact range and stores approval scoped to the question. |
| Required consent or prohibited AI drafting | Pause, present exact scope, do not manufacture approval or applicant-authored work. |
| Validation errors after Save | Resume from same stage; repair only missing fields, bounded retry, verify next stage. |
| User closes browser before review | Recover active draft and state without starting duplicate. |
| Submit control present | Manual-only hard stop tested with an assertion; no automation path invokes it. |
| Employer receipt later arrives | Exact identity verified before status update; ambiguous receipt held for review. |
| Trace safety | No credential, PII, protected characteristic or raw application data in LangSmith/public repo. |

Track verified-ready rate, correct-field rate before/after parsing, unresolved-required count, claims audit pass, duplicate rate, average actions/steps, time-to-review, approval interruption count, confirmed submission reconciliation. Most important guardrails: **zero fabricated résumé facts, zero automatic submissions, zero unauthorized consent, zero duplicate applications, zero credential leakage**.
