# Resume workflow requirements

- Upload an existing PDF or DOCX as the trusted master resume.
- Store original files and version metadata privately; never commit them.
- On upload, create a version and activate it as the source for future tailoring.
- Future implementation: parse the selected base version, extract structured career facts, and let the user review or correct the facts before reuse.
- For each authorized application, retrieve the active base version, preserve its ID, analyze the job description, select relevant verified facts, generate a job-specific resume, validate factual accuracy and formatting, and store the generated document separately.
- Never overwrite the original resume or invent missing qualifications. Save both the base version ID and exact submitted resume version ID with each application.
- Support replacing the active base resume without altering historic application evidence. Future UI should support explicitly choosing and deleting unused base versions.
- Preserve a two-page ATS-friendly template unless the user configures otherwise.
- Store all personal career data, application answers, email and browser state under private storage or a private database. Never include unredacted private data in tracing or logs.
