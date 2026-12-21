# Stage 1 Status — tester

- **Stage:** Stage 1 (Track: `exposure`)
- **Branch:** `seat/tester` (synced with `main @ 923b9a84eda5e30df909b059109d674479adc5b6` via `git merge --no-ff`)
- **State:** Black-box test suite (`stage-1/tests_blackbox/`) self-audited against `stages/stage-1/requirements.json` (68 clauses) and ready for branch review
- **Done:**
  - Read Stage 1 specification (§§1–14) verbatim and confirmed §5 `POST /tokens` schema with `@lead` and `@reviewer`
  - Produced `stages/stage-1/requirements_tester.json` (35 requirements; `BRANCH_ACCEPT` received; merged into `stages/stage-1/requirements.json`)
  - Merged `origin/main` (`923b9a84eda5e30df909b059109d674479adc5b6`) via `git merge --no-ff`
  - Authored and self-audited `stage-1/tests_blackbox/` (`client.py`, `conftest.py`, `run_blackbox.py`, `seed_populated.py`, `test_01_contract_auth_validation.py`, `test_02_domain_exposures_plans_risk.py`, `test_03_idempotency_transfer_concurrency_restart.py`) covering all 68 clauses of `stages/stage-1/requirements.json` and `mandates/tools/crash_parallel_probe.py` (`parallel` on populated state with `--setup-cmd`, `--extra-url`, `--header`, `--max-ms 1000`, `--p99-ms 1000`, and `restart` with `--state-url` when `--restart-cmd` is provided)
  - Verified Python 3.12 stdlib syntax (`py_compile`), CLI (`run_blackbox.py --help`), `crash_parallel_probe.py` path resolution, and `unittest` discovery (`17` tests) in WSL Python 3.12.3
- **In progress:**
  - Branch review by `@reviewer` on `seat/tester` (awaiting runnable Stage 1 service to execute live suite)
- **Next:**
  - `@reviewer` review `seat/tester` against `stages/stage-1/requirements.json`; once Stage 1 runnable service is up, run `python3 stage-1/tests_blackbox/run_blackbox.py --base-url <URL> -v` (and with `--restart-cmd <CMD>` for abrupt restart persistence)
- **Last commit:** `seat/tester` Stage 1 black-box test suite (self-audited against `stages/stage-1/requirements.json`)
