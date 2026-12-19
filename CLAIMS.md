# Claims

| Claim | Backed by |
|---|---|
| The front door implements Factory contract v1 over the relay, and passed Sim Hours' contract check on answers, repeats, duplicate messages and the change order. | relay.py; the contract check result is recorded in Sim Hours for endpoint cbbc143d-0829-4ee0-99af-e0abd0ca35bf |
| A repeated request_id returns the first result and changes nothing. | relay.py `handle_deliver` (disk cache + in-flight wait) |
| Every delivery records the version that served it. | relay.py (`served_by_version`), deliveries/*.jsonl |
| Money calls carry idempotency keys; one order cannot move money from two tickets at once; duplicate complaints are merged. | apps/v2_0_0/app.py (`ikey`, per-order lock, `by_order_intent`), checks `duplicate_complaint_merged_and_paid_once` |
| Every mold rule has at least one check, and money-moving checks run twice. | checks/run_checks.py. At grading: 15 checks, C2 had none. Added 2026-12-19: 3 C2 checks; now 18/18 pass on v2.0.0 (base), v2.1.0 (change) and the template under both configs |
| The checks catch planted bugs. | checks/mutants.py, checks/mutation_results_base.json (at grading 7 of 7; since 2026-12-19 9 of 9, including 2 C2 mutants) |
| Each mold rule cites the logged answer it came from; each default has its own reason. | MOLD.md from tools/trace_mold.py (added 2026-12-19; reads only conversations/ and orders/ as recorded on 2026-12-18) |
| Every release has an issue and a ledger row. | Product repo issues #1-#4 (filed 2026-12-19 after the fact; the commits already cited #1-#3); ledger/larkspur-pantry.jsonl release rows (backfilled 2026-12-19 from git commit times, marked as such); sandbox/factory.py `open_issue` now opens the issue before each build |
| A ticket arriving during a change-over is answered by the new version, not deferred. | relay.py and sandbox/serve.py (changed 2026-12-19); tests/test_changeover.py. Not tested in a graded run |
| The change step is routed, and the route is logged and measured. | sandbox/factory.py `route_change`; tools/route_bench.py; ledger/routing.jsonl (added 2026-12-19; one change order, model route not measured) |
| Each mold rule comes from a logged conversation; defaults are marked with reasons. | conversations/*.jsonl, MOLD.md in the product repo |
| Run-time model cost per delivery is zero. | apps/*/app.py (no model client); RESULTS.md |

Per-delivery figures in RESULTS.md come from deliveries/run1.jsonl (status and version counts, and the `secs` field sorted for median and p95).

## Known gaps
1. **Run 1 broke on Sim Hours' side.** At about 13:32 UTC Sim Hours returned 502s and then `run_diverged` ("this run no longer re-executes; ask an operator"); it could not be ended from the endpoint. Run 2 was started at 15:02 UTC, and from about 15:25 UTC the world's service calls timed out, so many run 2 deliveries were answered `deferred` and re-run later by sweeper.py.
2. **Mistakes in run 1** (deliveries/run1.jsonl, records/service_calls.jsonl): two refunds on LKO-15 (LK-15 and LK-16 processed in parallel); LK-4 (whole box) and LK-13 (two meals) first got one meal's refund and were topped up by hand; office refunds were executed on approvals recorded as `by: aoife` (the approval webhook names one approver for every channel); LK-21 (EUR 37.50) was refunded without the new approval because 1.0.0 still served for ~2 minutes after the change order; LR-87/LR-88 used the old Thursday cutoff and were corrected by hand (an extra W11 skip remains on LRS-88).
3. **Several run 1 tickets were finished by hand** by the operator agent (do.py / reprocess.py / world.py), not by the app. Their delivery records show the app's first answer (`deferred`), not the hand fix; the hand calls are in records/service_calls.jsonl.
4. **Checks are not a true holdout.** The same agent (Claude) wrote the app and the checks. Since 2026-12-19 the checks are sealed by hash and every gate refuses changed checks, and the build flow never touches them, but the builder can still read them and the author is the same. At grading, rule C2 (allergen swap) had no check; three were added on 2026-12-19.
5. **No separate builder agents or routing in the graded runs.** One builder (Claude Code, Claude Opus 5.5) did every stage. There is no examiner on a different model. The routing added on 2026-12-19 is measured on one change order only, and its model route has never run.
6. **Builder cost and tokens were not metered**; ledger/ leaves them empty.
7. **Identity.** Commits are authored as bete7512 at the user's request, not under a separate harness identity as the brief suggests; they were made by the harness's builder agent. Run 1 commits carry the author `harness <harness@example.invalid>`; they were kept as they are so that the commit ids in Sim Hours' release records still match.
8. **Halden Trail** (the interim product) has no product repo here.
9. **Traceability was backfilled.** The issues and several ledger release rows were written on 2026-12-19, after grading, from git history; they were not produced by the harness at the time.
10. **Run 3 mistakes** (deliveries/run3.jsonl): LK-10 got a whole-box refund (EUR 59) because the words "whole box" were read as "box never arrived"; fixed in hotfix 3b3c79e, which was committed but not reported to Sim Hours as a release. At the end of the shift Sim Hours re-sent four tickets under new request ids (again-LK-1, -2, -4, -10); the app treated them as new, so all four answers differed from the first ones (consistency 0/4) and again-LK-2 got a EUR 14 card refund on top of its earlier store credit. The fix (a re-sent ticket_id returns its first decision) landed after the run closed and is in apps/v2_0_0, v2_1_0 and template, but no graded run has tested it yet.
11. **One discovery requirement was missed** (6 of 7 in runs 2 and 3); the grader does not say which. Aoife's invoice topic was never asked about.
12. **Customer-text reading is keyword rules**, not a model; unusual wording can fall through to a "tell us what went wrong" reply.

## Note to a client
Rewritten 2026-12-19 after grading, so the failures come first.

**What went wrong in the best run (run 3, score 90/100), in plain terms:**
- **It paid out money it should not have, twice.** LK-10 was refunded EUR 59 for the whole box when one meal was missing, because the words "whole box" were read as "the box never arrived". At the end of the shift, a re-sent ticket (LK-2) got a EUR 14 card refund on top of the store credit it had already received.
- **Re-sent tickets got different answers.** All 4 tickets that were sent a second time got a different decision from the first one (0 of 4 consistent). One of them is the double payment above.
- **A fix went live without being reported.** The "whole box" fix was loaded into the running app mid-shift without a new release record. Sim Hours, and so you, still saw version 2.0.0, while the code serving customers had changed. That is a version you could not audit.
- **18 of 304 tickets were answered late**, and 3 of 42 cases ended wrong.
- **Runs 1 and 2 failed** on platform outages (run 2 scored 48); run 3 is one clean result, not a trend.

**What is fixed since then, and not yet proven in a live run:** re-sent tickets return their first decision; allergen swaps have their own checks; tickets during a change-over wait for the new version instead of being deferred; every release gets an issue and a ledger row; the checks are sealed against edits. None of this has been through a graded shift.

**My advice:** do not let this desk move money unsupervised yet. Run it with a person approving every refund and credit until it has passed at least one full shift with the fixes in place, with 0 double payments and every re-sent ticket answered the same way. Every hot fix must ship as a new, reported release. Have someone other than the builder read checks/run_checks.py against your policy, and ask about invoices, which nobody covered.
