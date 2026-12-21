# Stage 3 Status — builder-core

- **State:** backend and starting policy complete; final verification running before the handoff
- **Done:** `requires` on releases, `via` on exposures, `as_of` on `/exposures`, `/summary` and
  `/deployments/{deployment_id}`, imports of stage-1 and stage-2 exports, starting policy with
  rules 3 and 4 for sets of upgrades, unit tests, `stage-3/RUN.md`
- **In progress:** clean build and populated probes
- **Next step:** hand off to reviewer and lead; after the merge `planner.py` and `planner_lib/`
  belong to optimizer, whose stage-2 policy (`planner_lib/policy.py`, `model.py`) is not used
  until ported
