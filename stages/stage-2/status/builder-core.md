# Stage 2 Status — builder-core

- **State:** backend and starting planner complete, handed off for review
- **Done:** ecosystems and their version orders (`stage-2/app/versions.py`), shared-slot starting
  policy, `POST /yanks`, `POST /freezes`, `GET /exposures?ecosystem=`, import of stage-1 exports
  (`stage-2/app/transfer.py`), unit tests, `stage-2/RUN.md`
- **In progress:** nothing
- **Next step:** act on review findings; after the merge `planner.py` and `planner_lib/` belong to
  optimizer, whose stage-1 policy (`planner_lib/policy.py`, `model.py`) is not used until ported
- **Last code commit:** `a6b2eecc57443c7ed2bc63da06421570436a47e6`
