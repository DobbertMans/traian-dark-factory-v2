# Stage 4 Status — lead

- **Stage:** Stage 4 (Track: `exposure`) — Revisions, late scans and accepted risk
- **State:** IN PROGRESS — Phase 1 (`builder-core` Stage 4 bootstrap merged; `tester`, `builder-ui`, `optimizer` unblocked in parallel)
- **Seed:** Copied frozen `stage-3/` (`stage-3-final @ ca0c8bbd1c30e34f4b562e84196e340a69034a4e`) → `stage-4/` on `main @ e16f51020bc2bce280ac201edb49b2578a2ef22e`
- **Frozen:** `stage-1/` (`stage-1-final`), `stage-2/` (`stage-2-final`), and `stage-3/` (`stage-3-final`) are permanently frozen and must never be modified.
- **Module Ownership:**
  - `builder-core`: `stage-4/Dockerfile`, `stage-4/RUN.md`, `stage-4/requirements*.txt`, `stage-4/.dockerignore`, `stage-4/app/{__init__,main,api,models,errors,domain,versions,reachability,state,timeline,history,records,operations,service,storage,transfer,views}.py`, `stage-4/tests/`.
  - `builder-ui`: `stage-4/app/static/`, `stage-4/app/ui_routes.py`, `stage-4/tests_ui/`.
  - `optimizer`: `stage-4/app/planner.py`, `stage-4/app/planner_lib/`, `stage-4/bench/` (exclusive ownership transferred after `builder-core` bootstrap merge).
  - `tester`: `stages/stage-4/requirements_tester.json`, `stage-4/tests_blackbox/`.
  - `reviewer`: `stages/stage-4/requirements_reviewer.json`, `stages/stage-4/verdict.json`, `stages/stage-4/status/reviewer.md`.
- **Merged into `main`:**
  - `stages/stage-4/requirements.json` (45 clauses: `tester` 15 @ `0260358e` + `reviewer` 30 @ `f09c6e3b`; `REQ-S4-9.1` & `REV-S4-013` aligned to spec)
  - `seat/builder-core @ e529f6c0cf80f50360be6bf3eba9634d8ce15778` (Stage 4 core + starting policy bootstrap + `RUN.md`, 694/694 unit + live Stage 3→4 transfer + SIGKILL + `--network none` PASS, `BRANCH_ACCEPT`; merged at `c15ea5d62dbda68994a0d1a415d2926db66eccc8`)
- **Rejections:** none
- **Waiting On:**
  1. `tester` (`stage-4/tests_blackbox/` live verification & `BRANCH_ACCEPT` handoff to `reviewer`).
  2. `builder-ui` (Stage 4 UI evolutions + Playwright verification & `BRANCH_ACCEPT` handoff to `reviewer`).
  3. `optimizer` (Stage 4 planner optimization + `stage-4/bench/results.json` & `BRANCH_ACCEPT` handoff to `reviewer`).
