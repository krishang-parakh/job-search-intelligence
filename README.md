# Job Search Intelligence v2.0

Core-first, manual operation, no additional paid services. See [QA_README.md](QA_README.md) for installation, testing, live-collection safety gates and the public-web evidence fallback. The 81-employer registry is in `config/companies.json`. Keep resumes, credentials, job databases and contacts local, not in GitHub. Gmail is excluded; relevant public recruiter and hiring intelligence are retained as optional enrichment.

Core tests: `python -m unittest discover -s tests -v`. The healthcheck deliberately fails while exhaustive coverage remains unverified. The separate daily ChatGPT web-assisted search is paused pending production validation. Run `python network_preflight.py` to diagnose DNS before live validation. No paid integrations or automatic applications are enabled.
