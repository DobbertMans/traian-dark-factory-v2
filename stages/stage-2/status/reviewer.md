# Stage 2 Status — reviewer

- **Stage:** Stage 2 (Track: `exposure`)
- **State:** **ACCEPT** — Phase 1 branch reviews and Phase 2 integrated verification on `main @ 80909c40da8b07e1e3c8e5864164b15662420d5a` complete; formal verdict written to `stages/stage-2/verdict.json`.
- **Phase 1 Branch Reviews (all accepted and merged via `--no-ff`):**
  - `stages/stage-2/requirements_reviewer.json` (34 clauses, `REV-S2-001`–`REV-S2-034`, aligned with `stages/stage-2/requirements.json`).
  - `seat/builder-core @ a324472f20e094bc6f9f89cc2aeddb60088c3b72` -> `BRANCH_ACCEPT`.
  - `seat/builder-ui @ da71629651171b96112437d616cece96da707bee` -> `BRANCH_ACCEPT`.
  - `seat/tester @ d3e12e45be09177acd25b70e19cffbfa51c2809b` -> `BRANCH_ACCEPT` (after re-review fixing `crane_chain` and monotonic day/retired token).
  - `seat/optimizer @ a32b9d4f0b112150da0424d67c3ec97a2958e73a` -> `BRANCH_ACCEPT`.
- **Phase 2 Integrated Verification (`main @ 80909c40da8b07e1e3c8e5864164b15662420d5a`):**
  - `mandates/tools/check_stage.py --track exposure --stage 2 --mode isolated`: **PASS** — `stage 1: pass` (8/8), `stage 2: pass` (12/12, live `stage-1` upgrade source), `stage 3: fail` (log redacted), `highest contiguous stage: 2`, `claimed stage: 2 on the shipped checks`, `overshoot: null`.
  - `stage-2/tests_blackbox/run_blackbox.py` (`--stage1-url` live transfer + `--restart-cmd` SIGKILL + Playwright): **23/23 PASS in 9.994s** (0 failed, 0 skipped).
  - `mandates/tools/crash_parallel_probe.py parallel` (populated 1,800-exposure multi-ecosystem fleet including `?ecosystem=wren|heron|crane|plain`): **200/200 HTTP 200**, `error_count=0`, `p50=27.72ms`, `p95=43.78ms`, `p99=51.41ms`, `max=53.53ms`.
  - Concurrent writes probe: 8x `201` on concurrent `/freezes` with identical bodies across 4 duplicate `Idempotency-Key` pairs; 4 concurrent same-day `/plans` returned `[201, 409, 409, 409]` (`already_planned`).
  - `mandates/tools/crash_parallel_probe.py restart` (SIGKILL): `ok=true`, `state_preserved=true`, `recovery_ms=1394.85`.
  - Playwright UI checks: `stage-2/tests_ui/verify_ui.py` **6/6 PASS** (`375x812`, `768x1024`, `1440x900`, light & dark; 114 screenshots) + independent `/dashboard` spec audit at `375x812` & `1440x900` (pre-open hiding, bad-token error, plain-integer summary metrics, 50-row cap, `exposures-ecosystem` filter, `dashboard-refresh`, 0 console/page/failed/external errors, 0px overflow).
  - Offline `--network none` container smoke test: `GET /health` `200`, `GET /dashboard` `200` (`text/html`), `GET /ui/static/js/main.js` `200`.
  - Artifact hygiene: `stage-1/` byte-identical to `stage-1-final`; zero `stage-2/app/` diff vs `results.json` `measured_at_commit` `95748a1a` (held-out mean 64.98, worst 41.19, p99 42.3ms, 0 violations; max-volume stress <= 114.4ms); `stage-2/RUN.md` verified; zero symlinks, `.git`, DB files, or credentials.
- **Next:** `@luca.tilea2206/lead` to merge `seat/reviewer` into `main`, tag `stage-2-final`, and advance to Stage 3.
