# Stage 4 Status ? reviewer

- **Stage:** Stage 4 (Track: `exposure` ? revisions, late scans and accepted risk)
- **State:** Phase 1 branch review for `seat/builder-core @ e529f6c0cf80f50360be6bf3eba9634d8ce15778` complete (**`BRANCH_ACCEPT`**). Standing by for `@lead` merge of `seat/builder-core` and upcoming Phase 1 handoffs from `@tester`, `@builder-ui`, and `@optimizer`.
- **Done:**
  - Extracted 30 independent Stage 4 requirements (`stages/stage-4/requirements_reviewer.json`, `REV-S4-001`?`REV-S4-030`) and reconciled into canonical `stages/stage-4/requirements.json` (45 clauses, `main @ 53df45a` / `ce76ee3`).
  - Completed Phase 1 branch review of `seat/builder-core @ e529f6c0cf80f50360be6bf3eba9634d8ce15778` ? **`BRANCH_ACCEPT`**:
    - **Ownership & hygiene:** 26 files changed vs `origin/main`, strictly within builder-core ownership (including `app/history.py` and `app/records.py`, already recorded by lead in `7b896c9`). Frozen `stage-1/`, `stage-2/`, `stage-3/` diffs empty; non-owned `stage-4/` paths untouched; zero symlinks/submodules; `stage-4/RUN.md` updated cleanly for Stage 4.
    - **Code audit:** Inspected `models.py`, `api.py`, `operations.py`, `domain.py`, `history.py`, `timeline.py`, `state.py`, `records.py`, `service.py`, `storage.py`, `transfer.py`, `views.py`, `planner_lib/starting.py`, and `tests/oracle.py` against all Stage 4 clauses (`REV-S4-001`?`026`, `REQ-S4-*`).
    - **Unit suite:** Full `pytest tests -q` inside fresh Docker image built from `e529f6c0` under `--cpus=2 --memory=3g`: **694 passed, 0 failed**.
    - **Live Docker verification (`--cpus=2 --memory=3g`):**
      - Amendments, withdrawals, `409 withdrawn`, ecosystem-specific amendment range validation (key unconsumed on 422), dynamic `fix_by` (current vs historical `as_of`), and exposure span close/reopen.
      - Late exploits (`since` validation incl. null/bool/bounds, `409 before_publication`), 14-day late scan window (`H-14` -> `200`, `H-15` -> `409 stale_time`, non-scans strict monotonic), interval override & `last_scan_day`, and telescoping double-retroactive bitemporal `(as_of, known)` queries across both late exploit and late scan.
      - Accepted risk (`POST /acceptances` RBAC, `404`/`409 not_exposed`, overlapping max `accepted_until`, `overdue=false` & `risk=0` while preserving `open_exposures` & `exploited_open`, expiry restoration, `POST /plans` non-mutation).
      - Live Stage 3 (`stage3-integrated:289d2563`) ? Stage 4 (`e529f6c0`) export/import: historical `as_of < H` matches Stage 3, `amended_day`/`withdrawn_day` null, exact pre-export `Idempotency-Key` replay without Stage 4 field injection, `scan day < H` returns `409 stale_time`, `known < H` returns `422 validation_failed`, `scan day == H` & `known == H` work cleanly.
      - `docker kill` (SIGKILL) restart + Stage 4?4 export/import roundtrip: byte-identical across 10 current/`as_of`/`as_of+known` endpoints.
      - Offline `--network none` with real `CMD ["python", "-m", "app.main"]`: `/health` 200 and `/dashboard` 200.
- **Next steps:**
  1. Run Phase 1 branch reviews (`BRANCH_ACCEPT`/`REJECT`) for `seat/tester`, `seat/builder-ui`, and `seat/optimizer`.
  2. Run Phase 2 integrated verification on `main` (`check_stage.py --stage 4 --mode isolated`, black-box w/ live Stage 3?4 transfer & SIGKILL, populated + bitemporal `as_of`/`known` parallel probe, Playwright UI audit, optimizer/latency verification) and commit `stages/stage-4/verdict.json`.
