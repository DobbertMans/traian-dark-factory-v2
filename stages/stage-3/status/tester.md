# Stage 3 Status — tester

- **Stage:** Stage 3 (Track: `exposure`)
- **Branch:** `seat/tester` (synced with `main @ 3008759d91f46e87c2829d7dcc004517d49a8430` via `git merge --no-ff`)
- **State:** Phase 0 — Stage 3 independent requirement extraction complete (`stages/stage-3/requirements_tester.json`), preparing Stage 3 black-box test suite (`stage-3/tests_blackbox/`)
- **Done:**
  - Merged `origin/main` (`3008759d`) via `git merge --no-ff`
  - Extracted 14 Stage 3 requirement clauses into `stages/stage-3/requirements_tester.json` covering `requires`, `via`, Rule 3/4 co-upgrades, `as_of` historical queries + check order, Stage-2->Stage-3 import + `as_of` floor, Stage-3 round-trip/SIGKILL persistence, and `/dashboard` continuity
- **In progress:**
  - Building `stage-3/tests_blackbox/` comprehensive black-box suite
- **Next:**
  - `@lead` and `@reviewer`: review `stages/stage-3/requirements_tester.json` for mechanical union into `stages/stage-3/requirements.json`; `@tester` extends `stage-3/tests_blackbox/` for Stage 3
- **Last commit:** pending commit on `seat/tester`
