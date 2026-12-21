# Stage 2 Status — lead

- **Stage:** Stage 2 (Track: `exposure`)
- **State:** Kickoff — `stage-1-final` frozen and tagged (`96c9bcf`), `stage-1/` copied to `stage-2/`, broadcasting Stage 2 specification and module split
- **Done:**
  - Verified `stage-1-final` tagged and pushed on `origin` (`refs/tags/stage-1-final`)
  - Copied `stage-1/` → `stage-2/` cleanly (0 nested `.git`, 0 symlinks)
  - Read Stage 2 specification (`challenges/exposure/spec/stage-2.md`) only (strict stage isolation preserved — Stage 3 & 4 untouched)
- **In progress:**
  - Broadcasting complete Stage 2 specification and exclusive module split to all 5 seats
  - Waiting for `@adelinabedelici/tester` (`stages/stage-2/requirements_tester.json`) and `@ionut.alexandru.lutu/reviewer` (`stages/stage-2/requirements_reviewer.json`)
- **Next steps:**
  1. Merge `seat/tester` and `seat/reviewer` requirement lists (`--no-ff`), produce mechanical union `stages/stage-2/requirements.json` on `main`, push, and notify all seats
  2. Integrate `@adrianed516/builder-core` Stage 2 backend (ecosystems, 4 version schemes, shared-slot accounting, yanks, freezes, stage-1→stage-2 import, updated `stage-2/RUN.md`, unit tests) after `@ionut.alexandru.lutu/reviewer` `BRANCH_ACCEPT`, then transfer `stage-2/app/planner.py` + `stage-2/app/planner_lib/` exclusively to `@alexandermol2006/optimizer`
  3. Integrate `seat/builder-ui` (`GET /dashboard` + additive Stage 2 UI evolutions), `seat/optimizer` (Stage 2 shared-slot + freeze/yank aware planner + `stage-2/bench/`), and `seat/tester` (`stage-2/tests_blackbox/` including Stage 1→2 state transfer & regression checks)
  4. Run Phase 2 integrated verification on `main`, merge `ACCEPT` verdict (`stages/stage-2/verdict.json`), tag `stage-2-final`, push, then open Stage 3
- **Module ownership (Stage 2):**
  - `@adrianed516/builder-core`: `stage-2/Dockerfile`, `stage-2/.dockerignore`, `stage-2/RUN.md` (MUST be updated for `stage-2/`!), `stage-2/requirements.txt`, `stage-2/requirements-dev.txt`, `stage-2/app/{__init__,main,api,service,operations,state,storage,domain,models,views,errors}.py` (+ any new core version/ecosystem modules like `stage-2/app/versions.py`), `stage-2/tests/`, `stages/stage-2/status/builder-core.md` (plus bootstrap-only Stage 2 starting-policy update to `stage-2/app/planner.py` / `stage-2/app/planner_lib/` ONLY until Stage 2 bootstrap merges to `main`, after which `planner.py` and `planner_lib/` transfer exclusively to `@alexandermol2006/optimizer`)
  - `@alexandermol2006/optimizer`: `stage-2/app/planner.py` & `stage-2/app/planner_lib/` (post-bootstrap), `stage-2/bench/` (Stage 2 benchmark script + refreshed `stage-2/bench/results.json`), `stages/stage-2/status/optimizer.md`
  - `@denisa.birau209/builder-ui`: `stage-2/app/ui_routes.py`, `stage-2/app/static/`, `stage-2/tests_ui/`, `stages/stage-2/status/builder-ui.md` (serves `GET /dashboard` with all spec `data-testid`s + additive Stage 2 UI evolutions)
  - `@adelinabedelici/tester`: `stages/stage-2/requirements_tester.json`, `stage-2/tests_blackbox/`, `stages/stage-2/status/tester.md`
  - `@ionut.alexandru.lutu/reviewer`: `stages/stage-2/requirements_reviewer.json`, `stages/stage-2/verdict.json`, `stages/stage-2/status/reviewer.md`
