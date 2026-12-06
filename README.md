# Job Search Intelligence v2.0

Manual-only, no additional paid integrations. The previous README contained an obsolete deployment approach; its history is preserved in Git.

See [QA_README.md](QA_README.md) for the current setup, actual test baseline, known defects, safety gates and commands. Run `python -m unittest discover -s tests -v` for offline regression tests or `python qa_healthcheck.py` for the employer-by-employer readiness report. Live fetch and Sheets writes are opt-in and disabled by default. The 94-company registry is in `config/companies.json`.

No full end-to-end extraction is certified. All private data, credentials, resumes, and databases must remain local. No schedules or automated applications are configured.
