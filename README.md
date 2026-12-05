# Job Search Intelligence v2.0 — local starter kit

Manual-only, no paid API, no outbound messages or applications. This is an implementation scaffold, **not an exhaustive live-search system yet**. No live jobs were retrieved during build. All company adapters are disabled until confirmed. Do not interpret empty results as zero vacancies.

## 1. Local setup (Mac)

Install Docker Desktop or an alternative compatible with Docker Compose; confirm its licence fits your personal use. Do not activate a paid trial. In Terminal, change into the extracted `jsi_v2` folder:

```sh
cp .env.example .env
# Generate a local secret; paste its output into N8N_ENCRYPTION_KEY in .env (do not share it).
openssl rand -hex 32
chmod 600 .env
# Optional syntax/config check, does not start containers:
docker compose config --quiet
docker compose build runner
docker compose up -d
```

Open http://localhost:5678. Create the local n8n owner account. Import `workflows/manual_scan.json` from the editor. Keep it inactive; it has only Manual Trigger and HTTP Request nodes. The runner is reachable only on the Compose network, not via a host-published port. No schedule, webhook trigger, messaging or application actions. The Compose file uses the n8n 2 major-version tag; pin an exact tested release once the import succeeds. Docker is not required for the CLI: create a Python 3.12 venv and `pip install -r requirements.txt`, then run `python pipeline.py init`. For CLI mode, set variables in your local environment; `.env` is read by Docker Compose, not automatically by Python.

Execute the workflow once **with LIVE_FETCH_ENABLED=0 and SHEET_WRITE_ENABLED=0**. Expect a dry-run coverage count of 94 Not Started, not 94 checked. This generates SQLite and CSV exports in `data/` without accessing job sites. Run tests locally with `python -m unittest discover -s tests -v` in a venv. When changing `.env`, run `docker compose up -d --force-recreate runner`.

## 2. Google Sheets service account

Use the dedicated workbook provided in this conversation, or upload the supplied xlsx to your own Google Drive and convert to native Google Sheets. Create a Google Cloud project at https://console.cloud.google.com/ and enable Google Sheets API at https://console.cloud.google.com/apis/library/sheets.googleapis.com . The script uses open-by-ID, so Drive API is not needed for its own sync. Use the standard free quota tier, no billing upgrade. Create a service account in IAM & Admin > Service Accounts, without broad project roles or domain-wide delegation. In its Keys section create a JSON key if your organisation permits it. Store it as `secrets/google-service-account.json`, `chmod 600` and never commit it. Share **only** the dedicated workbook with the service account's `client_email` (Editor). Set `SHEET_ID` in `.env` to the string between `/d/` and `/edit` in the workbook URL. Leave the credential path as supplied for Docker.

Check the workbook is the intended new one before enabling writes. Set `SHEET_WRITE_ENABLED=1`, recreate runner, then `docker compose exec runner python pipeline.py sync` to test. This populates the company register; no live job retrieval happens. Sheet sync uses RAW values, keyed upserts for generated tabs, and append-only for contacts, applications and intelligence. Existing rows in the latter tabs are preserved, not synced back to SQLite. Do not manually edit generated columns; use CSV import/config changes and rerun sync. The importer rejects unexpected headers; it never clears a whole sheet. Concurrent edits or multiple runner instances are unsupported. If organisational key creation or external sharing is blocked, stop and use user OAuth or manual CSV import instead.

## 3. Source configuration

`config/companies.json` contains 89 companies from the pasted list plus five approved legacy targets. 60 career URLs are carried forward from the project; 34 need a confirmed URL. Industry classifications are provisional and must be checked against your existing tracker. NCR employing entity and ambiguous names (Intrinsic, Matrix Global, Staffer.ai, etc.) require confirmation. No live source validation was performed. Verify identity, URL, ATS board token and permission individually, then set `approved_for_fetch` to true for permitted feeds only. Adapters implemented: Greenhouse, Lever, Ashby. The Greenhouse URLs for Interactive Brokers and Torq were carried forward; Lever and Ashby are ready for confirmed board slugs. Workday entries are labelled for manual recovery; no undocumented Workday endpoint is called. Other ATS and job-data APIs require provider-specific adapters or manual CSV imports. No paid subscriptions needed; don't add a source without verifying its terms and free limit. The collector does not filter geography prematurely: feed entries can include global jobs; reviewer must establish US eligibility. It does not assume dateUpdated/publishedAt is original posting date. Official listing status is not proof the apply link works. No scan automatically marks disappeared jobs closed. Review coverage as Partial until all required sources are verified.

