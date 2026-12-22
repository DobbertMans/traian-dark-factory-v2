# Stage 4 Status — lead

- **Stage:** Stage 4 (Track: `exposure`) — Revisions, late scans and accepted risk
- **State:** IN PROGRESS — Phase 1 (canonical `stages/stage-4/requirements.json` merged on `main`; waiting on `builder-core` bootstrap)
- **Seed:** Copied frozen `stage-3/` (`stage-3-final @ ca0c8bbd1c30e34f4b562e84196e340a69034a4e`) → `stage-4/` on `main @ e16f51020bc2bce280ac201edb49b2578a2ef22e`
- **Frozen:** `stage-1/` (`stage-1-final`), `stage-2/` (`stage-2-final`), and `stage-3/` (`stage-3-final`) are permanently frozen and must never be modified.
- **Module Ownership:**
  - `builder-core`: `stage-4/Dockerfile`, `stage-4/RUN.md`, `stage-4/requirements*.txt`, `stage-4/.dockerignore`, `stage-4/app/{__init__,main,api,models,errors,domain,versions,reachability,state,timeline,history,records,operations,service,storage,transfer,views}.py`, `stage-4/tests/` (+ minimal Stage 4 starting-policy hook during bootstrap only, then `planner.py` & `planner_lib/` transfer exclusively to `optimizer`).
  - `builder-ui`: `stage-4/app/static/`, `stage-4/app/ui_routes.py`, `stage-4/tests_ui/`.
  - `optimizer`: `stage-4/bench/` immediately; `stage-4/app/planner.py` & `stage-4/app/planner_lib/` exclusively after `builder-core` bootstrap lands on `main`.
  - `tester`: `stages/stage-4/requirements_tester.json`, `stage-4/tests_blackbox/`.
  - `reviewer`: `stages/stage-4/requirements_reviewer.json`, `stages/stage-4/verdict.json`, `stages/stage-4/status/reviewer.md`.
- **Merged into `main`:**
  - `stages/stage-4/requirements.json` (45 clauses: `tester` 15 @ `0260358e` + `reviewer` 30 @ `19a7be12`; `REQ-S4-9.1` reconciled to Stage 4 "Upgrades": Stage 3→4 import bars scan `day < H` and `known < H` while preserving `as_of < H`)
- **Rejections:** none
- **Waiting On:**
  1. `builder-core` Stage 4 bootstrap (`stage-4/RUN.md` updated for Stage 4 + full Stage 4 core & starting policy + unit tests) → direct handoff to `reviewer` for `BRANCH_ACCEPT`.
  2. Parallel preparation by `tester` (`stage-4/tests_blackbox/`), `builder-ui` (Stage 4 UI evolutions), and `optimizer` (`stage-4/bench/`), ready to finalize on the merged bootstrap commit.
