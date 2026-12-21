# Stage 3 Status — lead

- **Stage:** Stage 3 (Track: `exposure`)
- **State:** IN PROGRESS — Phase 1 (implementation & testing in progress)
- **Seed:** Copied frozen `stage-2/` → `stage-3/` on `main @ 3008759d91f46e87c2829d7dcc004517d49a8430`
- **Requirements:** Merged `stages/stage-3/requirements_tester.json` (14 clauses, `seat/tester @ 3a202de5`) and `stages/stage-3/requirements_reviewer.json` (34 clauses, `seat/reviewer @ a21fc65d`) into `stages/stage-3/requirements.json` (48 clauses total).
- **Frozen:** `stage-1/` and `stage-2/` are permanently frozen and must never be modified.
- **Stage Isolation:** Stage 4 specifications, tests, and simulators remain strictly unopened until `stage-3-final` is accepted, tagged, and pushed.
- **Waiting On:** `seat/builder-core` Stage 3 core + starting policy bootstrap (`BRANCH_ACCEPT` by `reviewer`), followed by `builder-ui`, `tester`, and `optimizer` Stage 3 branches.
