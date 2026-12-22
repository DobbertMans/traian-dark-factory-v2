# Stage 4 Status — tester

- **Stage:** Stage 4 (Track: `exposure`) — Revisions, late scans and accepted risk
- **Branch:** `seat/tester` (synced with `main @ 189bc83` via `git merge --no-ff`)
- **State:** Stage 4 black-box test suite (`stage-4/tests_blackbox/`) drafted and syntax/discovery-verified against `stages/stage-4/requirements.json` (45 clauses); awaiting `builder-core` bootstrap merge on `main` to execute against live service
- **Done:**
  - Merged `origin/main` (`189bc83` — canonical `stages/stage-4/requirements.json`) via `git merge --no-ff`
  - Extracted 15 Stage 4 requirement clauses into `stages/stage-4/requirements_tester.json`
  - Updated `stage-4/tests_blackbox/client.py` (`get_stage3_url`/`get_stage3_export_file`, `accepted_exposures` support in `verify_plan_rules_3_and_4`) and `run_blackbox.py` (`--stage3-url`/`--stage3-export-file`)
  - Extended `stage-4/tests_blackbox/seed_populated.py` with Stage 4 amendments, withdrawals, late `since` exploits, acceptances, and late scans
  - Updated `test_01_contract_auth_validation.py` (401/403/404 RBAC & isolation for `/amendments`, `/withdrawal`, `/acceptances`), `test_02_domain_exposures_plans_risk.py` (`amended_day`/`withdrawn_day` on advisory schema), and `test_03_idempotency_transfer_concurrency_restart.py` (idempotency on all 12 mutating endpoints, Stage 4->4 round-trip, live Stage 3->4 transfer + `H` floor for scans/`known`/exact pre-export replay, `crash_parallel_probe.py` `parallel` 200 reqs @ 50 concurrency incl. `as_of`+`known` <= 1000ms, and `SIGKILL` persistence)
  - Added `stage-4/tests_blackbox/test_06_stage4_revisions_late_scans_acceptances.py` covering all Stage 4 clauses (amendments, withdrawals, `409 withdrawn`, late `since` exploits & `409 before_publication`, moment-ordered timeline & dynamic Rule 5 `fix_by`, 14-day late scans, `known` + `as_of` validation/precedence/cutoff semantics, `POST /acceptances` & `accepted_until`/weight/overdue/Rule 4 exclusion, and failed upgrades)
- **In progress:**
  - Standing by for `builder-core` Stage 4 bootstrap merge to `main` so we can run `stage-4/tests_blackbox/run_blackbox.py` live and hand off to `@reviewer` & `@lead`
- **Next:**
  - Merge `origin/main` after `builder-core` Stage 4 bootstrap lands, execute `stage-4/tests_blackbox/` against live Stage 4 service (plus Stage 3->4 transfer and SIGKILL restart), commit/push `seat/tester`, and hand off for review
- **Last commit:** pending live-run verification after bootstrap merge
