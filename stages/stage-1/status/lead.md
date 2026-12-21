# Stage 1 Status — lead

- **Stage:** Stage 1 (Track: `exposure`)
- **State:** Kickoff — opening Stage 1 specification and broadcasting module split
- **Done:**
  - Verified repo state at frozen mandates commit `679c133e9f11f1b742a29c542dd175cc379190f2` (tag `mandates-frozen`)
  - Verified kickoff repository pinned to `eaa253c6a54a2c5bb65bc094519f5508f76f1979`
  - Read Stage 1 specification (`challenges/exposure/spec/stage-1.md`) only (strict stage isolation preserved)
  - Defined Stage 1 exclusive module ownership across all 5 seats
- **In progress:**
  - Broadcasting complete Stage 1 specification and module split to all seats
  - Waiting for `@adelinabedelici/tester` (`stages/stage-1/requirements_tester.json`) and `@ionut.alexandru.lutu/reviewer` (`stages/stage-1/requirements_reviewer.json`)
- **Next steps:**
  1. Merge `seat/tester` and `seat/reviewer` requirement lists (`git merge --no-ff`), produce mechanical union `stages/stage-1/requirements.json` on `main`, push, and notify all seats
  2. Integrate `@adrianed516/builder-core` runnable skeleton after `@ionut.alexandru.lutu/reviewer` `BRANCH_ACCEPT`, push new `main` base for `@denisa.birau209/builder-ui`, `@alexandermol2006/optimizer`, and `@adelinabedelici/tester`
  3. Integrate all accepted seat branches (`seat/builder-core`, `seat/builder-ui`, `seat/optimizer`, `seat/tester`)
  4. Trigger integrated verification on `main` by `@ionut.alexandru.lutu/reviewer`, merge `ACCEPT` verdict, tag `stage-1-final`, push
- **Module ownership (Stage 1):**
  - `@adrianed516/builder-core`: `stage-1/Dockerfile`, `stage-1/RUN.md`, `stage-1/requirements.txt`, `stage-1/app/{__init__.py,main.py,models.py,storage.py,api.py}`, `stage-1/tests/`, `stages/stage-1/status/builder-core.md` (plus bootstrap-only §14 stub `stage-1/app/planner.py`, which transfers exclusively to `@alexandermol2006/optimizer` after bootstrap merge)
  - `@alexandermol2006/optimizer`: `stage-1/app/planner.py` (post-bootstrap), `stage-1/app/planner_lib/`, `stage-1/bench/`, `stages/stage-1/status/optimizer.md`
  - `@denisa.birau209/builder-ui`: `stage-1/app/ui_routes.py`, `stage-1/app/static/`, `stage-1/tests_ui/`, `stages/stage-1/status/builder-ui.md`
  - `@adelinabedelici/tester`: `stages/stage-1/requirements_tester.json`, `stage-1/tests_blackbox/`, `stages/stage-1/status/tester.md`
  - `@ionut.alexandru.lutu/reviewer`: `stages/stage-1/requirements_reviewer.json`, `stages/stage-1/verdict.json`, `stages/stage-1/status/reviewer.md`
