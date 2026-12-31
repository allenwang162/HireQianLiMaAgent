# Phase 2 discovery and qualification

JOB-019 and JOB-021–027 supersede the earlier qualitative-only order and 30-result target. All scans are read-only toward public sources. No application, mail or account updates are performed.

## Running the workflow

1. Approve relevant career evidence. Matching preferences are search interests, never evidence of experience. The active résumé can inform preliminary ordering but its unreviewed text does not count as approved experience.
2. Check **Sources & history** for employer boards, optional direct links, the registry and morning settings. Add permitted boards as `greenhouse:token`, `lever:token` or `ashby:token`. Direct links support certain myworkdayjobs.com and jobs.dayforcehcm.com paths.
3. **Qualification & scoring** allows changing the six weights, thresholds, technical focus, leadership titles, industries, annual base floor and location preferences. Scan to save. A manual scan can separately authorize provider assessment. No key or model is needed for local matching.
4. First discovery covers the previous 168 hours. Subsequent scans seek new postings, refresh carryovers and revisit unresolved checks. The daily timer checks once a minute and catches up once on the current local date after the selected hour. Keep the dashboard service running. No OS wakeup or background installer is provided. Daily scans use the registry of supported public boards when the public index is enabled. They skip paid web search and model calls.
5. The Apply queue contains up to 20 qualified roles, new before reverified. Expand **Score details** for the components. **Needs review** explains gaps or unavailable evidence. Saved prior matches are not current verification. Marking an application updates the local tracker only. An archived lead can be restored. Confirmed applications and rejections cannot be restored to Ready.

## Sources and provenance

The public [Job Board Aggregator](https://github.com/Riley-Dorrington/job-board-aggregator) by Riley Dorrington provides [daily leads](https://github.com/Riley-Dorrington/job-board-data) under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). For personal noncommercial use. The app filters public metadata locally and extracts permitted board identifiers. No data is bundled. Up to 150 prioritized index leads expand into employer lookups. Missing chunks and inaccessible sources are reported. Index timestamps are not posting dates.

Employer adapters use [Greenhouse](https://developers.greenhouse.io/job-board.html), [Lever](https://github.com/lever/postings-api) and [Ashby](https://developers.ashbyhq.com/docs/public-job-posting-api). Seed sources include [EvolutionIQ](https://job-boards.greenhouse.io/evolutioniq), [Assured](https://jobs.ashbyhq.com/assured), [Guidewire](https://guidewire.wd5.myworkdayjobs.com/external), [Duck Creek](https://duckcreek.wd1.myworkdayjobs.com/duckcreekcareers) and [Sedgwick](https://sedgwick.wd1.myworkdayjobs.com/Sedgwick). Workday seeds are registry entries. Their roles require supported public direct postings discovered through queries, the index or owner links. No private Workday API is used.

Optional [Brave search](https://api-dashboard.search.brave.com/documentation/services/web-search) targets LinkedIn Jobs, Indeed, HiringCafe, Built In and ATS sites. Five requests may incur charges per manual scan. Explicit terms or approved generated searches are shared. Never send the actual résumé or application history to search. No account scraping. Unsupported links remain leads only.

## Verification and ranking

Official publication dates determine the window. Date-only values use midnight UTC. Missing dates including undated Lever responses are excluded. Up to 90 unique candidates undergo further checks. Exact requisitions or source IDs determine identity. URL aliases strip query parameters. Title and location alone cannot merge requisitions. Missing requisition, unresolved work arrangement, application ambiguity, residency restrictions and unsupported qualifications can hold a role for review. Explicit exclusions prevent Ready. HTTP errors do not establish closure. Greenhouse and Lever require title and form markers. Ashby and Workday use listing identity on the application route. Dayforce needs a public application control. An entry marker does not establish interactive submission capability.

The optional v2 model prompt receives the official description excerpt, role, target titles, industries and up to 30 filtered, approved career facts. Consent lasts one manual scan and at most 20 assessment calls. Model output must follow a schema and reference supplied evidence. No tools, chat history or credentials enter the prompt. Unknown or failed assessments are held for review. The provider does not decide availability, application history or final points.

Python assigns grades from 0 to 4. The model can grade technical, role and industry fit. Local mode uses evidence and keyword signals. Python always grades base pay, location and freshness. Each component contributes weight times grade divided by four. Technical, scope, domain, compensation, location and freshness default to 35/20/15/15/10/5. Missing salary remains unknown and earns half credit. Round totals half up. Default strong starts at 80, reasonable at 65 and lower scores are archived. Eligible new jobs precede reverified carryovers, then score descending, then stable identity. The rubric is a heuristic, not a hiring prediction.

## Persistence, authorization and recovery

Discovery schema v1 is additive to core schema v2. Separate tables track employers, configurations, jobs, observations, canonical aliases, assessments, verification evidence, application state and events, imported history, preferences, request attempts and run reports. NOT_APPLIED is the absence of a recorded application. Enter history as `gmail | Example | JR123 | confirmed`, `linkedin | Example | JR124 | rejected` or `tracker | Example | JR125 | applied`. A blank job reference is ambiguous. Title-only conflicts require review. Imports persist after scanning. No live Gmail or LinkedIn synchronization.

[LangGraph checkpoints](https://docs.langchain.com/oss/python/langgraph/persistence) reside in a separate protected SQLite file. An interrupted scan resumes with the same configuration, career context and consent. Changed input supersedes it. Completed checkpoint threads are released. Stable run and job IDs prevent duplicate observations on replay. An uncertain model request is not replayed automatically in the same run. A single-process lock prevents overlapping scans. LangSmith is opt-in and receives node labels, generated IDs, status and duration only. File permissions do not encrypt storage.

## Verification and remaining limits

Synthetic tests in test_discovery_scan.py, test_fit.py and test_qualification.py exercise ranking, missing pay, history suppression, separate requisitions, closures versus outages, Ohio restrictions, citations, scheduler ticks and restart from a failed persistence node. A browser check produced one 93/100 synthetic match and a separate review job. Rejecting the match removed it immediately.

Live model calibration, native Gmail and LinkedIn account sync, custom-site browser verification and always-on scheduling remain pending. Free text may omit or obscure mandatory requirements. Review official descriptions before applying. Earlier live ATS checks observed a Workday 429 and a Dayforce posting without an accessible Apply marker. No production coverage guarantee.
