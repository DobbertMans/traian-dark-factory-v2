# Stage 2 Status — builder-ui

- **Done:** `GET /dashboard` with all required `data-testid`s (`stage-2/app/static/`, `app/ui_routes.py`; `/ui` serves the same page), views: dashboard, insights, exposure browser, deployment (with freeze), advisory, plans, releases (yank).
- **Done:** merged `origin/main` @ 451cdba; `tests_ui/verify_ui.py` PASS at 375/768/1440 light+dark against the built container, full fleet checked, served with `--network none`; `tests_ui/test_versions.mjs` PASS; `pytest stage-2/tests` 258 passed.
- **In progress:** handed off for review. No module commits while under review.
- **Next:** fix anything the reviewer cites; re-verify with `python verify_ui.py <base-url>` (resets service state; scratch instance only).
- **Last commit:** see `git log seat/builder-ui`.
