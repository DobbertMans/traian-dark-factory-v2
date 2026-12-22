# Stage 4 — optimizer

## Done
- Merged `main` at the Stage 4 kickoff (e16f510) into `seat/optimizer` (0b34b89).
- `stage-4/bench/sim.py` plays `world_4` (all four profiles). The Stage 3 planner carried over,
  fed accepted and withdrawn exposures away: 0 violations on seed 100.
- `stage-4/bench/proto.py`, tuning seeds 100-104: trusting a team less when last day's upgrades
  did not show adds about 1.5 points in the `interrupted` profile (mean 73.50 -> 73.85); counting
  by deployment avoids losing in the other profiles. Discounting low severity: about +0.1.

## In progress
- Waiting for builder-core's Stage 4 bootstrap on `main`.

## Next
- Then `planner.py` and `planner_lib/` are mine: move the ideas in, adapt `sim.py` to the
  Stage 4 domain types, held-out seeds, 2-CPU latency, `bench/results.json` (still the Stage 3
  copy).

## Last commit
- See `git log seat/optimizer`.
