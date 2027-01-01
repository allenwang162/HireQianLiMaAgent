<p align="center">
  <img src="backend/ui/sidebar.png" width="184" alt="HireQianLiMaAgent horse and briefcase logo">
</p>

<h1 align="center">HireQianLiMa · 千里马</h1>

<p align="center">
  A personal AI job search assistant that turns a job link into a tailored résumé and helps you prepare the application.
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="docs/user-guide.md">User guide</a> ·
  <a href="docs/job-application-workflow.md">Application workflow</a> ·
  <a href="docs/application-preparation.md">Browser support</a> ·
  <a href="docs/roadmap.md">Roadmap</a>
</p>

## From job link to application review

Upload your résumé once. HireQianLiMa keeps the original, builds a career profile you can correct, and uses your approved experience to tailor each new draft. Chat stays alongside the posting, résumé preview, or supported application form.

1. **Set up your profile.** Connect a model or start offline. Import a PDF or DOCX and check the extracted details.
2. **Paste a job link in Agent.** Start with the employer’s posting. If the site requires sign-in, select **Take control**, complete it in the dedicated browser and select **Continue** in chat.
3. **Review your résumé.** Use the original or generate a job-specific PDF of up to two pages. Ask for changes in chat, then confirm accuracy and save.
4. **Prepare the application.** Approve sharing the selected résumé and answers with the employer. On supported forms, the agent fills recognized fields and asks for missing details.
   When you enter a requested profile link in Workday, **Continue** remembers it for future matching questions. **Use once** keeps it out of memory. Salary answers stay with the posting.
5. **Take control.** Review the employer’s form, complete any remaining questions and submit it yourself.

> **You control submission.** A site may receive your data as soon as a field is filled or a file is selected. Preparing a résumé alone never authorizes an upload.

## Quick start

The current release runs locally in a browser. For macOS development, use Python 3.11 or newer. Python 3.12 is recommended.

From the repository root, run

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
test -f .env || cp .env.example .env
chmod 600 .env
python -m hireqianlima
```

Open the [local dashboard](http://127.0.0.1:8000). Use Microsoft Edge for browser assistance or install Chromium with `python -m playwright install chromium`. To use a different port, run `python -m hireqianlima --port 8001`.

Local profile management works offline. AI résumé writing requires a connected model and may incur provider charges. See [model setup and connection recovery](docs/user-guide.md#model-setup).

## What works today

| Capability | Current coverage |
| --- | --- |
| Career memory | Review extracted facts, correct your profile and reuse approved answers. |
| Résumé tailoring | Generate and revise a job-specific draft, preview the PDF and keep saved versions linked to the posting. |
| Application assistance | Selected Ashby and Greenhouse forms support assisted filling. Workday and iCIMS support is experimental. On recognized Workday steps, Agent can advance to the next page and pause for manual help before final review. |
| Job discovery | Optional searches use configured sources. Coverage depends on access and available providers. |

Direct Workday links show a live posting preview. When employer labels are ambiguous, **Check with AI** can help interpret public posting evidence.

After an earlier Workday upload, choose **Open Agent Browser** for a live view. **Take control** pauses the preview while you work in the browser. Reply **Done** in chat to recheck the tab. If the original session is unavailable, Agent can reopen the posting without repeating the upload. See [application preparation and limitations](docs/application-preparation.md).

## Privacy and storage

HireQianLiMa runs as a single-user service on loopback. SQLite stores your workspace locally under `.private/` by default. Keep this directory, browser profiles and `.env` private. The app supports macOS Keychain for remembered model connections.

Connected AI features can share selected résumé text, career evidence and job descriptions with your provider. LangSmith tracing is optional and off by default. See the [privacy guide](docs/user-guide.md#privacy).

Open **Settings → Activity log** to filter local agent, browser and system events or export matching rows as JSON. The SQLite workspace keeps up to 10,000 events. See the [user guide](docs/user-guide.md#activity-log) for coverage and limits.

## Development

The application uses Python, FastAPI, LangGraph, SQLite and Playwright. Native macOS and Windows installers are planned.

Run the regression suite in the activated virtual environment.

```bash
python -m unittest discover -s tests -v
```

See [additional test setup](docs/user-guide.md#tests) for optional browser and database checks.

| Product documentation | Engineering documentation |
| --- | --- |
| [User guide](docs/user-guide.md) | [Engineering guidelines](AGENTS.md) |
| [Résumé workflow](docs/resume-workflow.md) | [Living requirements](docs/requirements.md) |
| [Job discovery](docs/phase2-discovery.md) | [Foundation and storage](docs/phase1-foundation.md) |
| [Application preparation](docs/application-preparation.md) | [Delivery roadmap](docs/roadmap.md) |

## Agent Browser v15.3 (APP-037)

Workday preparation uses a dedicated browser profile. After sign-in, choose **Continue** in chat. The agent checks the job and application step again. When multiple tabs match, select the correct tab in chat or keep only that draft open and choose **Continue**. Tab numbers follow creation order. After upload starts the agent stays with the original draft. Only the owner submits. Live coverage varies by employer.
