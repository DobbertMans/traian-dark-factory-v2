# Stage 3 Status — lead

- **Stage:** Stage 3 (Track: `exposure`)
- **State:** IN PROGRESS — Phase 1 (`tester`, `builder-core`, `builder-ui` merged; awaiting `optimizer`)
- **Seed:** Copied frozen `stage-2/` → `stage-3/` on `main @ 3008759d91f46e87c2829d7dcc004517d49a8430`
- **Merged into `main`:**
  - `stages/stage-3/requirements.json` (48 clauses: `tester` 14 + `reviewer` 34; `REV-S3-023` aligned to spec)
  - `seat/tester @ 6a92b45d722da3e949949ffc67f52e2fe51cba40` (Stage 3 black-box suite, 27 tests, `BRANCH_ACCEPT`)
  - `seat/builder-core @ 8da04ab6abbd5faf3c251b386defbc46159d0d5a` (Stage 3 core + starting policy bootstrap + `RUN.md`, 624/624 unit & 27/27 live black-box PASS, `BRANCH_ACCEPT`)
  - `seat/builder-ui @ 0a8dcf3b527fc8dea4444ff6418f06c75b60d1c4` (Stage 3 UI evolutions + `/dashboard` continuity, 6/6 Playwright PASS, `BRANCH_ACCEPT`)
- **Ownership Transfer:** `stage-3/app/planner.py` and `stage-3/app/planner_lib/` are exclusively owned by `optimizer`; `stage-3/app/timeline.py` and `stage-3/app/reachability.py` belong to `builder-core`.
- **Frozen:** `stage-1/` and `stage-2/` are permanently frozen and must never be modified.
- **Stage Isolation:** Stage 4 specifications, tests, and simulators remain strictly unopened until `stage-3-final` is accepted, tagged, and pushed.
- **Waiting On:** `seat/optimizer` Stage 3 planner & `world_3.PROFILES` benchmarks (`BRANCH_ACCEPT` by `reviewer`), then Phase 2 integrated verification on `main`.
