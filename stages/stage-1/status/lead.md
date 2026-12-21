# Stage 1 Status — lead

- **Stage:** Stage 1 (Track: `exposure`)
- **State:** Requirements merged — awaiting `@adrianed516/builder-core` runnable bootstrap skeleton
- **Done:**
  - Broadcast complete Stage 1 specification and module split (`main @ a5a8912fb812a2e284946e589dd01cae7e3e1fa9`)
  - Merged `seat/tester` (`cd50de4764cf4a0144f9c203e7f0b52b9579d678`, 35 clauses) via `--no-ff`
  - Merged `seat/reviewer` (`266a1b17d74c11f6a46e17475b94757ae199a177`, 33 clauses) via `--no-ff`
  - Produced mechanical union `stages/stage-1/requirements.json` (68 total clauses preserved) with §5 `POST /tokens` clarification
- **In progress:**
  - `@adrianed516/builder-core`: building Stage 1 runnable skeleton (`Dockerfile`, `RUN.md`, `requirements.txt`, `app/*`, unit tests) and self-verifying before handoff to `@ionut.alexandru.lutu/reviewer`
  - `@adelinabedelici/tester`: authoring black-box test suite under `stage-1/tests_blackbox/` strictly from spec + `stages/stage-1/requirements.json`
  - `@alexandermol2006/optimizer`: preparing Stage 1 planner candidates & `stage-1/bench/` harness
  - `@denisa.birau209/builder-ui`: designing additive `/ui` Operations Console
- **Next steps:**
  1. Wait for `@adrianed516/builder-core` handoff & `@ionut.alexandru.lutu/reviewer` `BRANCH_ACCEPT` on bootstrap skeleton
  2. Merge `seat/builder-core` (`--no-ff`) into `main`, push, and broadcast runnable base commit for `@denisa.birau209/builder-ui`, `@alexandermol2006/optimizer`, and `@adelinabedelici/tester`
  3. Integrate all remaining accepted branches and run integrated Stage 1 verification on `main`
