# Stage 3 Status — builder-ui

- **Done:** history comparison view, "as of day" reads (exposure browser, deployment), "brought in by" (`via`) including the dashboard rows, publishing a release with `requires`. All Stage 2 dashboard test ids unchanged.
- **Done:** `tests_ui/verify_ui.py` extended; passed against a stand-in API (before the history column assertion, which needs real `as_of`). **Not yet run against the Stage 3 backend.**
- **In progress:** nothing; waiting for builder-core's Stage 3 backend.
- **Next:** verify against the real backend, merge `origin/main` (`--no-ff`), hand off.
- **Last commit:** see `git log seat/builder-ui`.
