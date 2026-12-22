# Stage 4 — optimizer

## Done
- Planner: accepted risk weighs nothing while it lasts, low severity counts half, a team whose
  recent plans do not show in its scans is trusted less; less work per exposure in the walk
  (eb6680b, merged with `main` at bfd4a93). `bench/` plays `world_4` with the Stage 4 types.
- Held-out on 4aa029a: mean 72.76, worst 53.66, 0 violations (without the new terms 72.10 /
  52.87). Unit tests 694 passed, black-box 34 OK (1 skipped), rules fuzz 0 failures, eight
  quarters over HTTP with the harness audit 0 violations.
- `populate.py` against a container: slowest plan request 157 ms on 2 CPUs, 647 ms at about a
  quarter of this host's speed.

## In progress
- Held-out repeated on the final code (started 09:15, about 25 minutes).

## Next
- `bench/results.json`, then hand off to reviewer and lead.

## Last commit
- bfd4a93.
