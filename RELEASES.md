# Releases

| Product | Version | Commit | Repo | Time (UTC) | Sim Hours run | How it went live | Issue |
|---|---|---|---|---|---|---|---|
| larkspur-pantry | 1.0.0 | 0d35222507cf6352ddd2f6448cc5fd3433e79a6e | tenacious-delivery-harness (apps/v1_0_0) | 2026-12-18 13:05 | 01a2893b-c9cb-7481-80b2-ec57abd4f128 | mark_build_complete | none (run 1, before the product repo) |
| larkspur-pantry | 1.1.0 | 69f5019 (full sha in git log) | tenacious-delivery-harness (apps/v1_1_0) | 2026-12-18 13:27 | 01a2893b-c9cb-7481-80b2-ec57abd4f128 | report_change_live for larkspur-change-1 | none (run 1) |
| larkspur-pantry | 2.0.0 | f7c7e2613f15a27f60b49944959825619b3c6e88 | larkspur-pantry-box-desk | 2026-12-18 15:30 | 01a289ad-6b24-77fe-ba09-fe42f72b308d | mark_build_complete | #1 |
| larkspur-pantry | 2.0.0 | 86fa8dabdb7b3c588e94db12fe7f6bf0042d3436 | larkspur-pantry-box-desk | 2026-12-18 16:41 | 01a28a05-fe45-71c6-b526-d2aaaac35625 | mark_build_complete | #1 |
| larkspur-pantry | 2.0.0 hot fix | 3b3c79e (full sha in git log) | larkspur-pantry-box-desk | 2026-12-18 16:47 | 01a28a05-fe45-71c6-b526-d2aaaac35625 | code reloaded in place, not a new release record (whole-box refund only when the box never arrived) | #3 |
| larkspur-pantry | 2.1.0 | 53c71778fb44c2b2801f94ca55d16ca82f142fe3 | larkspur-pantry-box-desk | 2026-12-18 17:01 | 01a28a05-fe45-71c6-b526-d2aaaac35625 | report_change_live for larkspur-change-1, shipped by watch_change.sh + change.sh after the checks passed | #2 |
| larkspur-pantry | unreleased | 2c575d0 | larkspur-pantry-box-desk | 2026-12-18 17:47 | none (after run 3 closed) | never released: re-sent tickets return their first decision | #4 |
| larkspur-pantry | unreleased | 0231532 | larkspur-pantry-box-desk | 2026-12-19 | none (post-grading) | never released: C2 allergen pre-check, traced mold | #5 |

Run 1's releases were committed in the harness repo, because the product repo did not exist yet; from run 2 the product repo holds the releases. Run 1 ended in a Sim Hours outage ("run_diverged"), see CLAIMS.md.


The hot fix 3b3c79e was **not reported to Sim Hours**: it was loaded into the running app, and Sim Hours' release record still names 2.0.0 / 86fa8da. Issues #1-#4 in the product repo were filed on 2026-12-19, after grading, so the numbers the commits cite point at a real issue; the matching ledger rows are marked "backfilled". Since 2026-12-19 the sandbox factory opens the issue before each build (`open_issue`).
