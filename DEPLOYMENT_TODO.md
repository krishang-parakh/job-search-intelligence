# Deployment checklist

Do not enable scheduled collection until live validation and privacy checks pass. Use only free standard runners and free services; no paid resources, applications, or messaging.

## Priority 0 — public repository safety
- [ ] Audit all reachable Git history, branches, tags, and current files for credentials, personal records, and private identifiers.
- [ ] If sensitive content is found, restrict exposure, rotate affected credentials, and remediate history before proceeding.
- [ ] Verify ignore rules and artifact/log redaction. Do not publish personal inputs, database files, private reports, or contact exports.

## Priority 1 — live validation
- [x] Confirm DNS, HTTPS, and a public Greenhouse response from a network-enabled local environment (one employer smoke test).
- [ ] Validate all configured employer routes and allowed access; record blocked and partial sources explicitly.
- [ ] Check pagination, job identity, official links, date evidence, and full job descriptions.
- [ ] Validate eligibility and sponsorship evidence gates against real records.
- [ ] Run the full regression suite against the final release.
- [ ] Run two clean end-to-end passes; verify persistence, deduplication, and accurate coverage reporting.
- [ ] Confirm agreed production readiness threshold using actual evidence.

## Priority 2 — deployment (after validation)
- [x] Repository is public (verified via repository metadata).
- [ ] Verify standard GitHub-hosted runner use is free; avoid larger runners and paid services.
- [ ] Configure a manual-only GitHub Actions smoke-test workflow with least-privilege permissions, bounded runtime, concurrency limits, and no private artifacts.
- [ ] Run and inspect cloud connectivity and regression results.
- [ ] Verify private downstream tracking and safe credential handling, without exposing private configuration in logs.
- [ ] Enable daily scheduling only after acceptance checks; verify first scheduled run and failure reporting.
