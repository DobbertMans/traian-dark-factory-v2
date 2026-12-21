# Stage 2 Status — tester

- **Stage:** Stage 2 (Track: `exposure`)
- **Branch:** `seat/tester` (synced with `main @ 885b794b78c17d5b71810901b22844660bbf6e3e` via `git merge --no-ff`)
- **State:** Stage 2 black-box test suite (`stage-2/tests_blackbox/`) authored, self-audited against `stages/stage-2/requirements.json` (55 clauses), and ready for branch review
- **Done:**
  - Merged `origin/main` (`885b794b78c17d5b71810901b22844660bbf6e3e`) containing consolidated `stages/stage-2/requirements.json` (55 clauses, including `REV-S2-018`/`022`/`025` spec alignments) via `git merge --no-ff`
  - Fixed `crane_chain` in `test_04_stage2_ecosystems_yanks_freezes_dashboard.py` to `1.0~ < 1.0~rc1` and verified all pairwise comparisons for `wren_chain`, `heron_chain`, and `crane_chain` in `client.py`
  - Updated `stage-2/tests_blackbox/client.py` with exact spec-compliant version comparators and equivalence keys for `plain`, `wren`, `heron`, and `crane` (including Stage 2 `wren` numeric > alphanumeric pre-release precedence, `heron` epoch/padded-release/suffix order, `crane` alternating run order, and 64-char limit)
  - Updated `stage-2/tests_blackbox/run_blackbox.py` (added optional `--stage1-url` and `--stage1-export-file` flags alongside `--base-url` and `--restart-cmd`)
  - Updated `stage-2/tests_blackbox/seed_populated.py` to populate multi-ecosystem state across `plain`, `wren`, `heron`, and `crane` plus yanks, freezes, advisories, exploitations, scans, and plans
  - Updated `test_01_contract_auth_validation.py`, `test_02_domain_exposures_plans_risk.py`, and `test_03_idempotency_transfer_concurrency_restart.py` for Stage 2 contracts (all 9 mutating endpoints for §12 idempotency, `ecosystem` fields, Stage-1→Stage-2 import & exact pre-export replay, `crash_parallel_probe.py` populated `parallel` with `max-ms 1000` / `p99-ms 1000` and `restart` SIGKILL persistence including yanks & freezes)
  - Added `test_04_stage2_ecosystems_yanks_freezes_dashboard.py` covering ecosystem isolation/ordering/filtering, all 4 version schemes/equivalence/raw-text preservation, `POST /yanks`, `POST /freezes`, shared-slot plans (Rules 3 & 4), and `GET /dashboard` auth-free local assets & optional live Playwright DOM verification
  - Self-audited every assertion against Stage 1 & Stage 2 specs and `stages/stage-2/requirements.json` (corrected `wren` numeric > alphanumeric chain order and non-prescriptive `<select>` option ordering)
- **In progress:**
  - Branch review by `@reviewer` on `seat/tester` (awaiting Stage 2 runnable service to execute live suite)
- **Next:**
  - `@reviewer` review `seat/tester` against `stages/stage-2/requirements.json`; once Stage 2 runnable service is up, run `python3 stage-2/tests_blackbox/run_blackbox.py --base-url <URL> --restart-cmd <CMD> -v` (and optionally `--stage1-url <STAGE1_URL>` for live Stage-1→Stage-2 transfer)
- **Last commit:** pending commit on `seat/tester`
