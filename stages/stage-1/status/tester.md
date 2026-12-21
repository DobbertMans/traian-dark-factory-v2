# Stage 1 Status — tester

- **Stage:** Stage 1 (Track: `exposure`)
- **Branch:** `seat/tester` (branched from `main @ a5a8912fb812a2e284946e589dd01cae7e3e1fa9`)
- **State:** Extracted independent Stage 1 requirements (`stages/stage-1/requirements_tester.json`); preparing black-box test suite (`stage-1/tests_blackbox/`)
- **Done:**
  - Read Stage 1 specification (§§1–14) verbatim
  - Produced `stages/stage-1/requirements_tester.json` (35 requirements covering §§1–14: invariants, resource/latency limits, crash persistence, days/versions/ranges/names validation, check precedence, `/_test/reset`, auth/RBAC & token rotation, releases, advisories, scans/deployments/changes, exposure lifecycle & pagination, plans, risk & summary, idempotency, state transfer, and §14 policy freedom)
  - Validated JSON syntax via PowerShell `ConvertFrom-Json`
- **In progress:**
  - Waiting for `stages/stage-1/requirements.json` merge on `main` and runnable Stage 1 skeleton
  - Designing `stage-1/tests_blackbox/` test cases strictly from the specification
- **Next:**
  - Author comprehensive black-box tests in `stage-1/tests_blackbox/` (including `mandates/tools/crash_parallel_probe.py` checks) once `requirements.json` lands, self-audit against `requirements.json`, commit, push, and hand off
- **Last commit:** `seat/tester` initial Stage 1 requirements extraction (`requirements_tester.json`)
