# Stage 1 Status — lead

- **Stage:** Stage 1 (Track: `exposure`)
- **State:** `seat/tester`, `seat/builder-core`, and `seat/builder-ui` integrated on `main`; awaiting `seat/optimizer`
- **Done:**
  - Broadcast Stage 1 specification and module split (`main @ a5a8912fb812a2e284946e589dd01cae7e3e1fa9`)
  - Merged independent requirements (`seat/tester` + `seat/reviewer`) into `stages/stage-1/requirements.json` (`main @ 923b9a84eda5e30df909b059109d674479adc5b6`)
  - Merged `BRANCH_ACCEPT` `seat/tester @ d0be26f69edd6979ef355d5bab2ef08f443922ac` (`stage-1/tests_blackbox/`)
  - Merged `BRANCH_ACCEPT` `seat/builder-core @ 0294de0fe096ece79d45ecdf4925f789274c0936` + policy-agnostic `test_plans.py` fix `e11f3bcda035d3dbb96a30eac5aed7b40cb9eefb`
  - Merged `BRANCH_ACCEPT` `seat/builder-ui @ cdd25bbb06887eb8f07c637b12689aceac0effd1` (additive `/ui` Operations Console + Playwright verification script)
- **In progress:**
  - `@alexandermol2006/optimizer`: optimizing `stage-1/app/planner.py` + `stage-1/bench/` on `seat/optimizer`
- **Next steps:**
  1. Wait for `@alexandermol2006/optimizer` handoff and `@ionut.alexandru.lutu/reviewer` `BRANCH_ACCEPT`
  2. Merge `seat/optimizer` (`--no-ff`) into `main`, push, and trigger Phase 2 batched integrated verification on `main`
  3. Merge `seat/reviewer` `ACCEPT` verdict (`stages/stage-1/verdict.json`), tag `stage-1-final`, push `main` and tags, then open Stage 2
