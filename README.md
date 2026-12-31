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
  <a href="docs/application-preparation.md">Browser support</a> ·
  <a href="docs/roadmap.md">Roadmap</a>
</p>

## From job link to application review

Upload your résumé once. HireQianLiMa keeps the original, builds a career profile you can correct, and uses your approved experience to tailor each new draft. Chat stays alongside the posting, résumé preview, or supported application form.

1. **Set up your profile.** Connect a model or start offline. Import a PDF or DOCX and check the extracted details.
2. **Paste a job link in Agent.** Start with the employer’s posting. If the site requires sign-in, complete it in the dedicated browser and reply **Done**.
3. **Review your résumé.** Use the original or generate a job-specific PDF of up to two pages. Ask for changes in chat, then confirm accuracy and save.
4. **Prepare the application.** Approve sharing the selected résumé and answers with the employer. On supported forms, the agent fills recognized fields and asks for missing details.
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
| Application assistance | Selected Ashby and Greenhouse forms support assisted filling. Workday and iCIMS support is experimental. |
| Job discovery | Optional searches use configured sources. Coverage depends on access and available providers. |

If an earlier upload cannot be verified, Agent pauses for attachment review. It cannot automatically take over a detached browser session. See [application preparation and limitations](docs/application-preparation.md).

## Privacy and storage

HireQianLiMa runs as a single-user service on loopback. SQLite stores your workspace locally under `.private/` by default. Keep this directory, browser profiles and `.env` private. The app supports macOS Keychain for remembered model connections.

Connected AI features can share selected résumé text, career evidence and job descriptions with your provider. LangSmith tracing is optional and off by default. See the [privacy guide](docs/user-guide.md#privacy).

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
