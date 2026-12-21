# Stage 2 Status — builder-ui

- **Done:** `GET /dashboard` with all required `data-testid`s (`app/static/`, `app/ui_routes.py`; `/ui` serves the same page), views: dashboard, insights, exposure browser, deployment (with freeze), advisory, plans, releases (yank).
- **Done:** `tests_ui/verify_ui.py` PASS at 375/768/1440 light+dark and `tests_ui/test_versions.mjs` PASS, **against a temporary stand-in API only**.
- **In progress:** nothing; waiting for builder-core's Stage 2 backend.
- **Next:** verify against the real backend, merge `origin/main` (`--no-ff`) once it lands, hand off.
- **Last commit:** see `git log seat/builder-ui`.
