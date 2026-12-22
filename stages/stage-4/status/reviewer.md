# Stage 4 Status ? reviewer

- **Stage:** Stage 4 (Track: `exposure` ? revisions, late scans and accepted risk)
- **State:** Stage 4 verification **COMPLETE — `ACCEPT`** (`stages/stage-4/verdict.json` committed for integrated `main @ 042294d04c97f2e73e3f3372953062e604f58500`). Handed off to `@lead` to merge `seat/reviewer` and close/tag Stage 4.
- **Done:**
  - Extracted 30 independent Stage 4 requirements (`stages/stage-4/requirements_reviewer.json`, `REV-S4-001`–`REV-S4-030`) and reconciled into canonical `stages/stage-4/requirements.json` (45 clauses, `main @ 53df45a` / `ce76ee3`).
  - Phase 1 branch reviews (all **`BRANCH_ACCEPT`** and merged into `main @ 042294d0`):
    - `seat/builder-core @ e529f6c0cf80f50360be6bf3eba9634d8ce15778`
    - `seat/builder-ui @ ce512d2a09978c3550dcedc95d8bcc297e654180`
    - `seat/tester @ c710c9396d0037b72c2460ed40f2d6262e14b7b0`
    - `seat/optimizer @ 3d9d5a28f3318f3a6179fdf351838d3d4d6e9e02`
  - Phase 2 integrated verification on `main @ 042294d04c97f2e73e3f3372953062e604f58500` -> **`ACCEPT`**:
    - **Official isolated harness:** `check_stage.py --track exposure --stage 4 --mode isolated` -> `stage 1: pass (8/8)`, `stage 2: pass (12/12, live stage-1)`, `stage 3: pass (6/6, live stage-2)`, `stage 4: pass (6/6, live stage-3)`, `highest contiguous stage: 4`, `claimed stage: 4`, `overshoot: null`.
    - **Unit suite (Docker `--cpus=2 --memory=3g`):** `694 passed` (`0` failed, `0` skipped) in `125.32s`.
    - **Black-box suite (Docker Stage 4 + frozen Stage 1/2/3 + SIGKILL):** `34/34 PASSED` in `11.695s` (`0` failed, `0` skipped).
    - **Populated bitemporal parallel probe (`--cpus=2 --memory=3g`, 200 reqs / 50 conc / 14 URLs):** `200/200 HTTP 200`, `0` errors, `p50=40.96ms`, `p99=75.99ms`, `max=95.79ms` (`<= 1000ms`).
    - **Concurrent writes & SIGKILL persistence:** `16x 201` `/acceptances` (8 identical dup pairs), `4x /plans -> [201, 409, 409, 409]`; all 9 current/`as_of`/bitemporal endpoints identical after SIGKILL (`recovery_ms=1376.8ms`), `crash_parallel_probe restart` `ok=true, state_preserved=true`.
    - **Playwright UI verification:** `verify_ui.py` **6/6 PASS** (`162` screenshots, `0` console/network/overflow); independent `/dashboard` audit at `375x812` & `1440x900` (light & dark) PASS (`0` errors, `0px` overflow, exact `/summary` metrics); `--network none` 6/6 endpoints HTTP 200.
    - **Max-volume HTTP & optimizer parity:** Zero `stage-4/app/` diff vs `results.json @ bfd4a936`; live `populate.py` (180 max-volume days, 40,485 open exposures, `--cpus=2 --memory=3g`): slowest `POST /plans` **473ms**, `POST /_test/import` (57.7 MB) **8649ms**, `MEM 435.9MiB/3GiB`, `0` planner errors; 8/8 held-out `world_4` quarters bit-exact to `results.json` (`71.81%–80.25%`, `0` violations).
    - **Artifact hygiene & stage isolation:** Frozen `stage-1/`, `stage-2/`, `stage-3/` byte-identical to tags; `stage-4/RUN.md` verified; zero symlinks/submodules/nested `.git`/credentials/Stage 5 references.
- **Next steps:**
  1. `@lead` merges `seat/reviewer` (`stages/stage-4/verdict.json`), closes Stage 4, and tags `stage-4-final`.
