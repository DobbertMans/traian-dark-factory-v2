# Stage 4 Status ? reviewer

- **Stage:** Stage 4 (Track: `exposure` ? revisions, late scans and accepted risk)
- **State:** Phase 1 branch reviews complete for `seat/builder-core @ e529f6c0` (**`BRANCH_ACCEPT`**, merged on `main @ c15ea5d6`) and `seat/builder-ui @ ce512d2a` (**`BRANCH_ACCEPT`**). Standing by for `@lead` merge of `seat/builder-ui` and upcoming Phase 1 handoffs from `@tester` and `@optimizer`.
- **Done:**
  - Extracted 30 independent Stage 4 requirements (`stages/stage-4/requirements_reviewer.json`, `REV-S4-001`?`REV-S4-030`) and reconciled into canonical `stages/stage-4/requirements.json` (45 clauses, `main @ 53df45a` / `ce76ee3`).
  - Phase 1 review `seat/builder-core @ e529f6c0cf80f50360be6bf3eba9634d8ce15778` ? **`BRANCH_ACCEPT`** (merged to `main @ 6c1f7e51`):
    - Ownership/hygiene PASS (26 files, frozen `stage-1/2/3` untouched, `RUN.md` updated); 694/694 pytest PASS; live Docker Stage 4 + Stage 3?4 transfer + SIGKILL + `--network none` all PASS.
  - Phase 1 review `seat/builder-ui @ ce512d2a09978c3550dcedc95d8bcc297e654180` ? **`BRANCH_ACCEPT`**:
    - **Ownership, isolation & security:** 17 files changed vs `origin/main @ 6c1f7e51`, strictly within `builder-ui` ownership (`stage-4/app/static/`, `stage-4/tests_ui/`, `stages/stage-4/status/builder-ui.md`). Frozen `stage-1/2/3` diffs empty; zero symlinks/submodules; zero unsafe DOM sinks (`innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval`, `new Function`); zero external/remote URLs.
    - **Code audit:** Inspected all changed CSS/HTML/JS modules (`api.js`, `connect.js`, `domain.js`, `main.js`, `index.html`, `dashboard.js`, `exposures.js`, `history.js`, `advisories.js`, `deployments.js`, `accept.js`, `revise.js`, `seed.py`, `verify_ui.py`). Stage 4 additions (amend/withdraw/flag `since`, `amended_day`/`withdrawn_day`, `POST /acceptances` & `accepted_until` badges + weight-0 formula, `known` + `as_of` in exposure browser & history comparison) are clean and preserve Stage 2 contract testids.
    - **Playwright verification (fresh Docker image from `ce512d2a`, `--cpus=2 --memory=3g`):**
      - `stage-4/tests_ui/verify_ui.py`: 6/6 PASS (`mobile`/`tablet`/`desktop` ? `light`/`dark`, 0 console errors, 0 failed requests, 0px overflow).
      - Independent reviewer Playwright Stage 2+4 contract check (`375x812` & `1440x900`, `light` & `dark`): pre-open 0 fetch calls / 0 rows / 0 external requests / 0px overflow; invalid token displays `dashboard-error`; valid ops token on 60-exposure fleet (with accepted `d00`/`ADV-1`) renders exact plain-integer summary metrics (`60`/`0`/`0`/`14160`/`2`), enforces 50-row cap, displays `accepted to day 10`, 0 console/page/external errors, 0px overflow.
    - **Offline `--network none`:** `/health`, `/dashboard`, and static assets (incl. `accept.js`, `revise.js`) all return `200`.
- **Next steps:**
  1. Run Phase 1 branch reviews (`BRANCH_ACCEPT`/`REJECT`) for `seat/tester` and `seat/optimizer`.
  2. Run Phase 2 integrated verification on `main` (`check_stage.py --stage 4 --mode isolated`, black-box w/ live Stage 3?4 transfer & SIGKILL, populated + bitemporal `as_of`/`known` parallel probe, Playwright UI audit, optimizer/latency verification) and commit `stages/stage-4/verdict.json`.
