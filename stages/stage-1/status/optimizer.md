# Stage 1 Status — optimizer

- **State:** in progress (Round 1 screening; waiting for spec part 6 (§§12–14) and builder-core's skeleton)
- **Done:**
  - `stage-1/app/planner_lib/` (candidate generation that fills the plan per rules 3–4; index and rolling-week selectors)
  - `stage-1/bench/` (`sim.py` plays `world_1` without HTTP; `bench.py` runs seeds in parallel, about 10 s per screen)
  - Proposed the `plan_day` state contract to builder-core in the room
- **Early screen (tuning seeds 100–109, default profile, against a current-weight greedy):**
  index with horizon 7, alpha 0.15–0.3, exploit 0.2: about +5.7% mean loss reduction, no violations;
  rolling-week and strong prevention are much worse
- **Harness files read:** `challenges/exposure/test/world_1.py`, `held.py` only (not the held-quarter key)
- **Next:** add the §14 starting policy as the scoring baseline; refine; held-out seeds 5000–5019; wire `stage-1/app/planner.py` after bootstrap merges
- **Note:** `/Users/factory/seats/optimizer/` holds leftovers of an earlier run (`scratch/`, `repo.old.*`). Their contents were not opened or used.