For unsupported or blocked pages, use official career listings, authorised job board exports, or the optional browser script. On your Mac: `pip install playwright; playwright install chromium`; run `python browser_capture.py 'Company' 'https://official-job-url' --permitted`. Only use this on a public specific job page that allows automated access. The script reads public JobPosting JSON-LD, saves candidates to `data/browser_candidates.csv`, does not auto-paginate or defeat restrictions. Import them with `python pipeline.py import jobs data/browser_candidates.csv`. The main Docker runner does not include Playwright; local CLI only. Manual source resolution remains necessary for exhaustive coverage. LinkedIn must be used via permitted manual access/export, not scraped.

After verifying feed approval, **only when you decide to run a live collection** set LIVE_FETCH_ENABLED=1 and recreate runner. Execute manual workflow or `docker compose exec runner python pipeline.py scan --live`. Each company gets a coverage row. Failed feeds stay blocked/partial; they do not get reported as no matches. Do not enable live collection merely to test setup.

## 4. Research and evaluation

`data/research_input.jsonl` includes descriptions; only upload selected data to Deep Research deliberately. `data/review_template.csv` defines evidence and score fields. `data/job_import_template.csv` accepts manually discovered or authorised API-exported records. Use approved master prompt plus `prompts/research_handoff.md` with the actual resume (not included in ZIP). Transfer exports into Deep Research manually; the n8n workflow does NOT call OpenAI API or Deep Research. Once user explicitly approves a research run and receives its results, import candidates, export assigned IDs, then import completed reviews:

```sh
docker compose exec runner python pipeline.py import jobs /app/data/jobs_from_research.csv
docker compose exec runner python pipeline.py import reviews /app/data/reviews_from_research.csv
docker compose exec runner python pipeline.py sync
```

Review inputs need yes/no/unknown eligibility gates, sponsorship `confirmed` / `historical` / `unknown` / `incompatible`, evidence references, scores from 0–100. For main qualification, active_status must be `verified_active`, date_confidence high/medium, evidence and source provided, fit >=75, sponsorship allowed, eligible gates yes, dates in rolling 15 days. A recent repost goes into separate queue. Human/AI reviewer is responsible for source truth; code enforces provided labels and arithmetic, not independent verification. Missing priority factor leaves the priority score blank. If new observation changes key job facts, previous evaluation needs reverification. Direct ATS ID matching works when sources share IDs; composite fingerprint fallback can miss cross-source duplicates, so review differing IDs manually. Do not count overlap as more experience or treat arbitrary fit score as ATS score.

## 5. Hunter and professional connections

Create a free account at https://hunter.io/ and obtain your API key from https://hunter.io/api . Set HUNTER_API_KEY locally, recreate runner. One explicitly requested search: `docker compose exec runner python pipeline.py hunter FIRST LAST employer.example` (replace with verified professional name and actual employer domain). The local cap is 10 attempts/calendar month, conservative against Hunter's free credit pool. Check actual remaining credits in your Hunter account; external usage isn't tracked here. Returned confidence/verification are provider-reported, not evidence of relationship to role. No outreach or bulk contact finding. Record only relevant professional contacts, with sources and confidence, in `data/` using contact CSV header from export. Import contact records explicitly. Keep your LinkedIn CSV local in `data/Connections.csv`, then `docker compose exec runner python pipeline.py connections /app/data/Connections.csv`. Matches normalized exact employer names, writes `connection_matches.json` locally; it doesn't verify employment or fuzzy-match subsidiaries. Gmail is left for authorised narrowly scoped queries during research. No historical application import is configured because you selected start from next run.

## 6. GitHub

Use your existing private repo. Copy the scaffold into a new subfolder/branch, not over existing files. Ensure `.gitignore` excludes `data/`, `secrets/`, `.env`, CVs and exports. Review `git status` and `git diff --cached` before committing. Do not upload private files or secrets. No repository URL was supplied so no changes were pushed. The starter kit contains no credentials, resumes, LinkedIn data or live jobs.

## 7. Validation checklist / limitations

- Local Python synthetic tests passed at authoring time; Docker build and n8n import must be verified on your Mac.
- Google service account creation/sharing and Hunter signup/key are user-only steps; no credentials were created or tested.
- Company catalogue is complete as defined above, but URLs/adapters and company industries require validation. No live company coverage is claimed.
- No free third-party job API provider was specified; CSV import is the supported interchange until chosen.
- No automated sponsor-data acquisition, LinkedIn scraping, recruiter identification or semantic AI scoring is implemented; these are evidence-based Deep Research/manual stages. Full automation and exhaustive coverage need further per-employer integration and verification.
- Manual-only workflow, zero scheduled jobs, no sends, no applications, no paid API calls.
