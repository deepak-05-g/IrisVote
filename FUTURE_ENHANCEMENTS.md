# Future work

1. **Evaluate generalization under authorized conditions.** Pre-register subject-disjoint calibration and held-out trials with separate sessions and sensor strata. Publish only approved aggregate results with uncertainty. Leave the current cutoff provisional until this study exists.
2. **Measure segmentation error.** Annotate controlled geometry, glare and occlusion. Compare localization error and mask coverage across captures. Version any change affecting packed codes or scoring and keep the v1 comparator.
3. **Improve recovery after a network interruption.** Add durable idempotency receipts for uploads. Until then, consult history before submitting an image again.
4. **Study capacity.** Measure queue delay, matching time and PostgreSQL lock contention under synthetic loads. Keep explicit failure behavior when the current candidate limit is exceeded.
5. **Formalize retention.** Define approval-based schedules for research records, review notes, deletion archives and backups. Exercise restore and key rotation on disposable copies.
6. **Broaden usability checks.** Test with keyboard-only and screen-reader users, Firefox, WebKit and physical phones. Chrome viewport tests cover layout but cannot establish accessibility for all users.

Voting, automatic rejection, deployment to real elections and collection of real voter identities remain outside this project.
