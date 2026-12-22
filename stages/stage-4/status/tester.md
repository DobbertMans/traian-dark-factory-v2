# Stage 4 Status — tester

- **Stage:** Stage 4 (Track: `exposure`) — Revisions, late scans and accepted risk
- **Branch:** `seat/tester` (synced with `main @ e16f510` via `git merge --no-ff`)
- **State:** Phase 1 independent requirements extraction (`stages/stage-4/requirements_tester.json`) complete; pending review/merge into `stages/stage-4/requirements.json`
- **Done:**
  - Merged `origin/main` (`e16f510` — Stage 4 kickoff) into `seat/tester` via `git merge --no-ff`
  - Extracted 15 Stage 4 requirement clauses (plus Stage 1–3 continuity) into `stages/stage-4/requirements_tester.json` covering amendments, withdrawals, late `since` exploits, moment-ordered exposure timeline and dynamic `fix_by`, 14-day late scans, `known` knowledge-cutoff reads, `POST /acceptances` and `accepted_until` / Rule 4 / weight suppression, failed upgrades, Stage 3->4 transfer floor/replay, starting policy, and `/dashboard` continuity
- **In progress:**
  - Handing off `stages/stage-4/requirements_tester.json` to `@reviewer` and `@lead`
- **Next:**
  - After `@lead` merges `stages/stage-4/requirements.json` and `builder-core` Stage 4 bootstrap lands on `main`, expand `stage-4/tests_blackbox/` for all Stage 4 clauses, Stage 1–3 regression, live Stage 3->4 export/import, concurrency, SIGKILL persistence, and `/dashboard`
- **Last commit:** pending commit on `seat/tester`
