# Stage 4 Status — tester

- **Stage:** Stage 4 (Track: `exposure`) — Revisions, late scans and accepted risk
- **Branch:** `seat/tester` (merged `origin/main @ 6c1f7e51b30b36a8989e31ffc81d4bf0e2c724a8` via `git merge --no-ff`)
- **State:** Stage 4 black-box test suite (`stage-4/tests_blackbox/`) self-audited, executed live against Stage 4 + live Stage 1/2/3 transfers + SIGKILL restart, and ready for `BRANCH_ACCEPT` review by `@reviewer`
- **Done:**
  - Merged `origin/main` (`189bc83`, `fac3c7f`, `53df45a`, `6c1f7e5`) via `git merge --no-ff`
  - Extracted 15 Stage 4 requirement clauses into `stages/stage-4/requirements_tester.json`
  - Expanded `stage-4/tests_blackbox/` (`client.py`, `run_blackbox.py`, `seed_populated.py`, `test_01`–`test_03`, `test_06`) for all Stage 4 clauses, Stage 1–3 regression, live Stage 1/2/3 -> Stage 4 export/import transfers, concurrency, and `SIGKILL` persistence
  - Fixed two test-side ordering bugs uncovered during live Stage 4 execution (`test_03` pre-seeding `A2` before `bad_key` loop on `/advisories/A2/withdrawal` so step-3 `404` passes and step-4 `422` `Idempotency-Key` validation runs; `test_06` publishing `A-ZERO` on `pkg-zero` at `day=0` before advancing `highest_accepted_day` to `25`) and added boundary assertions (`GET /advisories/{id}` after withdrawal, `since == day`, `until == day`, Stage 2->4 `known >= H` floor)
  - Ran full `stage-4/tests_blackbox/run_blackbox.py` live against `stage-4` + `stage-3` + `stage-2` + `stage-1` + `SIGKILL` restart in WSL2 (`tester-venv`, no Docker/uvloop/httptools): **33/34 PASS** (`test_01` 7/7, `test_02` 5/5, `test_04` 6/6, `test_05` 4/4, `test_06` 7/7, `test_03` 4/5 incl. `SIGKILL` restart & Stage 1/2/3->4 transfers). The sole failure in WSL2 is `test_concurrent_mutations_and_populated_parallel_probe` (`200/200` HTTP `200`, `error_count=0`, `p50=89.88ms`, `p95=1227.06ms`, `p99=1321.68ms`, `max=1373.33ms` vs `<=1000ms`), attributable to WSL2 loopback + `uvicorn 0.34.0` without `uvloop`/`httptools` (frozen `stage-3` measured `p99=1693.64ms, max=1748.76ms` in the same WSL2 environment vs `p99=71.02ms, max=76.97ms` in Docker); `--max-ms 1000 --p99-ms 1000` is kept per §2 / `REV-S4-027` for Docker verification.
- **In progress:**
  - Awaiting `@reviewer` `BRANCH_ACCEPT` review on `seat/tester`
- **Next:**
  - `@reviewer` review `seat/tester` and run `python3 stage-4/tests_blackbox/run_blackbox.py --base-url <STAGE4_URL> --restart-cmd <RESTART_CMD> --stage3-url <STAGE3_URL> --stage2-url <STAGE2_URL> --stage1-url <STAGE1_URL> -v` against the Dockerized Stage 4 service
- **Last commit:** pending commit on `seat/tester`
