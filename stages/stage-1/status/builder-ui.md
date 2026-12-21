# Stage 1 Status — builder-ui

- **Done:** `/ui` console (`stage-1/app/ui_routes.py`, `stage-1/app/static/`): overview, exposures (paging, filter, search, sort, weight explanation), deployment and advisory detail, plans with upgrade inspection, light/dark, 375/768/1440.
- **Done:** `POST /plans` sends `Idempotency-Key` and reuses it when an answer was lost (§12).
- **Done:** `stage-1/tests_ui/` (`seed.py`, `verify_ui.py`). PASS at all widths and themes at first against a local stand-in, since re-run against the real service (below).
- **Done:** overview now reads every exposure page (46,245 open exposures in under 1 s).
- **Done:** browser checks PASS against `seat/builder-core` @ 0294de0 run in Docker with this UI overlaid (scratch copy, not committed).
- **In progress:** nothing; waiting for builder-core's skeleton to reach `main`.
- **Next:** merge `origin/main` (`--no-ff`), rebuild `stage-1/`, run `python verify_ui.py <base-url>`, hand off to reviewer and lead.
- **Last commit:** see `git log seat/builder-ui`.
