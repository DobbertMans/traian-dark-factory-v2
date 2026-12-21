# Stage 3 Status — reviewer

- **Stage:** Stage 3 (Track: `exposure`)
- **State:** Independent requirements extracted (`stages/stage-3/requirements_reviewer.json`); awaiting `@luca.tilea2206/lead` union into `stages/stage-3/requirements.json` and seat branch handoffs for Phase 1 reviews.
- **Done:**
  - Synced `seat/reviewer` with `origin/main @ 3008759d91f46e87c2829d7dcc004517d49a8430` via `--no-ff` merge.
  - Extracted 34 independent Stage 3 requirements (`REV-S3-001` through `REV-S3-034`) into `stages/stage-3/requirements_reviewer.json` covering:
    - Stage 1+2 continuity, `stage-3/` container/`RUN.md` hygiene, and frozen `stage-1/` + `stage-2/` (`REV-S3-001`–`REV-S3-002`)
    - Release `requires` syntax, 0..10 limit, same-ecosystem scoping, no self-requirement or duplicates, §3 range validation in ecosystem order, forward declarations, response `requires: []`, and deployment satisfaction ("holds") (`REV-S3-003`–`REV-S3-009`)
    - Top-level packages and exposure `via` reachability, sorting, deduplication, diamond DAGs, cycles (`[]`), and ecosystem isolation (`REV-S3-010`–`REV-S3-013`)
    - Plans Rule 3 simultaneous co-upgrade requirements (both outgoing of upgraded packages and incoming on upgraded packages), unexposed helper upgrades, uninvolved pre-existing broken requirements, shared-slot/yank/freeze/window compatibility, and replaced Rule 4 single-deployment co-upgrade saturation (`REV-S3-014`–`REV-S3-018`)
    - Reading the past (`as_of` on `/exposures`, `/summary`, `/deployments/{deployment_id}`): bounds `0..highest_day`, validation order after `limit`/`after`, end-of-day snapshot fidelity, day-D `via`/`version`/`exploited`/`overdue`/criticality/windows/`last_scan_day`, query filters + RBAC, and persistence across SIGKILL + Stage-3 export/import (`REV-S3-019`–`REV-S3-026`)
    - Stage-2 → Stage-3 `POST /_test/import` (`requires: []`, ecosystem preservation, exact §12 pre-export replay, and `as_of >= imported_highest_day` floor) (`REV-S3-027`–`REV-S3-029`)
    - Stage 3 starting policy, max-volume concurrency/memory bounds, `/dashboard` Stage 2 continuity + Stage 3 UI checks, multi-profile `world_3.PROFILES` optimizer verification, and Stage 3 isolated harness + Stage 4 isolation (`REV-S3-030`–`REV-S3-034`)
- **Next steps:**
  1. Phase 1 branch reviews (`BRANCH_ACCEPT` / `REJECT`) for `seat/builder-core`, `seat/tester`, `seat/builder-ui`, and `seat/optimizer`.
  2. Phase 2 integrated verification on `main`: `mandates/tools/check_stage.py --track exposure --stage 3 --mode isolated`, full `stage-3/tests_blackbox/` (with live `--stage2-url` transfer + SIGKILL restart), populated multi-ecosystem + `as_of` `crash_parallel_probe.py`, Playwright `/dashboard` + Stage 3 UI audit (`375x812` & `1440x900`, `--network none`), artifact/benchmark hygiene, and `stages/stage-3/verdict.json`.
