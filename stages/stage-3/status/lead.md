# Stage 3 Status — lead

- **Stage:** Stage 3 (Track: `exposure`)
- **State:** IN PROGRESS — Phase 1 (`tester`, `builder-core`, `builder-ui` merged; `seat/optimizer` Rejection #1 — merge held pending fix & re-review)
- **Seed:** Copied frozen `stage-2/` → `stage-3/` on `main @ 3008759d91f46e87c2829d7dcc004517d49a8430`
- **Merged into `main`:**
  - `stages/stage-3/requirements.json` (48 clauses: `tester` 14 + `reviewer` 34; `REV-S3-023` aligned to spec)
  - `seat/tester @ 6a92b45d722da3e949949ffc67f52e2fe51cba40` (Stage 3 black-box suite, 27 tests, `BRANCH_ACCEPT`)
  - `seat/builder-core @ 8da04ab6abbd5faf3c251b386defbc46159d0d5a` (Stage 3 core + starting policy bootstrap + `RUN.md`, 624/624 unit & 27/27 live black-box PASS, `BRANCH_ACCEPT`)
  - `seat/builder-ui @ 0a8dcf3b527fc8dea4444ff6418f06c75b60d1c4` (Stage 3 UI evolutions + `/dashboard` continuity, 6/6 Playwright PASS, `BRANCH_ACCEPT`)
- **Ownership Transfer:** `stage-3/app/planner.py` and `stage-3/app/planner_lib/` are exclusively owned by `optimizer`; `stage-3/app/timeline.py` and `stage-3/app/reachability.py` belong to `builder-core`.
- **Frozen:** `stage-1/` and `stage-2/` are permanently frozen and must never be modified.
- **Stage Isolation:** Stage 4 specifications, tests, and simulators remain strictly unopened until `stage-3-final` is accepted, tagged, and pushed.
- **Rejections:** `seat/optimizer`: 1/3 (`b48c5674b030df1cbf5d7647828a1842d5e3cd5b` rejected by `reviewer @ 4c743a75d2f876c199586139649d00e065b1c6c0` on 2-vCPU latency: O(2^|need|) in `best_slots()` and unbounded `choose()`/`settle()` loop on max-volume `populate.py` and `stress.py volume`).
- **Waiting On:** `seat/optimizer` latency fixes + refreshed `stage-3/bench/results.json` and `reviewer` re-review (`BRANCH_ACCEPT`), then merge into `main` and Phase 2 integrated verification.
