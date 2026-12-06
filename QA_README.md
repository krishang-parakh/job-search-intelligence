# Job Search Intelligence v2.0 — core-first QA

No additional paid services. Gmail is excluded. Public-web recruiter discovery, job-linked hiring intelligence, LinkedIn CSV referrals and draft outreach remain optional enrichment; none is required for job eligibility. No email sending or application submission. Python execution remains manual; a separately authorized daily ChatGPT web-assisted task is paused for the 94-employer registry. This task does not run the Python collector.

## Install and test

Use Python 3.10+ in a virtual environment. Install requirements and run:

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python qa_healthcheck.py
```

The offline health check deliberately exits nonzero while live coverage is not certified. Earlier December 5, 2026 baseline passed 88 tests; see latest patch below. All tests use synthetic fixtures; see the separate real-data smoke test record. Direct HTTP DNS resolution was blocked in the authoring runtime. Do not treat a passing fixture suite as verification of live websites.

## Core execution

For automated retrieval, verify each employer's identity, source URL, site access rules, adapter and pagination before setting its individual `approved_for_fetch` flag. Live collection is off by default. Use `LIVE_FETCH_ENABLED=1 python pipeline.py scan --live` only for reviewed approved sources; `python pipeline.py scan` is an offline diagnostic. The collector records blocked/partial/not-started coverage, not inferred zero jobs. Workday, Greenhouse, Lever, Ashby and employer-specific HTML routes have parsers; candidate mappings require live validation.

For public-web-assisted review when direct Python networking is unavailable, use `evidence_batch.py` with reviewed evidence JSON, an explicit SQLite path and output directory:

```sh
python evidence_batch.py capture.json --db data/jobs.db --output data/reviewed_run
```

The import requires today's date (Eastern), unique employer/requisition identities, source URLs, reviewed descriptions, and evidence URLs for positive sponsorship, active status and confident dates. It atomically imports jobs and reviews, logs every company and never certifies exhaustive coverage from a manually reviewed sample. A sample batch must not be used as proof of all-employer retrieval. Use official job details and cite evidence; a URL alone does not establish that a claim is true. Do not treat first-seen as a posting date. Do not approve an ambiguous sponsorship or eligibility claim. Mark jobs reported only after actual delivery (`python pipeline.py mark-reported JOB_ID ...`, or call `mark_reported` on the same explicitly selected database). Test on a separate database first.

The public-web sample on December 5, 2026 covered four employers, four unique records, one qualifying record, one sponsorship verification record and two exclusions; a second run against the isolated database after simulated delivery produced zero repeat recommendations. This is not a complete 94-employer search or a production database update. Official application-form rendering was not verified for the qualifying sample.

Google Sheets connector access was verified separately. Local service-account synchronization requires its own authorized credentials and live test. The sheet planner rejects duplicate IDs/header mismatches and preserves user-owned history; fixture tests do not certify live sync. No test records were uploaded to the production Sheet.

Current registry: 94 entries, 45 candidate configured extraction routes, 44 with a corresponding parser family (including 13 unverified HTML routes), 50 unsupported/manual, zero automated fetch approvals. No exhaustive employer coverage certified. Do not launch comprehensive Deep Research on the basis of test counts alone.

Sponsorship triage: `sponsorship.py` flags contradictory job text for verification and accepts official DOL disclosure CSV rows only for exact reviewed legal names and comparable SOC codes, certified H-1B LCAs within 730 days. This produces evidence candidates, not petition approvals or automatic current-role sponsorship. No live DOL download has been validated. Official disclosure source: https://www.dol.gov/agencies/eta/foreign-labor/performance. The five new employer routes are Bose, Rochester Regional, Cardinal Health, American Red Cross, and Everpure. Live API access remains unverified.

P0 update: Walmart, Salesforce, Bank of America, HPE, Accenture and Qualcomm employer-branded Workday postings establish candidate route identities only; additional boards and full scope remain unverified. Workday health probes now call the actual collector rather than the marketing page. `python network_preflight.py` diagnoses DNS but does not prove HTTP or site permissions. Daily scheduling stays paused. No paid runner or public repository was enabled.

## Parallel P0 patch
Amazon and SmartRecruiters public endpoint candidates are now implemented, with conservative pagination and description checks. Blend360 and SanDisk have employer-branded SmartRecruiters evidence. Total parser mappings: 47/94, including 13 unverified HTML candidates; no new live approvals. 101 offline tests pass. Live API access, source permissions and exhaustive collection remain unverified. The scheduler stays paused.

## ATS expansion (December 5, 2026)
74/94 candidate mappings: 28 Workday, 8 Greenhouse, 20 generic HTML, 5 Oracle, 3 SmartRecruiters, 3 Phenom, 2 Jibe, 2 Eightfold, 1 each Amazon, Lever, Ashby. 20 unmapped. Four new community-documented API families are implemented as conservative candidate parsers; generic HTML requires verified link patterns, JSON-LD and pagination. No live approval flags changed. Scope-limited parent-company boards and ambiguous frontend identities require manual confirmation before promotion. Workday handles first-page-only totals; Greenhouse detects mismatched totals and duplicate postings; Lever includes qualification and additional sections; Ashby handles URL identity fallback and duplicate detection. Protocol reference: https://github.com/danielhagever/job-board-apis and official vendor public posting docs. Live schema, permissions, scope and pagination remain unverified; no source is certified exhaustive. Daily schedule remains paused.
Latest regression: 118/118 passed. Fresh isolated database: two scans, 188 coverage rows, zero network calls, zero jobs; all employers remained not started under the approval gate. DNS preflight failed 5/5 hosts.

## Active scope and network execution
The active registry is now 81 employers; 13 unwanted employers removed at user direction. Historical observations are preserved but excluded from new reports. 79 candidate mappings, 2 manual routes, zero live-certified routes. The five additional HTML patterns are candidates, not verified parsers. Use the standalone `network_live_probe.py` on a network-enabled computer to validate a documented public Greenhouse endpoint without a credential or paid compute. No scheduling.
