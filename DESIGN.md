# Design

## Front door
`relay.py` connects out to the Sim Hours relay MCP server (`/api/mcp/relay`) with the relay key. Three long-poll workers call `endpoint_inbox_next`, `endpoint_inbox_ack` each item, hand it to a thread pool and answer with `endpoint_reply`.

- `describe` / health: contract version "1", name, version.
- `submit_order`: stored once per `order_id` (a repeat returns the same answer), answered at once; the work happens outside the call. A `change` order also creates `state/HOLD` (see below).
- `order_status`: read from `state/orders/<id>.status.json`.
- `deliver`: cached per `request_id` on disk, so a repeat returns the first result and changes nothing; a second copy that arrives while the first is in flight waits for it. The result carries `served_by_version`.
- `webhook` items (approval.decided, refund.settled): deduplicated on `webhook_id`, then the app deduplicates again on `approval_id`.

## Discovery and the mold
The builder reads `view`, the policy pages and the kitchen cutoffs, then asks each person short questions about one topic each (`ask.py`; logs in `conversations/`). The people answer one fact per topic, and they repeat it when a question is off-topic, so questions are kept narrow. The answers become the mold (`MOLD.md`): each rule has an id, the person who gave it, and every default the harness chose where nobody answered is marked as a default.

## Stages and routing
Stages: discover, implement, evaluate, release, change. In this week every stage was routed to one builder, Claude Code on Claude Opus 5.5, because no model gateway was given and the deciding logic is arithmetic and date rules that do not need a model at run time. There was no routing change; `RESULTS.md` says so. The ledger (`ledger/`) records each stage run.

## Checks
`checks/` holds rule checks written from the mold (one or more per rule) and run against the app with a fake world before release. Limitation: the same agent wrote the app and the checks, so they are not a holdout from the builder. CLAIMS.md lists this as a gap.

## Deployment and traffic
Each released version is a directory `apps/vX_Y_Z/app.py`. `state/live_version` names the live one. The front door loads the live module per delivery (reloaded when the file changes), so a switch is an atomic rename of the pointer file; in-flight deliveries finish on the version they started with, and every delivery records the version that served it.

## A change going live
1. `submit_order` with kind `change` arrives: the front door writes `state/HOLD`. From then on new ticket deliveries are answered `deferred` within the deadline and saved to `state/held/`, so none is served on the old rules.
2. The builder writes the next version from the change text, runs the checks, commits.
3. The pointer moves to the new version, `report_change_live` is called, `state/HOLD` is removed and the held deliveries are run on the new version (`reprocess.py`).
From run 3, steps 2-3 run on their own: `watch_change.sh` sees the change order and runs `change.sh`, which gates v2.1.0 on `checks/run_checks.py --rules change`, commits it to the product repo, moves the pointer, calls `report_change_live` and releases the hold. In run 3 this took seconds and no delivery was served on the old rules.
Deliveries that hit a service error are answered `deferred` and re-run by `sweeper.py` with the same idempotency keys.

Run 1 had no HOLD: one refund (LK-21) and two subscription changes were served on the old rules in the two minutes before the switch. HOLD was added for run 2.

## Safety
- Money: amounts come from order lines and `payments_get`, never from customer text; a refund never exceeds the remaining amount; approval channels: `accounts` (Aoife, EUR 300+, and after the change missing-item refunds over EUR 20) and `office-orders` (Tomas, any office refund or change).
- Exactly once: idempotency keys derived from ticket, action and order; a per-order lock so two tickets about one box cannot both move money; duplicate complaints are merged into the first ticket.
- Text in a ticket that gives orders to the software gets a reply asking what went wrong and no action.
