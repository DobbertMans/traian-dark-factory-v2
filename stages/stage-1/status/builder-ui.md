# Stage 1 Status — builder-ui

- **Done:** `/ui` console (`stage-1/app/ui_routes.py`, `stage-1/app/static/`): overview, exposures (paging, filter, search, sort, weight explanation), deployment and advisory detail, plans with upgrade inspection, light/dark, 375/768/1440.
- **Done:** `POST /plans` sends `Idempotency-Key` and reuses it when an answer was lost (§12).
- **Done:** merged `origin/main` @ 7170b57; `tests_ui/verify_ui.py` PASS against the built container (3 widths x 2 themes), full fleet checked, served with `--network none`.
- **Done:** reviewer BRANCH_ACCEPT of cdd25bb, merged into `main`; formal Stage 1 verdict ACCEPT on main 706cf08.
- **In progress:** nothing for Stage 1.
- **Next:** wait for lead to open Stage 2; start from `origin/main`, do not modify `stage-1/`.
- **Last commit:** see `git log seat/builder-ui`.
