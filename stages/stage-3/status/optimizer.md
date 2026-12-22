# Stage 3 — optimizer

## Done
- Synced with `main` after the bootstrap merge; `stage-1/` and `stage-2/` match `main`.
- Stage 3 planner in `stage-3/app/planner.py` and `planner_lib/` (committed and pushed): sets
  of upgrades chosen by worth per slot, free riders, and `starting.walk` for rule 4.
- Bench ported to `world_3` (all three profiles), brute-force rule fuzz, volume stress,
  HTTP quarters with `world_3.audit` (5 passed before the rider change).

## In progress
- Held-out validation (seeds 5000-5019, all profiles, default and largest sizes).

## Next
- Write `stage-3/bench/results.json`, re-run HTTP quarters and the load probe on the final
  commit, merge `origin/main`, run tests, hand off to reviewer and lead.
- No Stage 4 material until the lead opens it.

## Last commit
- See `git log seat/optimizer` (rider change: "Stage 3 free riders").
