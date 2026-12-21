# Stage 1 Status — builder-ui

- **Done:** `/ui` console (`stage-1/app/ui_routes.py`, `stage-1/app/static/`): overview, exposures (paging, filter, search, sort, weight explanation), deployment and advisory detail, plans with upgrade inspection, light/dark, 375/768/1440.
- **Done:** `POST /plans` sends `Idempotency-Key` and reuses it when an answer was lost (§12).
- **Done:** `stage-1/tests_ui/` (`seed.py`, `verify_ui.py`). PASS at all widths and themes against a temporary local stand-in of the API, **not yet against the real service**.
- **Done:** merged `origin/main` @ 923b9a8 (requirements lists).
- **In progress:** nothing; waiting for builder-core's skeleton on `main`.
- **Next:** merge `origin/main` (`--no-ff`), run `python verify_ui.py <base-url>` against the real service (also in the built container), hand off to reviewer and lead.
- **Last commit:** 8de728f (merge of main); see `git log seat/builder-ui`.
