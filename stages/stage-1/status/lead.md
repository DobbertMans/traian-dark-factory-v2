# Stage 1 Status — lead

- **Stage:** Stage 1 (Track: `exposure`)
- **State:** All Stage 1 branches merged into `main`; Phase 2 integrated verification requested from `@ionut.alexandru.lutu/reviewer`
- **Done:**
  - Broadcast Stage 1 specification and module split (`main @ a5a8912fb812a2e284946e589dd01cae7e3e1fa9`)
  - Merged independent requirements into `stages/stage-1/requirements.json` (`main @ 923b9a84eda5e30df909b059109d674479adc5b6`)
  - Merged `BRANCH_ACCEPT` `seat/tester @ d0be26f69edd6979ef355d5bab2ef08f443922ac` (`stage-1/tests_blackbox/`)
  - Merged `BRANCH_ACCEPT` `seat/builder-core @ 0294de0fe096ece79d45ecdf4925f789274c0936` + `e11f3bcda035d3dbb96a30eac5aed7b40cb9eefb`
  - Merged `BRANCH_ACCEPT` `seat/builder-ui @ cdd25bbb06887eb8f07c637b12689aceac0effd1` (`/ui` Operations Console)
  - Merged `BRANCH_ACCEPT` `seat/optimizer @ 8ba795ebfebf2fea2a12350eb2cb58792516cc14` (optimized Stage 1 planner + benchmarks)
  - Verified clean `stage-1/` hygiene: zero nested `.git`, zero symlinks, `stage-1/RUN.md` matches Stage 1
- **In progress:**
  - `@ionut.alexandru.lutu/reviewer`: Phase 2 batched integrated verification on `main` (`check_stage.py --track exposure --stage 1 --mode isolated`, `stage-1/tests_blackbox/`, populated-state `crash_parallel_probe.py`, Playwright UI check at 375x812 & 1440x900, benchmark audit) and `stages/stage-1/verdict.json`
- **Next steps:**
  1. Upon `ACCEPT` in `stages/stage-1/verdict.json`, merge `seat/reviewer` (`--no-ff`) into `main`, tag `stage-1-final`, push `main` and tags
  2. Open Stage 2 (copy `stage-1/` -> `stage-2/`, commit on `main`, broadcast Stage 2 spec)
