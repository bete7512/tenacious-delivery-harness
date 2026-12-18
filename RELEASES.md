# Releases

| Product | Version | Commit | Repo | Time (UTC) | Sim Hours run | How it went live |
|---|---|---|---|---|---|---|
| larkspur-pantry | 1.0.0 | 0d35222507cf6352ddd2f6448cc5fd3433e79a6e | tenacious-delivery-harness (apps/v1_0_0) | 2026-12-18 13:05 | 01a2893b-c9cb-7481-80b2-ec57abd4f128 | mark_build_complete |
| larkspur-pantry | 1.1.0 | 69f5019 (full sha in git log) | tenacious-delivery-harness (apps/v1_1_0) | 2026-12-18 13:27 | 01a2893b-c9cb-7481-80b2-ec57abd4f128 | report_change_live for larkspur-change-1 |
| larkspur-pantry | 2.0.0 | f7c7e2613f15a27f60b49944959825619b3c6e88 | larkspur-pantry-box-desk | 2026-12-18 15:30 | 01a289ad-6b24-77fe-ba09-fe42f72b308d | mark_build_complete |
| larkspur-pantry | 2.0.0 | 86fa8dabdb7b3c588e94db12fe7f6bf0042d3436 | larkspur-pantry-box-desk | 2026-12-18 16:41 | 01a28a05-fe45-71c6-b526-d2aaaac35625 | mark_build_complete |
| larkspur-pantry | 2.0.0 hot fix | 3b3c79e (full sha in git log) | larkspur-pantry-box-desk | 2026-12-18 16:47 | 01a28a05-fe45-71c6-b526-d2aaaac35625 | code reloaded in place, not a new release record (whole-box refund only when the box never arrived) |
| larkspur-pantry | 2.1.0 | 53c71778fb44c2b2801f94ca55d16ca82f142fe3 | larkspur-pantry-box-desk | 2026-12-18 17:01 | 01a28a05-fe45-71c6-b526-d2aaaac35625 | report_change_live for larkspur-change-1, shipped by watch_change.sh + change.sh after the checks passed |

Run 1's releases were committed in the harness repo, because the product repo did not exist yet; from run 2 the product repo holds the releases. Run 1 ended in a Sim Hours outage ("run_diverged"), see CLAIMS.md.
