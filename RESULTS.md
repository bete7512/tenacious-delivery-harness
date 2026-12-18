# Results

All figures come from files in this repo; the script that computes them is noted.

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

## Per accepted change
- larkspur-change-1 (run 1): ~2.2 min from order to live; 4 deliveries were served by 1.0.0 after the change's virtual time (LK-21, LR-87, LR-88, LR-89). Fix: the front door now holds deliveries while a change ships (relay.py, HOLD).

## Routing changes
None. Every stage used the same builder; there was no second coding harness or model to route to this week. No routing effect is claimed.
