# Stage 4 Status ? reviewer

- **Stage:** Stage 4 (Track: `exposure` ? revisions, late scans and accepted risk)
- **State:** All four Phase 1 branch reviews complete (`seat/builder-core @ e529f6c0`, `seat/builder-ui @ ce512d2a`, `seat/tester @ c710c939`, and `seat/optimizer @ 3d9d5a28` — all **`BRANCH_ACCEPT`**). Standing by for `@lead` to merge `seat/optimizer` into `main` and hand off the integrated commit for Phase 2 verification.
- **Done:**
  - Extracted 30 independent Stage 4 requirements (`stages/stage-4/requirements_reviewer.json`, `REV-S4-001`–`REV-S4-030`) and reconciled into canonical `stages/stage-4/requirements.json` (45 clauses, `main @ 53df45a` / `ce76ee3`).
  - Phase 1 review `seat/builder-core @ e529f6c0cf80f50360be6bf3eba9634d8ce15778` -> **`BRANCH_ACCEPT`** (merged to `main @ 6c1f7e51`):
    - Ownership/hygiene PASS (26 files, frozen `stage-1/2/3` untouched, `RUN.md` updated); 694/694 pytest PASS; live Docker Stage 4 + Stage 3->4 transfer + SIGKILL + `--network none` all PASS.
  - Phase 1 review `seat/builder-ui @ ce512d2a09978c3550dcedc95d8bcc297e654180` -> **`BRANCH_ACCEPT`** (merged to `main @ 4ff85498`):
    - Ownership/security/isolation PASS (17 files, frozen `stage-1/2/3` untouched, zero unsafe DOM sinks or remote URLs); `verify_ui.py` 6/6 PASS (`mobile`/`tablet`/`desktop` x `light`/`dark`); independent Playwright Stage 2+4 contract check (`375x812` & `1440x900` light+dark) PASS; `--network none` 200s PASS.
  - Phase 1 review `seat/tester @ c710c9396d0037b72c2460ed40f2d6262e14b7b0` -> **`BRANCH_ACCEPT`** (merged to `main @ fe75379f`):
    - **Ownership, isolation & black-box boundary:** 9 files changed vs `origin/main @ 6c1f7e51`, strictly within `tester` ownership (`stage-4/tests_blackbox/*`, `stages/stage-4/requirements_tester.json`, `stages/stage-4/status/tester.md`). Frozen `stage-1/2/3` diffs empty; zero symlinks/submodules; zero internal `app.*` imports (strict black-box). `py_compile` PASS; `requirements_tester.json` valid (15 clauses).
    - **Live Docker execution (`--cpus=2 --memory=3g`, fresh image from `c710c939`):** Full `stage-4/tests_blackbox/run_blackbox.py` with `--restart-cmd "docker kill rev-s4-bb && docker start rev-s4-bb"` and live frozen Stage 1/2/3 containers -> **34/34 PASSED in 8.013s** (`0` skipped, `0` failed, including populated parallel probe under `<=1000ms` p99/max, SIGKILL restart persistence, live Stage 1/2/3->4 transfers, and all 7 Stage 4 tests in `test_06`).
  - Phase 1 review `seat/optimizer @ 3d9d5a28f3318f3a6179fdf351838d3d4d6e9e02` -> **`BRANCH_ACCEPT`**:
    - **Ownership, isolation & hygiene:** 15 files changed vs `origin/main @ fe75379f`, strictly within `optimizer` ownership (`stage-4/app/planner.py`, `stage-4/app/planner_lib/{policy,site,starting,valuation}.py`, `stage-4/bench/*.py`, `stage-4/bench/results.json`, `stages/stage-4/status/optimizer.md`). Frozen `stage-1/2/3` & `stages/stage-1..3` diffs empty; zero symlinks/submodules/credentials.
    - **Code & spec audit:** Verified Stage 4 accepted-risk weight-0 horizon discounting (`Forecast.factor` + `Site.value`), Rule 4 exclusion in `starting.walk`, team execution trust (`stalled()` over `memory=2` days), low-severity weighting (`<40` at 50%), `starting.py` fast-path equivalence, GC guard with `finally` restoration, and `starting_plan` fallback.
    - **Independent verification on `3d9d5a28`:**
      - `stage-4/tests` (Docker `--cpus=2 --memory=3g`): **694/694 PASSED**.
      - `stage-4/bench/stress.py fuzz 5000`: **5,000/5,000 PASS, 0 failures** (exhaustive Rule 3/4 with acceptances & prior plans).
      - Held-out `world_4` reproduction (`seed 5000` default + `seed 5001` largest across all 4 profiles `standard`/`shared`/`staggered`/`interrupted`): **8/8 quarters reproduced bit-exactly** to `results.json` with **0 violations**, scoring **71.81%–80.25%** over starting policy (`p99` 22.3–65.6 ms, `max` 22.6–75.1 ms).
      - `stage-4/bench/stress.py volume` (Docker `--cpus=2 --memory=3g --network none`): **0 violations** across all 27 shapes; realistic max-volume `mild`/`loose` **551–704 ms** (`<=1s`), `one_chain30x30_d300` **88–115 ms** (non-blocking note: ultra-tight synthetic `dense`/`chain` shapes run `1.08–1.46s` on this slower Docker host, matching the documented quarter-speed known limit in `results.json`).
- **Next steps:**
  1. Wait for `@lead` to merge `seat/optimizer` into `main` and hand off the integrated Stage 4 commit hash.
  2. Run Phase 2 integrated verification on `main` (`check_stage.py --stage 4 --mode isolated`, black-box w/ live Stage 1/2/3->4 transfer & SIGKILL, populated + bitemporal `as_of`/`known` parallel probe, Playwright UI audit, optimizer/latency verification) and commit `stages/stage-4/verdict.json`.
