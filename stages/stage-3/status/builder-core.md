# Stage 3 Status — builder-core

- **State:** backend and starting policy complete and verified, handed off for review
- **Done:** `requires` on releases, `via` on exposures, `as_of` on `/exposures`, `/summary` and
  `/deployments/{deployment_id}`, imports of stage-1 and stage-2 exports, starting policy with
  rules 3 and 4 for sets of upgrades, unit tests, `stage-3/RUN.md`
- **In progress:** nothing
- **Next step:** act on review findings; after the merge `planner.py` and `planner_lib/`
  belong to optimizer, whose stage-2 policy (`planner_lib/policy.py`, `model.py`) is not used
  until ported
- **Last code commit:** `2ea74a62e2d909da30aa6f902bfec1520b04f2e9`
