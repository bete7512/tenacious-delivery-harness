# Build ledger (run 01a2893b-c9cb-7481-80b2-ec57abd4f128)

Harness: relay front door (relay.py) in a cloud container; app versions in apps/vX_Y_Z/app.py, hot-switched by state/live_version. Builder: Claude Opus 5.5 (an AI agent) via Claude Code; no other model is called at run time (the app is rules in code).

| Time (UTC) | Stage | Outcome | Commit |
|---|---|---|---|
| 12:54 | register | Relay endpoint registered (factory contract v1) | - |
| 12:57-12:58 | contract check / health | All contract rules pass after fixing a lock re-entry deadlock; health ok | - |
| 12:58 | order received | larkspur-order-1, phase order | - |
| 13:00-13:05 | discover | 38 questions to 4 people; policy pages and kitchen cutoffs read | - |
| 13:05 | implement v1.0.0 | Rules C1, C2, M1-M3, O1, D1, S1, G1 | 0d35222 |
| 13:05 | release | mark_build_complete v1.0.0 | 0d35222 |
| 13:06-13:24 | live fixes (hot) | ticket text location, line-item prices, quantities, whole box, office channel name, injection-text replies, per-order lock against duplicate refunds, allergen-in-box refund, packing report job | (folded into the v1.1.0 commit) |
| 13:25 | change order | larkspur-change-1 received | - |
| 13:27 | implement + release v1.1.0 | CH1-CH3; traffic switched by version pointer; report_change_live | 69f5019 |

## Known misses in this run (for Parrot and the next run)
- LK-16 was a repeat complaint about LKO-15 that ran in parallel with LK-15: two refunds of EUR 12.50 (race). Fixed with a per-order lock and order-level dedupe; LK-16 merged afterwards.
- LK-4 (whole box never arrived) and LK-13 (two meals) first got one meal's refund; topped up by hand.
- LK-21 (EUR 37.50 missing refund) was served by v1.0.0 about 2 minutes after the change order, so it moved money without the new approval. Next run: hold money-moving deliveries the moment a change order arrives.
- LR-87/LR-88 were served on the old Thursday cutoff after the change; corrected by hand (W12 skip, pause to W14).
