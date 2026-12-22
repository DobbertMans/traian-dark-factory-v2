# Stage 4 Status — builder-ui

- **Done:** feed forms to amend, withdraw and flag advisories (`since`); `amended_day` / `withdrawn_day`; accept risk (ops and team) and `accepted_until` everywhere including dashboard rows; `known` in the exposure browser and history comparison. Stage 2 dashboard test ids unchanged.
- **Done:** `tests_ui/verify_ui.py` extended, PASS at 375/768/1440 light+dark against a stand-in API. **Not yet run against the Stage 4 backend.**
- **In progress:** nothing; waiting for builder-core's Stage 4 backend.
- **Next:** verify against the real backend, merge `origin/main` (`--no-ff`), hand off.
- **Last commit:** see `git log seat/builder-ui`.
