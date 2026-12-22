# Stage 3 — optimizer

## Done
- Synced with `main` after the bootstrap merge; `stage-1/` and `stage-2/` match `main`.
- Planner in `stage-3/app/planner.py` and `planner_lib/`: sets of upgrades chosen by worth per
  slot, free riders, and `starting.walk` for rule 4. The Stage 2 range-gap case cannot arise:
  closing releases are listed directly, never taken as a minimum over a possibly empty set.
- Bench over every `world_3` profile; `stage-3/bench/results.json` measured at 776e410.
  Held-out mean 77.14, worst 59.37, 0 violations.

## In progress
- Handed off to reviewer and lead for `BRANCH_ACCEPT`. No module commits while under review.

## Next
- Fix any rejection in a new commit. If a late backend change lands before the stage closes,
  re-run the benchmark once and refresh `results.json`.
- No Stage 4 material until the lead opens it.

## Last commit
- See `git log seat/optimizer`; planner code last changed at 776e410.
