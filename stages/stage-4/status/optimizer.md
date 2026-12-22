# Stage 4 — optimizer

## Done
- Merged `main` at the Stage 4 kickoff (e16f510) into `seat/optimizer` (0b34b89).
- `stage-4/bench/sim.py` plays `world_4` (all four profiles). The Stage 3 planner carried over,
  fed accepted and withdrawn exposures away: 0 violations on seed 100.
- `stage-4/bench/proto.py`, tuning seeds 100-104: trusting a team less when last day's upgrades
  did not show adds about 1.5 points in the `interrupted` profile (mean 73.50 -> 73.85); counting
  by deployment avoids losing in the other profiles. Discounting low severity: about +0.1.

- Round 1, tuning seeds 100-104, default size (starting policy = 0): current-weight greedy
  71.66 mean / 56.72 worst, carried-over planner 73.50 / 60.79, 0 violations. One-factor
  parameter sweep with both ideas on: 73.61 to 74.01, nothing clearly ahead;
  `exploit_percent` 60 and `leftover` 4 to be confirmed on more seeds.

## In progress
- Waiting for builder-core's Stage 4 bootstrap (e529f6c, in review) on `main`. In a scratch
  copy of it (`../s4wt`, outside the repo) `sim.py` runs on the new domain types. Seeds 100-109:
  planner with accepted days weighed 0: 72.54 mean / 59.64 worst; with team trust 0.3 below a
  quarter carried out and low severity at 0.5: 72.91 / 60.34, `interrupted` 71.89 -> 73.19.
  `exploit_percent` 60 and `leftover` 4 showed no consistent gain.

## Next
- Then `planner.py` and `planner_lib/` are mine: move the ideas in, adapt `sim.py` to the
  Stage 4 domain types, held-out seeds, 2-CPU latency, `bench/results.json` (still the Stage 3
  copy).

## Last commit
- See `git log seat/optimizer`.
