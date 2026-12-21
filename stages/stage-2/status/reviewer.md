# Stage 2 Status — reviewer

- **Stage:** Stage 2 (Track: `exposure`)
- **State:** Independent requirements extracted (`stages/stage-2/requirements_reviewer.json`); awaiting `@luca.tilea2206/lead` union into `stages/stage-2/requirements.json` and branch handoffs for Phase 1 reviews.
- **Done:**
  - Synced `seat/reviewer` with `origin/main @ 880ab7d6c2ff0dfea9745f174db8075fb51af2e9` via `--no-ff` merge.
  - Extracted 34 independent Stage 2 requirements (`REV-S2-001` through `REV-S2-034`) into `stages/stage-2/requirements_reviewer.json` covering:
    - Stage 1 continuity & `stage-2/` container/RUN.md hygiene (`REV-S2-001`–`REV-S2-002`)
    - Ecosystems (`plain`, `wren`, `heron`, `crane`), `(ecosystem, package)` identity, defaults, response fields, `(ecosystem, package)` sorting, `GET /exposures?ecosystem=` (`REV-S2-003`–`REV-S2-007`)
    - Version length <= 64, equivalence semantics, text preservation, number definition, and all 4 version schemes (`plain`, `wren`, `heron`, `crane`) (`REV-S2-008`–`REV-S2-018`)
    - Shared-slot plan accounting and updated Rules 3–4 (`REV-S2-019`–`REV-S2-021`)
    - `POST /yanks` contract, conflicts, idempotency, and plan/scan semantics (`REV-S2-022`–`REV-S2-024`)
    - `POST /freezes` contract, visibility, inclusive intervals, and plan blocking (`REV-S2-025`–`REV-S2-026`)
    - Restart persistence & Stage-1 → Stage-2 `POST /_test/import` backward compatibility with exact §12 replay (`REV-S2-027`–`REV-S2-028`)
    - `GET /dashboard` self-containment, pre-open hiding, error handling, plain-integer summary fields, `exposures-ecosystem` filter, 50-row cap, refresh preservation, and exact row `data-testid`s (`REV-S2-029`–`REV-S2-033`)
    - Stage 2 starting policy & optimizer verification criteria (`REV-S2-034`)
- **Next steps:**
  1. Phase 1 branch reviews (`BRANCH_ACCEPT` / `REJECT`) for `seat/tester`, `seat/builder-core`, `seat/builder-ui`, and `seat/optimizer`.
  2. Phase 2 integrated verification on `main`: `mandates/tools/check_stage.py --stage 2 --mode isolated`, full `stage-2/tests_blackbox/` + Stage-1→Stage-2 export/import test, populated crash/parallel probe, Playwright `/dashboard` + `/ui` checks (375x812 & 1440x900, offline `--network none`, pre-open/error/filter/refresh/50-row checks), and `stages/stage-2/verdict.json`.
