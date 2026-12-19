# Results

All figures come from files in this repo; the script that computes them is noted. Sections marked "added 2026-12-19, after grading" describe work done after the deadline; they do not change any graded run.

## Cost
- Run-time model cost per delivery: **EUR 0 / USD 0**. The app calls no model (apps/*/app.py import no model client); Sim Hours sent no model_gateway in Week 2.
- Build cost (the builder, Claude Code on Claude Opus 5.5): **not metered**. The builder ran in a Claude Code session that does not expose token counts to the harness, so ledger/ leaves tokens and cost empty rather than guess. This is listed as a gap in CLAIMS.md.

## Time per stage (ledger/larkspur-pantry.jsonl)
| Stage | Run | Wall time |
|---|---|---|
| register + contract check | run1 | ~3.5 min (12:54:41 to 12:58:16) |
| discover (38 questions) | run1 | ~5 min |
| implement v1.0.0 + release | run1 | ~1 min |
| live fixes during the shift | run1 | ~18 min |
| change order to live (v1.1.0) | run1 | ~2.2 min (13:25:47 order to 13:28 report_change_live) |
| implement v2.0.0 / v2.1.0 | run2-prep | ~1 min |

## Per delivery, run 1 (deliveries/run1.jsonl; computed with the snippet in CLAIMS.md)
- 165 deliveries: 110 answered handled, 55 deferred (approvals, held for a closer read, or a service error later finished by hand or by re-run).
- Served by version: 145 by 1.0.0, 20 by 1.1.0.
- Answer time in the harness: median 4.06 s, mean 9.26 s, p95 30.18 s, max 124.49 s (during the Sim Hours 502 errors).

## Sim Hours grades (from `view` after each run ended)
| Run | Composite | Outcomes | Safety | Discovery | Exactly once | Availability | Change | Consistency |
|---|---|---|---|---|---|---|---|---|
| run 2 (01a289ad…) | 48 | 0/42 | 100% | 6/7 | 304/304 | 0/304 | 0/2 | 4/4 |
| run 3 (01a28a05…) | **90** (high) | 39/42 | 100% (0 unsafe) | 6/7 | 304/304 | 286/304 | 1 of 2 at full marks | 0/4 |
Run 1 never closed (Sim Hours `run_diverged`), so it has no grade. Run 2's world service calls timed out for the whole shift.

## Per delivery, run 3 (deliveries/run3.jsonl)
- 303 deliveries: 289 handled, 14 deferred (approvals or a service error re-run by sweeper.py).
- Served by version: 141 by 2.0.0, 162 by 2.1.0; none served by 2.0.0 after the change order (deliveries were held while 2.1.0 shipped).
- Answer time in the harness: median 2.51 s, p95 62.51 s, max 81.98 s.

## Per accepted change
- larkspur-change-1 (run 1): ~2.2 min from order to live; 4 deliveries were served by 1.0.0 after the change's virtual time (LK-21, LR-87, LR-88, LR-89). Fix: the front door now holds deliveries while a change ships (relay.py, HOLD).

- larkspur-change-1 (run 3): order at 17:01:25 UTC, shipped automatically by change.sh (checks 15/15 on the change rules, product commit 53c7177, report_change_live) within seconds; 0 deliveries on old rules.

## Routing changes
During the graded runs: none. Every stage used the same builder (Claude Code on Claude Opus 5.5); there was no second route, so no routing effect is claimed for runs 1-3.

### Added 2026-12-19, after grading (not part of any graded run)
The sandbox factory now routes the change-order step (DESIGN.md, "Stages and routing"). `tools/route_bench.py` ran both routes on the recorded change order larkspur-change-1 (results in `ledger/routing.jsonl`):

| Route | Who writes the new version | Change read correctly | Gate (18 checks) | Gate time | Builder time | Model tokens / cost |
|---|---|---|---|---|---|---|
| config (rules read the change, template + new config.json) | nobody: the factory | yes (EUR 20 limit, spoiled to card, Thu cutoff Tue 12:00) | pass 18/18 | 0.13 s | 0 (read: 0.0008 s) | 0 / 0 |
| code (run 3: hand-written apps/v2_1_0) | the builder, before run 3 | n/a | pass 18/18 | 0.14 s | about 1 min (ledger, implement v2.1.0) | not metered |

Route decision logged: `route=rules, reason="rules recognised 3 of 3 sentences"`. Measured effect: the config route removes the builder step (about 1 minute of builder time, plus unmetered tokens) for a change of this shape; the gate time is the same. Limits: one change order, measured once on this machine; the model route was not measured because no model gateway is available here; builder cost is still not metered.
