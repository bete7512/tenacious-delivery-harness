"""Front door: Factory contract v1 over the Sim Hours relay.

Polls the relay inbox with several workers, acks each item, and dispatches:
  describe / health  -> contract info
  submit_order       -> stored (dedup on order_id), answered at once; work happens outside
  order_status       -> from state/orders/<id>.status.json
  deliver            -> live app version (apps/<ver>/app.py), cached per request_id
  webhook            -> live app version, dedup on webhook_id
Everything is logged to state/log.jsonl.
"""
import json, os, sys, time, threading, importlib.util, traceback
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mcpc import Client

HOME = os.path.dirname(os.path.abspath(__file__))
ST = os.path.join(HOME, "state")
os.makedirs(os.path.join(ST, "orders"), exist_ok=True)
os.makedirs(os.path.join(ST, "deliveries"), exist_ok=True)
os.makedirs(os.path.join(ST, "webhooks"), exist_ok=True)
RELAY = "https://simhours.10academy.org/api/mcp/relay"
KEY = open(os.path.join(HOME, "relay_key")).read().strip()
NAME, VERSION = "bete-box-desk-harness", "1.0.0"

lock = threading.RLock()
inflight = {}          # request_id -> Event
seen_msgs = set()
_mods = {}


def log(**kw):
    kw["t"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with lock:
        with open(os.path.join(ST, "log.jsonl"), "a") as f:
            f.write(json.dumps(kw, default=str) + "\n")


def jload(p, d=None):
    try:
        return json.load(open(p))
    except Exception:
        return d


def jsave(p, obj):
    tmp = p + ".tmp"
    json.dump(obj, open(tmp, "w"), indent=1, default=str)
    os.replace(tmp, p)


def live_version():
    v = open(os.path.join(ST, "live_version")).read().strip() if os.path.exists(os.path.join(ST, "live_version")) else None
    return v


def load_app(ver):
    path = os.path.join(HOME, "apps", "v" + ver.replace(".", "_"), "app.py")
    mt = os.path.getmtime(path)
    k = (ver, mt)
    if k not in _mods:
        spec = importlib.util.spec_from_file_location("app_" + ver.replace(".", "_") + str(int(mt)), path)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _mods[k] = m
    return _mods[k]


def order_ctx():
    """The world info of the first (new_product) order, plus all orders."""
    orders = []
    for fn in sorted(os.listdir(os.path.join(ST, "orders"))):
        if fn.endswith(".order.json"):
            orders.append(jload(os.path.join(ST, "orders", fn)))
    return orders


relay = Client(RELAY, KEY)


def rcall(tool, args, timeout=40):
    for i in range(4):
        try:
            return relay.call(tool, args, timeout=timeout)
        except Exception as e:
            log(ev="relay_err", tool=tool, err=str(e)[:500])
            time.sleep(1 + i)
    return None


def reply(mid, output=None, error=None):
    a = {"message_id": mid}
    if error:
        a["error"] = error
    else:
        a["output"] = output if output is not None else {}
    r = rcall("endpoint_reply", a)
    log(ev="reply", mid=mid, output=output, error=error, status=r)


def handle_call(item):
    tool, args = item.get("tool"), item.get("args") or {}
    if tool in ("describe", None):
        return {"contract_version": "1", "name": NAME, "version": VERSION,
                "harnesses": ["claude-code (Claude Opus 5.5 builds the app)"], "models": ["claude-opus-5-5"]}
    if tool == "submit_order":
        oid = args["order_id"]
        p = os.path.join(ST, "orders", oid + ".order.json")
        with lock:
            first = not os.path.exists(p)
            if first:
                a = dict(args)
                a["_run_id"] = item.get("run_id")
                a["_received"] = time.time()
                jsave(p, a)
                st = {"state": "discovering", "stage": "discover", "note": "order received"}
                if args.get("kind") == "change":
                    open(os.path.join(ST, "HOLD"), "w").write(oid)
                    st = {"state": "building", "stage": "implement", "note": "change received",
                          "release": live_version()}
                jsave(os.path.join(ST, "orders", oid + ".status.json"), st)
        pid = args.get("product_id") or oid
        log(ev="order", order_id=oid, kind=args.get("kind"), first=first)
        return {"accepted": True, "product_id": pid, "message": "Order accepted; discovery starting."}
    if tool == "order_status":
        oid = args.get("order_id")
        st = jload(os.path.join(ST, "orders", str(oid) + ".status.json"))
        if not st:
            return {"state": "failed", "note": "unknown order"}
        return st
    if tool == "deliver":
        return handle_deliver(item, args)
    if tool in ("start", "echo", "change"):  # contract-check scenario helpers
        return {"ok": True, "echo": args}
    raise ValueError("unknown tool " + str(tool))


HOLD_WAIT = float(os.environ.get("HOLD_WAIT", "25"))


def handle_deliver(item, args):
    rid = args.get("request_id")
    p = os.path.join(ST, "deliveries", rid + ".json")
    while True:
        with lock:
            done = jload(p)
            if done and "result" in done:
                log(ev="deliver_repeat", rid=rid)
                return done["result"]
            ev = inflight.get(rid)
            if ev is None:
                ev = threading.Event()
                inflight[rid] = ev
                mine = True
            else:
                mine = False
        if mine:
            break
        ev.wait(250)
    try:
        t0 = time.time()
        # Change-over (2026-12-19, after grading): a ticket that arrives while a change ships is no
        # longer answered "deferred". It waits for the version switch (the new version is already
        # built and gated, so the switch takes seconds) and is then served by the new version.
        # If the switch has not happened within HOLD_WAIT seconds, it is served by the old version
        # and the timeout is logged, so every delivery still gets a real answer.
        waited = 0.0
        if os.path.exists(os.path.join(ST, "HOLD")) and (args.get("kind") or "").startswith("ticket"):
            while os.path.exists(os.path.join(ST, "HOLD")) and time.time() - t0 < HOLD_WAIT:
                time.sleep(0.2)
            waited = round(time.time() - t0, 2)
            log(ev="deliver_waited_switch", rid=rid, waited=waited, switched=not os.path.exists(os.path.join(ST, "HOLD")))
        ver = live_version()
        try:
            app = load_app(ver)
            res = app.deliver(args, order_ctx(), item)
        except Exception as e:
            log(ev="deliver_crash", rid=rid, err=traceback.format_exc()[-3000:])
            res = {"status": "deferred", "summary": "Accepted; an internal error was hit, handed for follow-up."}
        res.setdefault("request_id", rid)
        res.setdefault("served_by_version", ver)
        if res.get("summary") and len(res["summary"]) > 2000:
            res["summary"] = res["summary"][:1990]
        with lock:
            jsave(p, {"args": args, "result": res, "version": ver, "secs": round(time.time() - t0, 2)})
        log(ev="deliver", rid=rid, kind=args.get("kind"), ver=ver, res=res, secs=round(time.time() - t0, 2))
        return res
    finally:
        with lock:
            inflight.pop(rid, None)
        ev.set()


def handle_webhook(item):
    wid = item.get("webhook_id") or item.get("message_id")
    p = os.path.join(ST, "webhooks", wid.replace("/", "_") + ".json")
    with lock:
        if os.path.exists(p):
            log(ev="webhook_dup", wid=wid)
            return {}
        jsave(p, {"item": item, "state": "received"})
    try:
        app = load_app(live_version())
        out = app.webhook(item, order_ctx())
        jsave(p, {"item": item, "state": "done", "out": out})
        log(ev="webhook", wid=wid, type=item.get("type"), out=out)
    except Exception:
        log(ev="webhook_crash", wid=wid, err=traceback.format_exc()[-3000:])
        jsave(p, {"item": item, "state": "crash"})
    return {}


def handle(item):
    mid = item["message_id"]
    try:
        rcall("endpoint_inbox_ack", {"message_id": mid}, timeout=20)
        k = item.get("kind")
        log(ev="item", kind=k, tool=item.get("tool"), mid=mid, run=item.get("run_id"),
            args=item.get("args") if item.get("tool") != "submit_order" else {kk: v for kk, v in (item.get("args") or {}).items() if kk != "world"},
            type=item.get("type"), body=item.get("body"), deadline=item.get("deadline"))
        if k in ("call", "health"):
            out = handle_call(item)
        elif k == "webhook":
            out = handle_webhook(item)
        elif k == "probe":
            out = {"status": 200, "body": {"ok": True, "name": NAME, "live_version": live_version()}}
        else:
            out = {}
        reply(mid, out)
    except Exception as e:
        log(ev="handle_crash", mid=mid, err=traceback.format_exc()[-3000:])
        reply(mid, error={"code": "internal_error", "message": str(e)[:400]})


pool = ThreadPoolExecutor(max_workers=24)


def poller(n):
    while True:
        if os.path.exists(os.path.join(ST, "STOP")):
            return
        r = rcall("endpoint_inbox_next", {"wait_s": 20}, timeout=45)
        if not r:
            time.sleep(1)
            continue
        item = r.get("item") if isinstance(r, dict) else None
        if not item:
            continue
        mid = item.get("message_id")
        with lock:
            if mid in seen_msgs and item.get("kind") != "call":
                pass
            seen_msgs.add(mid)
        pool.submit(handle, item)


if __name__ == "__main__":
    log(ev="start")
    ts = [threading.Thread(target=poller, args=(i,), daemon=True) for i in range(3)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
