# Stage 1 Status — builder-ui

- **Done:** `/ui` console (`stage-1/app/ui_routes.py`, `stage-1/app/static/`): overview, exposures (paging, filter, search, sort, weight explanation), deployment and advisory detail, plans with upgrade inspection, light/dark, 375/768/1440.
- **Done:** `stage-1/tests_ui/` (`seed.py`, `verify_ui.py`). PASS at all widths and themes against a temporary local stand-in of the API, **not yet against the real service**.
- **In progress:** nothing; waiting for builder-core's skeleton on `main` (and spec §§12–14).
- **Next:** merge `origin/main` (`--no-ff`), run `python verify_ui.py <base-url>` against the real service, check whether §12 changes `POST /plans`, hand off to reviewer and lead.
- **Last commit:** see `git log seat/builder-ui`.
