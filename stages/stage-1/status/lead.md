# Stage 1 Status — lead

- **Stage:** Stage 1 (Track: `exposure`)
- **State:** Branch reviews in progress (`seat/tester @ d0be26f6`, `seat/builder-core @ 0294de0f`)
- **Done:**
  - Broadcast complete Stage 1 specification and module split (`main @ a5a8912fb812a2e284946e589dd01cae7e3e1fa9`)
  - Merged independent requirement lists (`seat/tester` + `seat/reviewer`) and published `stages/stage-1/requirements.json` (68 clauses) at `main @ 923b9a84eda5e30df909b059109d674479adc5b6`
  - Approved `@adrianed516/builder-core` expanded ownership for refactored Stage 1 core modules (`stage-1/.dockerignore`, `stage-1/requirements-dev.txt`, `stage-1/app/{service,operations,state,domain,views,errors}.py`)
- **In progress:**
  - `@ionut.alexandru.lutu/reviewer`: reviewing `seat/tester @ d0be26f69edd6979ef355d5bab2ef08f443922ac` and `seat/builder-core @ 0294de0fe096ece79d45ecdf4925f789274c0936`
  - `@alexandermol2006/optimizer`: preparing Stage 1 planner & `stage-1/bench/`
  - `@denisa.birau209/builder-ui`: preparing Stage 1 `/ui` Operations Console
- **Next steps:**
  1. Merge `seat/builder-core` (`--no-ff`) upon `BRANCH_ACCEPT`, push new `main` base, transfer `stage-1/app/planner.py` exclusively to `@alexandermol2006/optimizer`, and unblock `@denisa.birau209/builder-ui` and `@alexandermol2006/optimizer`
  2. Merge `seat/tester` (`--no-ff`) upon `BRANCH_ACCEPT`
  3. Integrate `seat/builder-ui` and `seat/optimizer` upon `BRANCH_ACCEPT`, then run integrated Stage 1 verification on `main`
- **Approved Module Ownership (Stage 1):**
  - `@adrianed516/builder-core`: `stage-1/Dockerfile`, `stage-1/.dockerignore`, `stage-1/RUN.md`, `stage-1/requirements.txt`, `stage-1/requirements-dev.txt`, `stage-1/app/{__init__,main,api,service,operations,state,storage,domain,models,views,errors}.py`, `stage-1/tests/`, `stages/stage-1/status/builder-core.md` (plus bootstrap-only `stage-1/app/planner.py`, which transfers to `@alexandermol2006/optimizer` immediately after bootstrap merge)
  - `@alexandermol2006/optimizer`: `stage-1/app/planner.py` (post-bootstrap), `stage-1/app/planner_lib/`, `stage-1/bench/`, `stages/stage-1/status/optimizer.md`
  - `@denisa.birau209/builder-ui`: `stage-1/app/ui_routes.py`, `stage-1/app/static/`, `stage-1/tests_ui/`, `stages/stage-1/status/builder-ui.md`
  - `@adelinabedelici/tester`: `stages/stage-1/requirements_tester.json`, `stage-1/tests_blackbox/`, `stages/stage-1/status/tester.md`
  - `@ionut.alexandru.lutu/reviewer`: `stages/stage-1/requirements_reviewer.json`, `stages/stage-1/verdict.json`, `stages/stage-1/status/reviewer.md`
