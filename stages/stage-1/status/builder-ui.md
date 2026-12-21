# Stage 1 Status — builder-ui

- **Done:** `/ui` console (`stage-1/app/ui_routes.py`, `stage-1/app/static/`): overview, exposures (paging, filter, search, sort, weight explanation), deployment and advisory detail, plans with upgrade inspection, light/dark, 375/768/1440.
- **Done:** `POST /plans` sends `Idempotency-Key` and reuses it when an answer was lost (§12).
- **Done:** merged `origin/main` @ 7170b57; `tests_ui/verify_ui.py` PASS against the built container (3 widths x 2 themes), full fleet checked, served with `--network none`.
- **In progress:** handed off for review. No module commits while under review.
- **Next:** fix anything reviewer cites; re-verify with `python verify_ui.py <base-url>` (resets service state; scratch instance only).
- **Last commit:** merge aec1492; see `git log seat/builder-ui`.
