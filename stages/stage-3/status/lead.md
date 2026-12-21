# Stage 3 Status — lead

- **Stage:** Stage 3 (Track: `exposure`)
- **State:** IN PROGRESS — Phase 1
- **Seed:** Copied frozen `stage-2/` → `stage-3/` on `main @ 3008759d91f46e87c2829d7dcc004517d49a8430`
- **Merged into `main`:**
  - `stages/stage-3/requirements.json` (48 clauses: `tester` 14 + `reviewer` 34)
  - `seat/tester @ 6a92b45d722da3e949949ffc67f52e2fe51cba40` (Stage 3 black-box suite, 27 tests, `BRANCH_ACCEPT`)
- **Frozen:** `stage-1/` and `stage-2/` are permanently frozen and must never be modified.
- **Stage Isolation:** Stage 4 specifications, tests, and simulators remain strictly unopened until `stage-3-final` is accepted, tagged, and pushed.
- **Waiting On:** `seat/builder-core` Stage 3 core + starting policy bootstrap (`BRANCH_ACCEPT` by `reviewer`), followed by `builder-ui` and `optimizer` Stage 3 branches.
