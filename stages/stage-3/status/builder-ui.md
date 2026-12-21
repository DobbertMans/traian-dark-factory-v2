# Stage 3 Status — builder-ui

- **Done:** history comparison view, "as of day" reads (exposure browser, deployment), "brought in by" (`via`) including dashboard rows, publishing a release with `requires`. All Stage 2 dashboard test ids unchanged.
- **Done:** merged `origin/main` with the Stage 3 backend; `tests_ui/verify_ui.py` PASS at 375/768/1440 light+dark against the built container, full fleet checked, served with `--network none`; `pytest stage-3/tests` 624 passed.
- **In progress:** handed off for review. No module commits while under review.
- **Next:** fix anything the reviewer cites; re-verify with `python verify_ui.py <base-url>` (resets service state; scratch instance only).
- **Last commit:** see `git log seat/builder-ui`.
