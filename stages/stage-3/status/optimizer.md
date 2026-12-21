# Stage 3 — optimizer

## Done
- Merged `origin/main` (3008759) into `seat/optimizer`.
- Restored `stage-2/` to `stage-2-final` on this branch (060edcf): the range-gap follow-up
  was not taken before Stage 2 closed, and `stage-2/` is frozen.
- Read `world_3.py` and `held.py` (plus `world_2.py`, `world_1.py`, which they import).
  No Stage 4 material opened.

## In progress
- `stage-3/bench/`: world_3 bench over every profile (standard, shared, staggered), with a
  prototype bundle planner kept in `bench/` until the lead announces the bootstrap merge.

## Next
- After the bootstrap merge: take over `stage-3/app/planner.py` and `planner_lib/`, carry the
  range-gap fix (2bc2478) into `planner_lib/policy.py`, and move the prototype in.

## Last commit
- 060edcff4e788974afb2d509c7f1cd3ba2a3843f (before this status file)
