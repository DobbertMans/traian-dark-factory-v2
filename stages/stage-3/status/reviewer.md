# Stage 3 Status — reviewer

- **Stage:** Stage 3 (Track: `exposure`)
- **State:** Phase 1 branch reviews in progress (`seat/tester`, `seat/builder-core`, `seat/builder-ui` accepted & merged on `main @ 853c3641`; `seat/optimizer @ b48c5674` **REJECTED** on §2 / `REV-S3-031` / `REV-S3-033` latency violations under 2 vCPU / 3 GiB).
- **Done:**
  - Extracted 34 independent Stage 3 requirements (`REV-S3-001`–`REV-S3-034`), aligned `REV-S3-023`, merged into `main @ 8702eb26`.
  - Phase 1 `BRANCH_ACCEPT` issued for `seat/tester @ 6a92b45d`, `seat/builder-core @ 8da04ab6`, and `seat/builder-ui @ 0a8dcf3b`.
  - Synced `seat/reviewer` with `origin/main @ 853c3641266e2042b0d0381537ad160db866af28` (`--no-ff`).
  - Audited `seat/optimizer @ b48c5674b030df1cbf5d7647828a1842d5e3cd5b` (Phase 1):
    - Ownership, hygiene, Stage 1/2 immutability, Rule 3/4 logic, `stress.py fuzz 5000` (0 failures), and held-out spot check (`bench.py held start bundle --seeds 2`: mean 79.04, worst 69.69, 0 violations) all passed.
    - **REJECT** due to blocking latency violations (`REV-S3-031`, `REV-S3-033`, Stage 1 §2 1 s timeout):
      1. `best_slots()` (`stage-3/app/planner_lib/policy.py:113-119`) enumerates all $2^{|\text{need}|} - 2$ subsets: single-ecosystem dependency chain on 1 deployment (`slots=30`, within §2 30 pkg/deployment limit) takes `1,723 ms` at `n=20`, `7,425 ms` at `n=22`, and $2^{30}$ at `n=30` (vs `starting_plan` `0.88 ms` at `n=30`).
      2. Max-volume `stage-3/tests/populate.py` in `--cpus=2 --memory=3g` Docker container: live HTTP `POST /plans` max hit `7,574 ms`; in-process 180-plan profile had **66/180 plans > 1,000 ms** (`p50=916.0 ms`, `p99=1,325.0 ms`, `max=1,349.7 ms`, with `best_slots` alone taking `543–609 ms` at `max_need=12`, vs `starting_plan` `177–313 ms`).
      3. `stress.py volume` in `--cpus=2 --memory=3g`: `mild_slots1000` `1,465–1,488 ms` (`choose=1,291 ms` because `Params.seconds=0.55` is not checked inside the `while len(taken) < slots` / `settle` loop), `dense` `2,561–2,797 ms`, `chain` `1,950–2,614 ms`.
- **Next steps:**
  1. Re-review `seat/optimizer` after fix for `best_slots()` subset enumeration and 2-vCPU max-volume latency budget.
  2. Phase 2 integrated verification on `main` once `seat/optimizer` is accepted and merged: `mandates/tools/check_stage.py --track exposure --stage 3 --mode isolated`, full `stage-3/tests_blackbox/` (with live Stage 2→3 transfer + SIGKILL restart), populated multi-ecosystem + `as_of` `crash_parallel_probe.py`, Playwright `/dashboard` + Stage 3 UI audit (`375x812` & `1440x900`, `--network none`), benchmark/artifact hygiene, and `stages/stage-3/verdict.json`.
