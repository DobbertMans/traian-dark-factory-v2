# Stage 3 Status — tester

- **Stage:** Stage 3 (Track: `exposure`)
- **Branch:** `seat/tester` (synced with `main @ 285e34e` via `git merge --no-ff`)
- **State:** Stage 3 black-box test suite (`stage-3/tests_blackbox/`) authored, self-audited against `stages/stage-3/requirements.json` (48 clauses), and ready for branch review
- **Done:**
  - Merged `origin/main` (`285e34e` — mechanical union `stages/stage-3/requirements.json`) via `git merge --no-ff`
  - Extracted 14 Stage 3 requirement clauses into `stages/stage-3/requirements_tester.json`
  - Extended `stage-3/tests_blackbox/client.py` with `get_stage2_url`/`get_stage2_export_file`, pure `compute_via` reachability helper, and policy-agnostic `verify_plan_rules_3_and_4` validator
  - Updated `stage-3/tests_blackbox/run_blackbox.py` (`--stage2-url` / `--stage2-export-file` alongside `--stage1-url` / `--stage1-export-file`) and `stage-3/tests_blackbox/seed_populated.py` (Stage 3 `requires` chains and multi-day history across all 4 ecosystems)
  - Updated `test_02_domain_exposures_plans_risk.py` (`release.requires == []`) and `test_03_idempotency_transfer_concurrency_restart.py` (Stage 3 round-trip with `requires`/`via`/`as_of`, live Stage-2->Stage-3 import + `as_of` floor + exact pre-export replay, `crash_parallel_probe.py` `parallel` 200 requests @ 50 concurrency including `?as_of=` endpoints with `<= 1000ms`, and `SIGKILL` `restart` probe verifying `requires`/`via`/`as_of` persistence)
  - Added `stage-3/tests_blackbox/test_05_stage3_requires_via_plans_as_of.py` covering `POST /releases` `requires` validation/idempotency/raw-text preservation, `via` chains/diamonds/cycles/broken-reqs/ecosystem isolation, Rule 3/4 co-upgrade spec example & shared-slot/yank/freeze cases, and `as_of` historical queries (`GET /exposures`, `GET /summary`, `GET /deployments/{id}`) + check precedence (`limit`/`after` before `as_of`, auth/RBAC/404 before 422)
  - Self-audited all assertions against `challenges/exposure/spec/stage-3.md` and `stages/stage-3/requirements.json`, verified `py_compile`, imports, `unittest` discovery, and helper unit checks via `wsl python3`
- **In progress:**
  - Branch review by `@reviewer` on `seat/tester` (awaiting Stage 3 runnable service to execute live suite)
- **Next:**
  - `@reviewer` review `seat/tester` against `stages/stage-3/requirements.json`; once Stage 3 runnable service is up, run `python3 stage-3/tests_blackbox/run_blackbox.py --base-url <URL> --restart-cmd <CMD> -v` (and optionally `--stage2-url <STAGE2_URL>` / `--stage1-url <STAGE1_URL>`)
- **Last commit:** pending commit on `seat/tester`
