# Stage 4 Status — reviewer

- **Stage:** Stage 4 (Track: `exposure` — revisions, late scans and accepted risk)
- **State:** Stage 4 opened (`main @ e16f51020bc2bce280ac201edb49b2578a2ef22e`). Independent Stage 4 requirements extracted (`stages/stage-4/requirements_reviewer.json`: 30 requirements, `REV-S4-001`–`REV-S4-030`) on `seat/reviewer`. Standing by for `@lead` requirements reconciliation and Phase 1 branch handoffs.
- **Done:**
  - Synced `seat/reviewer` with `origin/main @ e16f51020bc2bce280ac201edb49b2578a2ef22e` (`--no-ff`).
  - Extracted 30 independent Stage 4 requirements (`REV-S4-001`–`REV-S4-030`) covering:
    - Stage 1–3 continuity & Stage 4 deployment/isolation (`REV-S4-001`, `REV-S4-002`, `REV-S4-030`).
    - Advisory amendments, withdrawals, `409 withdrawn`, `amended_day`/`withdrawn_day` (`REV-S4-003`–`REV-S4-006`).
    - Late exploits (`since` validation, `409 before_publication`, retroactive `as_of` vs `known`) (`REV-S4-007`–`REV-S4-008`).
    - Moment-ordered Rule 2, contiguous exposure spans & `opened_day`, dynamic day-read `fix_by` (Rule 5), known-now past reads (`REV-S4-009`–`REV-S4-012`).
    - 14-day late scan window, interval effect, and `last_scan_day` (`REV-S4-013`–`REV-S4-014`).
    - Bitemporal `known` query parameter validation, prefix-cutoff semantics ("before first request with `day > known`"), and filter/RBAC/summary parity (`REV-S4-015`–`REV-S4-017`).
    - Accepted risk (`POST /acceptances`, `404`/`409 not_exposed`, `accepted_until`, `overdue=false`, weight `0`, Rule 4 exclusion) (`REV-S4-018`–`REV-S4-020`).
    - Failed upgrades (`REV-S4-021`), Stage 3→4 export/import transfer & `day >= H` / `known >= H` floor (`REV-S4-022`–`REV-S4-024`), SIGKILL/transfer persistence (`REV-S4-025`).
    - Stage 4 starting policy, 2-vCPU performance/concurrency, UI continuity & evolutions, and optimizer verification (`REV-S4-026`–`REV-S4-029`).
- **Next steps:**
  1. Reconcile `requirements_reviewer.json` with `@tester` via `@lead` into canonical `stages/stage-4/requirements.json`.
  2. Run Phase 1 branch reviews (`BRANCH_ACCEPT`/`REJECT`) for `seat/builder-core` (bootstrap), `seat/tester`, `seat/builder-ui`, and `seat/optimizer`.
  3. Run Phase 2 integrated verification on `main` (`check_stage.py --stage 4 --mode isolated`, black-box w/ live Stage 3→4 transfer & SIGKILL, populated + bitemporal `as_of`/`known` parallel probe, Playwright UI audit, optimizer/latency verification) and commit `stages/stage-4/verdict.json`.
