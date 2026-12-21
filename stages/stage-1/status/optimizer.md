# Stage 1 Status — optimizer

- **State:** `BRANCH_ACCEPT` for `8ba795ebfebf2fea2a12350eb2cb58792516cc14`; waiting for lead to merge it
- **Done:**
  - `stage-1/app/planner.py` + `planner_lib/`: look-ahead index planner, integer arithmetic, §14 fallback
  - `stage-1/bench/`: `bench.py` (screen / held-out), `stress.py`, `http_check.py`, `probe_populated.py`, `results.json`
  - Held-out (seeds 5000–5019, default + largest): mean score 60.22, worst 46.9, 0 violations
  - Code commit measured: `3504cf4771b15b623048a6ad69f44fb2734af0ce`
- **In progress:** nothing
- **Next:** re-run the bench once if another seat lands a late backend change before stage close
- **Latency note:** the reviewer's in-container `stress.py` measured median 118–249 ms, max 401 ms, against 26–56 ms median on this host; still within the 1 s limit, just over the 40% target in the single slowest run of a synthetic worst case
- **Harness files read:** `challenges/exposure/test/world_1.py`, `held.py` only (not the held-quarter key)
- **Note:** `/Users/factory/seats/optimizer/` holds leftovers of an earlier run (`scratch/`, `repo.old.*`). Their contents were not opened or used.
