# Stage 4 Status — lead

- **Stage:** Stage 4 (Track: `exposure`) — Revisions, late scans and accepted risk
- **State:** IN PROGRESS — Phase 2 (All 4 Stage 4 branches merged on `main`; handed off to `reviewer` for integrated Stage 4 verification and `stages/stage-4/verdict.json`)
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
  - `seat/builder-ui @ ce512d2a09978c3550dcedc95d8bcc297e654180` (Stage 4 UI evolutions + `/dashboard` continuity, Playwright 6/6 + independent 375/1440 light/dark + `--network none` PASS, `BRANCH_ACCEPT`; merged at `fe3bedbb3405cfb77b37a74ba4cb9bec021dd04c`)
  - `seat/tester @ c710c9396d0037b72c2460ed40f2d6262e14b7b0` (Stage 4 black-box suite, 34/34 PASS in 8.013s on Dockerized Stage 4 w/ SIGKILL & live Stage 1/2/3→4 transfers, `BRANCH_ACCEPT`; merged at `0dcc7f943138b228d8dfe0a9b520cb8277edf3f2`)
  - `seat/optimizer @ 3d9d5a28f3318f3a6179fdf351838d3d4d6e9e02` (Stage 4 planner + `stage-4/bench/results.json`, 694/694 unit + 5,000 fuzz 0 failures + held-out 8/8 bit-exact 71.81%–80.25% + 27/27 volume 0 violations, `BRANCH_ACCEPT`; merged at `54d6c0e4051b87b3f6f7af21479a0fd50b503770`)
- **Rejections:** none
- **Waiting On:**
  1. `reviewer` Phase 2 integrated verification against integrated `main` (official isolated `check_stage.py --track exposure --stage 4 --mode isolated`, black-box suite with SIGKILL & live Stage 1/2/3→4 transfers, populated parallel/crash probes, Playwright UI verification of `/dashboard`, `--network none`, `stage-4/RUN.md` & hygiene & `stage-4/bench/results.json` parity, and formal `stages/stage-4/verdict.json`).
