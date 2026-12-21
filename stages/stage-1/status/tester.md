# Stage 1 Status — tester

- **Stage:** Stage 1 (Track: `exposure`)
- **Branch:** `seat/tester` (branched from `main @ a5a8912fb812a2e284946e589dd01cae7e3e1fa9`)
- **State:** Drafted Stage 1 black-box test suite (`stage-1/tests_blackbox/`); awaiting `stages/stage-1/requirements.json` on `main` for final self-audit and handoff
- **Done:**
  - Read Stage 1 specification (§§1–14) verbatim and got §5 `POST /tokens` schema confirmation from `@lead`
  - Produced `stages/stage-1/requirements_tester.json` (35 requirements) and pushed (`cd50de4764cf4a0144f9c203e7f0b52b9579d678`)
  - Authored `stage-1/tests_blackbox/` (`client.py`, `conftest.py`, `run_blackbox.py`, `seed_populated.py`, `test_01_contract_auth_validation.py`, `test_02_domain_exposures_plans_risk.py`, `test_03_idempotency_transfer_concurrency_restart.py`) using Python 3.12 stdlib + `mandates/tools/crash_parallel_probe.py`
  - Verified syntax (`wsl python3 -m py_compile`) and test discovery (`17` tests discovered)
- **In progress:**
  - Waiting for `stages/stage-1/requirements.json` to land on `main` (and runnable Stage 1 skeleton)
- **Next:**
  - Merge `origin/main` via `git merge --no-ff` once `requirements.json` lands, self-audit every test assertion against `stages/stage-1/requirements.json` and the spec, run against the live service once available, push, and hand off to `@reviewer` and `@lead`
- **Last commit:** `seat/tester` draft black-box suite (`stage-1/tests_blackbox/`)
