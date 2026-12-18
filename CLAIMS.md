# Claims

| Claim | Backed by |
|---|---|
| The front door implements Factory contract v1 over the relay, and passed Sim Hours' contract check on answers, repeats, duplicate messages and the change order. | relay.py; the contract check result is recorded in Sim Hours for endpoint cbbc143d-0829-4ee0-99af-e0abd0ca35bf |
| A repeated request_id returns the first result and changes nothing. | relay.py `handle_deliver` (disk cache + in-flight wait) |
| Every delivery records the version that served it. | relay.py (`served_by_version`), deliveries/*.jsonl |
| Money calls carry idempotency keys; one order cannot move money from two tickets at once; duplicate complaints are merged. | apps/v2_0_0/app.py (`ikey`, per-order lock, `by_order_intent`), checks `duplicate_complaint_merged_and_paid_once` |
| Every mold rule except C2 (allergen swap) has at least one check, and money-moving checks run twice. | checks/run_checks.py; results: 15/15 pass on v2.0.0 (base rules) and v2.1.0 (change rules) |
| The checks catch planted bugs. | checks/mutants.py, checks/mutation_results_base.json (7 of 7 caught on v2.0.0) |
| Each mold rule comes from a logged conversation; defaults are marked with reasons. | conversations/*.jsonl, MOLD.md in the product repo |
| Run-time model cost per delivery is zero. | apps/*/app.py (no model client); RESULTS.md |

Per-delivery figures in RESULTS.md come from deliveries/run1.jsonl (status and version counts, and the `secs` field sorted for median and p95).

## Known gaps
1. **Run 1 broke on Sim Hours' side.** At about 13:32 UTC Sim Hours returned 502s and then `run_diverged` ("this run no longer re-executes; ask an operator"); it could not be ended from the endpoint. Run 2 was started at 15:02 UTC, and from about 15:25 UTC the world's service calls timed out, so many run 2 deliveries were answered `deferred` and re-run later by sweeper.py.
2. **Mistakes in run 1** (deliveries/run1.jsonl, records/service_calls.jsonl): two refunds on LKO-15 (LK-15 and LK-16 processed in parallel); LK-4 (whole box) and LK-13 (two meals) first got one meal's refund and were topped up by hand; office refunds were executed on approvals recorded as `by: aoife` (the approval webhook names one approver for every channel); LK-21 (EUR 37.50) was refunded without the new approval because 1.0.0 still served for ~2 minutes after the change order; LR-87/LR-88 used the old Thursday cutoff and were corrected by hand (an extra W11 skip remains on LRS-88).
3. **Several run 1 tickets were finished by hand** by the operator agent (do.py / reprocess.py / world.py), not by the app. Their delivery records show the app's first answer (`deferred`), not the hand fix; the hand calls are in records/service_calls.jsonl.
4. **Checks are not a true holdout.** The same agent (Claude) wrote the app and the checks; the checks live in the harness repo, not the product repo, but nothing technically stops a builder from reading them. Rule C2 (allergen swap) has no check, because the fake world does not model meal allergens.
5. **No separate builder agents or routing.** One builder (Claude Code, Claude Opus 5.5) did every stage. There is no examiner on a different model, and no routing change to report.
6. **Builder cost and tokens were not metered**; ledger/ leaves them empty.
7. **Identity.** Commits are authored as bete7512 at the user's request, not under a separate harness identity as the brief suggests; they were made by the harness's builder agent. Run 1 commits carry the author `harness <harness@example.invalid>`; they were kept as they are so that the commit ids in Sim Hours' release records still match.
8. **Halden Trail** (the interim product) has no product repo here.
9. **Customer-text reading is keyword rules**, not a model; unusual wording can fall through to a "tell us what went wrong" reply.

10. **Run 3 mistakes** (deliveries/run3.jsonl): LK-10 got a whole-box refund (EUR 59) because the words "whole box" were read as "box never arrived"; fixed in hotfix 3b3c79e, which was committed but not reported to Sim Hours as a release. At the end of the shift Sim Hours re-sent four tickets under new request ids (again-LK-1, -2, -4, -10); the app treated them as new, so all four answers differed from the first ones (consistency 0/4) and again-LK-2 got a EUR 14 card refund on top of its earlier store credit. The fix (a re-sent ticket_id returns its first decision) landed after the run closed and is in apps/v2_0_0, v2_1_0 and template, but no graded run has tested it yet.
11. **One discovery requirement was missed** (6 of 7 in runs 2 and 3); the grader does not say which. Aoife's invoice topic was never asked about.

## Note to a client
Trust the money rules in this desk to the extent the checks cover them: approval limits, office approvals, photo-before-money, refunds capped at what is left, and exactly-once behavior are coded and checked. Before you rely on it, have a person read checks/run_checks.py against your policy, add a check for allergen swaps, and give it a separate examiner. Run 3 was the one stable shift (composite 90); runs 1 and 2 were cut short by platform outages, so there is one clean data point, not a trend.
