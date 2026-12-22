# Stage 4 — optimizer

## Done
- Planner: accepted risk weighs nothing while it lasts, low severity counts half, a team whose
  recent plans do not show in its scans is trusted less; less work per exposure in the walk.
- Measured at bfd4a93; `stage-4/bench/results.json` written. Held-out mean 72.76, worst 53.66,
  0 violations (without the two new terms 72.10 / 52.87). Unit tests 694 passed, black-box 34 OK
  (1 skipped), rules fuzz 0 failures, eight quarters over HTTP with the audit 0 violations.
- `populate.py` against a container: slowest plan request 155 ms on 2 CPUs, 642 ms at about a
  quarter of this host's speed.
- Known limit: the far tighter `dense` and `chain` shapes of `bench/stress.py` pass 1 s at a
  quarter speed, as the starting policy alone does.

## In progress
- Handed off to reviewer and lead for `BRANCH_ACCEPT`. No module commits while under review.

## Next
- Fix any rejection in a new commit. If a late backend change lands before the stage closes,
  re-run the benchmark once and refresh `results.json`.

## Last commit
- See `git log seat/optimizer`; planner code last changed at eb6680b.
