# Job Search Intelligence: manual QA

This is the code-only, free/manual configuration. No Hunter, n8n, recurring schedules, messaging or application submission. Do not use an older Docker/Hunter setup from the original README.

## Offline diagnostics

From the repository root, use Python 3.10+ and install the requirements in a virtual environment. Run `python qa_healthcheck.py` or `python -m unittest discover -s tests -v`. The healthcheck emits `data/qa_healthcheck.json` and exits nonzero until full coverage has been independently verified; a passing unit test is not a live coverage claim.

Baseline on December 5, 2026: 29 tests, 25 pass, 3 assertions fail and 1 error. Known gaps intentionally remain visible: missing Workday parser, low-confidence reposts allowed, empty descriptions can qualify, repeated review can be labelled new. Source registry has 94 entries and zero fetch approvals. All live flags remain off. Do not mark all sources approved without checking allowed access.

## Optional public-source probe

Only after verifying an employer's permitted access and setting its `approved_for_fetch` flag, run `python qa_healthcheck.py --live --company "Torq" --skip-unit-tests`. Without a company filter the tool considers every configured company, but skips unapproved entries. It makes a bounded, nonauthenticated HTTP probe with a robots check; no CAPTCHA bypass, private account scraping or pagination automation. HTML readability and feed samples never imply all listings were retrieved. Errors and empty feeds are unresolved, not zero vacancies.

## Current limitations

Seven Workday entries lack a parser. Most portals require individual adapters or permitted browser-assisted research. Direct network access in the authoring environment is unavailable; separate public web research checked every configured URL and found 74 readable responses, 11 empty pages, 9 access errors; 21 listing samples, 18 sample detail pages opened, 15 with confirmed sample description text. No complete employer pagination or eligibility audit is certified. Interactive Brokers' official career site now points to a Dayforce board; review and update the old Greenhouse configuration before live use.

Google Sheets connector write access was verified previously; local service-account sync is not tested. The current Google Sheets tab headers match the original Python schema. LinkedIn CSV parser ran locally; raw contacts remain off GitHub. Deep Research, local execution and the connected Sheets account are separate environments; no automated handoff or subscription billing is configured.
