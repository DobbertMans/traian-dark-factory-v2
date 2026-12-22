# Stage 4 Status — builder-ui

- **Done:** feed forms to amend, withdraw and flag advisories (`since`); `amended_day` / `withdrawn_day`; accept risk (ops and team) and `accepted_until` everywhere including dashboard rows; `known` in the exposure browser and history comparison. Stage 2 dashboard test ids unchanged.
- **Verified on `main` `6c1f7e5` plus this UI (`6c040d5`):** `verify_ui.py` PASS at 375/768/1440 light+dark; 40,485-exposure fleet PASS at 375/1440; `--network none` 200s; `test_versions.mjs` ok; pytest 694 passed; no unsafe DOM or remote URLs.
- **In progress:** handed to reviewer and lead for `BRANCH_ACCEPT`; no console commits during review.
- **Next:** act on the verdict.
