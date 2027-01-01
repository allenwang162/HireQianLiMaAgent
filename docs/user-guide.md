# HireQianLiMa user guide

## Workday manual control (APP-047)

Workday handles ordinary same-site draft requests in the dedicated tab during both manual and assisted editing. Keep that tab open. Wait for saves to finish before choosing **Continue** or **Check saved attachment**. Both return control to the agent for job and attachment verification. QianLiMa still blocks known submission routes. Only the owner may submit after review.


## Workday sign-in from chat (APP-046)

Choose **Sign in to Workday** to bring the dedicated window forward. If a dialog is open, select Sign In there. Enter credentials and verification codes only on the employer’s Workday page. For an existing draft, open it from Candidate Home. Return to chat and select **Continue**.


[Project overview](../README.md)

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

Open the [local dashboard](http://127.0.0.1:8000). Stop the local service with Ctrl+C. Use `python -m hireqianlima --port 8001` if the default port is in use. The equivalent backend command is `uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log`.

The default mode needs no model key, cloud account, Docker or external database. SQLite is the primary database for this single-owner application in development and desktop distribution. The private `career.sqlite3` file persists career data and chat; immutable resume files remain separate. No database installation or Docker is required. Leave `DATABASE_URL` unset or blank for normal SQLite use.

The dashboard lets you upload a PDF/DOCX, edit job preferences, extract candidate text lines from the active resume, review/approve or correct career facts and answer-bank drafts, and chat. After model selection (or Continue offline), import and confirm your resume contact details. The next launch opens Apply Workspace. Sidebar links open individual sections.

## Resolving a pasted job link

In **Agent**, paste a LinkedIn job view, a search link with a selected job, or a direct Workday posting. Install the dependencies in the development environment and use Edge or Playwright Chromium. For other unrecognized links, choose **Inspect in browser**. Sign in or complete verification yourself in the dedicated window and reply **Done** or choose **Continue** in chat. Expand **Resolution trace** for redacted diagnostics. Keep the window open during review.

Choose **Tailor resume** or **Use original**, check accuracy and save. Preparing a supported form requires separate authorization. File selection can share data before submission. The v13 Peraton iCIMS pilot uses **Autofill application** after PDF approval. With confirmation, a supported model can help match a blank contact-field diagram. An unreachable employer hostname requires a fresh check before any transfer. See [hybrid preparation limitations](application-preparation.md). Workday support is experimental and limited to recognized pages and upload endpoints. For supported Workday questions, reply in chat and choose **Fill and remember**, **Fill once**, or **Skip for now**. Salary stays specific to the posting. Review all other questions in the browser. The agent never submits. See [application preparation](application-preparation.md).

## Resume suggestions

After connecting a model choose **Import and suggest roles**. This sends selected resume text to that provider and may use credits. Contact filtering is best effort. **Import locally only** avoids the model request. For a previously imported document choose **Suggest five roles** in Resume import.

Review five draft titles, expand each for supporting evidence, and edit suggested industries and seniority before confirming. The benchmark is [O*NET U.S. Bright Outlook](https://www.onetonline.org/find/bright?b=0), 2025–2035 projections. [Data attribution and limitations](resume-workflow.md). Job discovery uses a configurable 100-point rubric after eligibility checks. Unreviewed résumé mentions are labeled separately.

Use **Replace resume** in Resume import to refresh contact and evidence drafts. Choose **Replace and suggest roles** with a connected model to refresh career preferences too. Saved preferences remain unchanged until confirmation.

## Agent workspace

Start in **Agent**. The sidebar follows your current step from **Get started** through **Tailor resume**, **Autofill application** and **Review & submit**. These are progress labels. Use the actions in chat to continue. Only you can submit on the employer’s site.

Expand **Settings** for model setup, resume import, preferences, career memory and the activity log. For older workflows, append `#applications`, `#apply`, `#discovery`, `#evidence` or `#answers` to the dashboard URL and load it in a new tab.

For supported written questions choose **Draft from facts** or **Include reviewed PDF**. These actions send the question, role title and selected evidence to the connected model. Charges may apply. Read the supporting passages, edit the answer or choose **Skip for now**. **Approve and fill** writes the answer to the employer form and saves it for this posting.

After preparation, click **Take control** on the application preview in chat and confirm. The same employer tab comes forward with its current entries. Check all answers, complete any verification yourself and click Submit only when ready. Keep the dashboard running until you finish. The agent stops monitoring the form and cannot confirm whether you submitted. **Edit in browser** keeps the managed restrictions in place.

Supported Ashby forms can save draft fields as you fill them. Preparing a form may transmit personal data before submission. The agent checks the attachment after upload and uses exact posting-specific approved answers for supported US city and eligibility choices. Review remaining fields in the managed browser.

Send **Tailor my resume and auto apply it for me** with one direct job URL in the same message. This shares the posting, resume body and relevant evidence with the connected model and may incur charges. Review or edit the PDF. For supported Ashby and Greenhouse jobs, **Confirm accuracy and prepare** saves the PDF and asks before transferring it and your application data. You can also save only. The agent reuses approved answers and pauses for missing information. Submission stays manual.

When a passage is too similar to the original, the summary misses the top requirement, a requirement has no supporting passage, or Astra returns an unreadable draft, **Repair draft** requests one targeted correction from the connected model. Charges may apply. Only the latest failed draft is eligible for 15 minutes in the running server. You can also start over or use your original.

Agent shows the posting on the right. **Open in browser** opens the original link when needed. Click the resume card in chat to return to the PDF or download the file. For a sign-in-only listing, follow Apply and paste the employer’s public link back into Agent.

After model selection or offline setup, **Agent** opens a conversation beside the preview. Upload a base resume once, check the proposed details and paste a direct job link. Review the posting, then choose **Tailor resume** or **Use original**. Type edits alongside the tailored PDF. **Confirm accuracy and save** saves a version for that job. Preparing a supported application requires a separate confirmation. Submission stays blocked while the agent controls the form.

If asked about an annual USD base range, **Yes** remembers it in Preferences. Type `salary 100k to 125k` or edit **Preferences → Compensation preference** to change it. The managed application browser also recognizes manual edits to clearly labeled annual USD base range fields. Other compensation questions and commitments require review. Job discovery retains its separate ranking settings.

## Apply Workspace

Update the virtual environment with `python -m pip install -e '.[test]'` and restart. The separate Apply Workspace accepts a public HTTPS posting URL. Paste a supported HTTPS link or type it and press Enter to authorize one automatic tailoring run with the connected model. Select **Use my own resume** before pasting to skip AI for that job. One v10.12 model call receives the posting, résumé body and approved career facts to rebuild the summary, labeled expertise and experience bullets. Approve or correct additional facts in Career evidence before tailoring. Drafts never update approved evidence automatically. Local checks run before preview. Optional **AI Review** shares the current edits and evidence for feedback, with one retry on malformed output. Model calls may incur costs. The running horse indicates work in progress. Long labeled expertise lists prioritize documented technologies named by the job. Expand Review job matches to inspect partial and missing evidence. Review selected skills, matched requirements, changes, optional editorial suggestions and gaps before saving. If the posting cannot be verified, enter the job details when prompted. No search key is required. Use public links without private tokens.

The agent handles layout, highlights and emphasis. Check **Use my own resume** to use the original or upload a separate PDF or DOCX for the selected job. **Save resume** marks the job **Ready to apply** without submitting anything. Open **Application history** to retrieve the original posting and saved files. Tracked applications leave the active workspace.

Focused drafts use embedded Carlito. Other layouts use Noto Sans. Tailored PDFs are limited to two pages. Word pagination can vary. See [resume workflow](resume-workflow.md).

### Rewrite a draft

Select **Rewrite** under the tailored PDF and describe a change, such as “Shorten the summary and keep the Python experience.” Opening the chat stays local. “Remove the job reference from the title” works locally for recognized trailing IDs. For other edits, **Send** shares the request, recent rewrite context, editable paragraphs and job context with the connected model. The model can ask a question or propose changes. Compare the text, review the updated PDF, continue the conversation or undo an edit. Confirm factual accuracy before saving. Only saved versions mark the job ready. Chat messages stay in this review session locally and are not added to general Agent Chat. Draft revisions are stored privately.

### Prepare an application

After saving in Agent, type “go ahead, apply” or choose **Autofill application**, then confirm the transfer. Watch the **Application** tab during preparation. After filling, edit outlined text fields directly. Leaving a field sends the edit to the managed form. Use **Edit in browser** for other controls, then **Refresh** to see changes. Use the **Resume** and **Posting** tabs without repeating the upload. Check fields marked for review.

Install the project dependencies above. Use Microsoft Edge or run `python -m playwright install chromium` for a local Chromium browser. With a reviewed contact record and a saved PDF on a verified Ashby or Greenhouse job, choose **Apply** and confirm that specific preparation. This is a live upload. The employer’s platform may retain the file even if you close the window.

Review the isolated browser window. The agent fills supported contact fields and attaches the latest approved PDF. Check all fields, including phone and country. Unrecognized fields, eligibility, consent and demographic questions require your review. Submission is blocked. Closing the window discards local browser state. Avoid repeating an uncertain upload. See [browser preparation](application-preparation.md).

## Job discovery

Run `python -m pip install -e '.[test]'` in the virtual environment after updating to install the SQLite checkpointer. Back up the private directory before upgrading. Approve relevant facts under **Career evidence**. In **Job discovery**, review **Sources & history** and **Qualification & scoring**, then scan to save. The initial window is seven days. Up to 20 qualified jobs appear, new first and reverified carryovers second. Previous results are historical. Review rows explain missing evidence. Link clicks never record an application.

The daily timer uses the computer’s local hour while the app is running. Scheduled scans do not use paid search or model calls. Optional manual Brave search requires `BRAVE_SEARCH_API_KEY` in your private environment and explicit terms or consent to send generated suggestions. Optional AI qualification is per manual scan with the connected provider. Check the disclosure and potential charges before enabling it. LinkedIn history and Gmail receipts require manual records. See [Phase 2 coverage](phase2-discovery.md).

## Storage and compatibility

Core schema v2 adds workspace and posting tables automatically on startup. Discovery schema v1 adds separate job, assessment, history and run tables. Interrupted graphs use a separate private discovery-checkpoints.sqlite3 file. Back up the private directory with the app stopped before upgrading. Older v1 code cannot open a v2 database.

By default, the database resides at `.private/career.sqlite3` (or `PRIVATE_DATA_DIR/career.sqlite3` when configured). Back up the private data directory with the application stopped, protect the backup and keep it outside Git. A new Mac will need a separately authorized transfer of this directory to carry over local state; Git does not transfer it.

The former PostgreSQL backend is retained only for existing configured environments, not recommended for new installs. To continue using it, install `pip install -e '.[postgres,test]'` and retain the existing private `DATABASE_URL`. The optional Compose file remains for legacy developer use. Do not unset a working PostgreSQL URL unless you intentionally want a separate SQLite database; no automatic migration or deletion occurs. Standard desktop packaging excludes this extra.

## Model setup

Open **Model setup** on the dashboard. Select ChatGPT and use **Continue with ChatGPT** for an eligible account or enter an OpenAI API key. Claude uses an Anthropic API key. Key checks require model-list access. Choose a model and click **Use this model**. Listing does not guarantee inference permissions or available quota. Plan limits or API charges apply.

Dashboard chat sends only the new chat message and system instructions. Resume suggestions have separate consent. On Mac, leave **Remember this connection in macOS Keychain** checked when selecting the model for automatic restoration. Uncheck for a session-only connection. **Forget connection and go offline** removes the local Keychain entry and cancels queued analysis. Environment settings apply at startup when there is no remembered connection. One ChatGPT registration (host, issued client and subject IDs) is retained privately for repeat sign-in. Manage provider grants separately in ChatGPT. Use the module launcher with access logging disabled so callback URLs stay out of logs.

### Connection recovery

For an older unfinished import, choose **Connect and analyze** during model selection to authorize analysis without reuploading. **Connect without analysis** leaves that file local. Future queued requests resume on the same provider and model after successful reconnection. Use **Cancel pending analysis** before it starts to withdraw the request. If an earlier attempt may have consumed credits, review the message before retrying.

If restore fails, unlock your login keychain or check the network and select **Retry connection**. For revoked access, reconnect in Model setup. No automatic credential file fallback is used. The [keyring macOS security notes](https://keyring.readthedocs.io/en/latest/#security-considerations) explain that other scripts running through the same Python executable may have access. Use a trusted development environment.

## Optional AI chat and LangSmith

Offline mode is deterministic and reads the saved local profile; it is not a general LLM. For persistent Claude settings use `AI_PROVIDER=anthropic`, `ANTHROPIC_MODEL` and `ANTHROPIC_API_KEY`. For OpenAI chat explicitly configure `AI_PROVIDER=openai`, a supported `OPENAI_MODEL`, and your own `OPENAI_API_KEY` in .env. Model calls may incur fees; one bounded request per chat turn is attempted, without automatic retries or switching providers. The current message is sent to OpenAI when this mode is enabled. Only if you separately enable `AI_SHARE_PROFILE=true` does it send approved career context, and only `AI_SHARE_CHAT_HISTORY=true` sends recent conversation turns. Never enter secrets in chat.

LangSmith is off by default. To opt in, configure `LANGSMITH_API_KEY` and `LANGSMITH_TRACING=true`. Phase 1 sends only the generated run identifier, mode, outcome and duration, with automatic graph/prompt tracing disabled; it never intentionally sends chat messages, resume text or career data in telemetry. The integration is mock-tested, not live-account verified.

## Desktop installation (planned)

A downloadable macOS installer comes first, followed by Windows PC. The future package supplies the local runtime and required application/service dependencies instead of requiring developer tools. Guided first-run setup will handle optional online credentials. No installer has been published or clean-Mac verified. The Python module launcher is smoke-tested on Linux and macOS arm64.

## Privacy

The repository is public by design. Real secrets stay in the ignored .env or secure local storage. Resume versions, SQLite records and other sensitive data default to .private/; optionally set PRIVATE_DATA_DIR to a protected external path. PostgreSQL records also contain private data; secure the database and backups. Never commit real data, database dumps, screenshots or raw traces. Local disk permissions are not encryption.

Single-user development is loopback-only; do not expose the API to a LAN or internet. Broader exposure requires authentication, HTTPS, request limits, malware scanning and other hardening. Basic file validation and text extraction are not malware scanning. Review staged changes before committing and rotate exposed secrets.

## Tests

```bash
pip install -e '.[test]'
python -m unittest discover -s tests -v
```

The optional legacy PostgreSQL round-trip test is skipped by default. To run it, install `pip install -e '.[postgres,test]'` and set `HQM_TEST_DATABASE_URL` to a disposable, synthetic-only PostgreSQL database named exactly `hqm_phase1_test`. All other tests require no external services or real credentials.

For an optional isolated onboarding test, install Playwright for Node and use a compatible Chromium browser. From the initialized project environment run `PYTHONPATH=. python tests/onboarding_browser.py`. Set `BROWSER_PATH` to a Chromium executable if needed. The test starts temporary loopback dashboards with synthetic data and simulated model and credential services.

Open **Settings → Career memory** to compare proposed facts with their sources. Use **Add a fact** for local intake. Edit and confirm only accurate statements. **Master career profile** separates the original résumé from approved facts. The regular model conversation cannot approve changes.

### First-run career questions

Import a readable PDF or DOCX. QianLiMa builds a local career profile and may offer up to three questions about specific passages. Choose **Confirm and review in Career memory** or open the workspace and return to Career memory later. Use **Review answer** to check a draft and **Confirm and remember** to approve it. Skipping a question closes it for that upload. No extra model call is needed.

In **Settings → Career memory → Master career profile**, expand a confirmed fact to link it to a specific employer and role. Choose **General evidence only** to remove the link. New previews can cite linked projects in that role’s experience bullets.

After you authorize preparation, Agent uses your reviewed name, matching public profile links and approved project evidence. Answer missing recognized text questions in chat or choose **Leave blank and remember**. Personal preferences carry forward. Written responses stay with that posting. Check the answer bank to review saved replies.

## Activity log

Open **Settings → Activity log** and choose **Refresh** after reproducing an issue. Select **browser** and search for **registration** to check why a request was blocked. Copy its run ID into search and clear the source filter to see related workflow steps. The same ID follows a workflow across handoffs and restarts. An allowed request only means the filter let it through. Check the employer response for the outcome.

**Export JSON** downloads all matching events, including rows beyond the first page. The dashboard uses local time and the export uses UTC. Keep exported files private because timestamps and activity patterns can be sensitive. The export is outside managed private storage.

The local SQLite workspace retains the newest 10,000 events in hqm_activity. System events include server startup and orderly shutdown, HTTP errors and state-changing requests except high-frequency viewer and login polling. HTTP success means a handler responded. Check agent and browser events for the business outcome. This history starts after the updated dashboard launches. It does not reconstruct earlier failures, collect OS logs, capture raw exceptions or provide tamper-proof audit evidence. Failed diagnostic writes are counted for this session. Crashes can leave gaps. The optional legacy PostgreSQL configuration does not enable this log.

## Workday chat and handoff

See [Using Agent chat](job-application-workflow.md#using-agent-chat-today) for the full sequence. After an interrupted upload, return to **My Experience** in the same draft and select **Check saved attachment** in chat. Leave an existing file in place. If the field is confirmed empty, choose **Upload approved PDF once**. If the result is uncertain, inspect the attachment manually before proceeding.

When the agent lists questions, reply in order with “yes, no” or “yes to all”. Check the summary and choose **Fill once** or **Fill and remember preferences**. Only marked preferences carry over. Use **Take control** for other fields, then **Continue** in chat. At Review, only you can submit.

## Agent Browser v15.3 (APP-037)

Workday preparation uses a dedicated browser profile. After sign-in, choose **Continue** in chat. The agent checks the job and application step again. When multiple tabs match, select the correct tab in chat or keep only that draft open and choose **Continue**. Tab numbers follow creation order. After upload starts the agent stays with the original draft. Only the owner submits. Live coverage varies by employer.
