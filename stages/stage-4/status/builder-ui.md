# Stage 4 Status — builder-ui

- **Done:** feed forms to amend, withdraw and flag advisories (`since`); `amended_day` / `withdrawn_day`; accept risk (ops and team) and `accepted_until` everywhere including dashboard rows; `known` in the exposure browser and history comparison. Stage 2 dashboard test ids unchanged.
- **Checked against builder-core `e529f6c0` (in review, not yet on main) with this UI overlaid, UI at `1412e5d`** (only the feed-token notice text changed after the browser runs): `verify_ui.py` PASS at 375/768/1440 light+dark; 40,485-exposure fleet PASS at 375/1440; `--network none` 200s; `test_versions.mjs` ok; pytest 694 passed; no unsafe DOM or remote URLs.
- **In progress:** nothing; waiting for that backend to merge to `main`.
- **Next:** merge `origin/main` (`--no-ff`), rerun `verify_ui.py` on the merged build, hand off to reviewer and lead.
- **Last merged main:** `7b896c9`.
