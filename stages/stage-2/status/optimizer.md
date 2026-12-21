# Stage 2 Status — optimizer

- **State:** started; waiting for spec part 5 and builder-core's Stage 2 bootstrap
- **Done:** merged `main @ 880ab7d` (stage-2 copy); read `challenges/exposure/test/world_2.py`; asked builder-core for the Stage 2 planner contract
- **Planner changes the spec needs:** packages keyed by ecosystem; per-ecosystem version order; yanked releases and frozen deployments excluded; non-plain upgrades of one (package, version) share a slot; slots are about half of Stage 1's in the harness
- **Next:** shared-slot planner and Stage 2 bench on top of the bootstrap
- **Harness files read:** Stage 1 `world_1.py`, `held.py`; Stage 2 `world_2.py`. Nothing from stages 3–4, not the held-quarter key
