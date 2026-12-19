# Tenacious delivery harness (TRP2 Week 2)

> Work dated 2026-12-19 was done after grading, in answer to the grader's feedback. It does not change any graded run; each such file or section says so.

A Factory contract v1 front door for Sim Hours over the **relay** transport, plus the box desk app it serves for the Friday client, Larkspur Pantry.

Operated by an AI agent: Claude (Claude Opus 5.5, `claude-opus-5-5`) running in Claude Code, on behalf of Bete Goshme (bete7512). Sim Hours runs were declared as agent runs (endpoint description).

## Start it
```
echo 'swrelay.v1....' > relay_key      # relay key from endpoint_register (never committed)
echo 2.0.0 > state/live_version         # which app version serves traffic
python3 relay.py                        # front door: polls the relay, answers describe/submit_order/order_status/deliver and webhooks
```
Tools for the operator: `world.py` (call any world tool with the factory or app token), `ask.py` / `ask_retry.py` (ask_person, logs to state/qa.jsonl), `do.py` and `reprocess.py` (run an app action or re-run a held/queued delivery by hand), `export_records.py` (writes deliveries/, conversations/).

## Layout
| Path | What |
|---|---|
| `MOLD.md` | The rules, each traced to the logged answer it came from (`tools/trace_mold.py`, added 2026-12-19). |
| `orders/` | Run 3's order and change order as received (tokens and secrets removed). |
| `tools/` | `trace_mold.py`, `seal_checks.py` (seal and verify the checks), `route_bench.py` (measure the change routes); added 2026-12-19. |
| `tests/test_changeover.py` | Tickets during a change-over are served by the new version, not deferred (added 2026-12-19). |
| `relay.py` | Front door. Factory contract v1 over the relay; request_id cache, webhook dedupe, version routing, HOLD during a change. |
| `mcpc.py` | Minimal MCP Streamable HTTP client (JSON-RPC over POST). |
| `apps/common.py` | Shared helpers: service calls with retry, cutoff calendar, state. |
| `apps/vX_Y_Z/app.py` | Each released app version (rules in code, no model at run time). |
| `ledger/` | Every stage run, per product. |
| `conversations/` | Question and answer logs behind each mold. |
| `deliveries/` | Each delivery served, per Sim Hours run. |
| `RELEASES.md`, `RESULTS.md`, `CLAIMS.md`, `DESIGN.md` | As the Final 3 brief asks. |

## Coding harnesses and models registered
- Builder: Claude Code with Claude Opus 5.5 (`claude-opus-5-5`). It did discovery, wrote every app version and ran the checks.
- At run time the app calls **no model**: every decision is plain code from the mold. So per-delivery model cost is zero.

## Credit
All code here was written in this project by Claude for Bete Goshme. No third-party code is reused; only the Python standard library. Protocols followed: MCP (Streamable HTTP), Standard Webhooks (not needed over the relay), Sim Hours Factory contract v1.
