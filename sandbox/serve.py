"""Sandbox front door: Factory contract v1 as an MCP Streamable HTTP server on $PORT.

POST /mcp (or /)  JSON-RPC: initialize, tools/list, tools/call (describe, submit_order, order_status, deliver)
POST /webhook     app webhooks (approval.decided, refund.settled), Standard Webhooks signature checked with world.webhook_secret
GET  /health      liveness
Same guarantees as the relay front door: one order per order_id, deliver cached per request_id,
webhooks deduplicated on webhook-id, traffic routed to the live version, HOLD while a change ships.
"""
import json, os, sys, time, threading, hmac, hashlib, base64, importlib.util, traceback, glob
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
HERE = os.path.dirname(os.path.abspath(__file__)); HOME = os.path.dirname(HERE)
sys.path.insert(0, HERE); sys.path.insert(0, HOME); sys.path.insert(0, os.path.join(HOME, "apps"))
import factory
import common

WORK = factory.WORK; ST = factory.ST
for d in ("orders", "deliveries", "webhooks", "held", "manual"):
    os.makedirs(os.path.join(ST, d), exist_ok=True)
common.ST = ST; common.APPST = os.path.join(ST, "app_state.json"); common.MANUAL = os.path.join(ST, "manual")
lock = threading.RLock(); inflight = {}; mods = {}
LIVE = {"dir": None, "version": None}


def log(**kw):
    kw["t"] = factory.now()
    with lock:
        open(os.path.join(ST, "log.jsonl"), "a").write(json.dumps(kw, default=str) + "\n")
    print(json.dumps(kw, default=str)[:400], flush=True)


def jload(p, d=None):
    try:
        return json.load(open(p))
    except Exception:
        return d


def jsave(p, o):
    json.dump(o, open(p + ".tmp", "w"), default=str); os.replace(p + ".tmp", p)


def orders():
    return [jload(p) for p in sorted(glob.glob(os.path.join(ST, "orders", "*.order.json")), key=os.path.getmtime)]


def load_live():
    d = LIVE["dir"]
    if not d:
        return None
    if d not in mods:
        s = importlib.util.spec_from_file_location("app_" + LIVE["version"].replace(".", "_"), os.path.join(d, "app.py"))
        m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
        m.ST, m.APPST, m.MANUAL = ST, common.APPST, common.MANUAL
        mods[d] = m
    return mods[d]


HOLD_WAIT = float(os.environ.get("HOLD_WAIT", "25"))


def go_live(vd, ver):
    LIVE.update(dir=vd, version=ver)   # one assignment: new deliveries take the new version, in-flight ones finish on the old
    load_live()
    log(ev="live", version=ver)


def release_hold():
    try:
        os.remove(os.path.join(ST, "HOLD"))
    except FileNotFoundError:
        pass
    for p in sorted(glob.glob(os.path.join(ST, "held", "*.json"))):
        args = jload(p)
        try:
            r = load_live().deliver(args, orders(), {})
            log(ev="held_done", rid=args.get("request_id"), res=r)
            os.rename(p, p + ".done")
        except Exception:
            log(ev="held_err", err=traceback.format_exc()[-800:])


def sweeper():
    """Re-run deliveries that were deferred on a service error."""
    while True:
        time.sleep(20)
        for p in glob.glob(os.path.join(ST, "deliveries", "*.json")):
            d = jload(p)
            if not d or d.get("swept") or "service error" not in d["result"].get("summary", "") or not LIVE["dir"]:
                continue
            try:
                r = load_live().deliver(d["args"], orders(), {})
                if r.get("status") == "handled" or "approval" in r.get("summary", ""):
                    d["swept"] = r; jsave(p, d)
                log(ev="swept", rid=d["args"].get("request_id"), res=r)
            except Exception as e:
                log(ev="sweep_err", err=str(e)[:200])


def describe():
    return {"contract_version": "1", "name": "tenacious-delivery-harness", "version": "2.0.0",
            "harnesses": ["sandbox-factory (template build + rule checks)"], "models": [os.environ.get("HARNESS_MODEL", "claude-haiku-5-5")]}


def submit_order(a):
    oid = a["order_id"]; p = os.path.join(ST, "orders", oid + ".order.json")
    with lock:
        first = not os.path.exists(p)
        if first:
            jsave(p, a)
            if a.get("kind") == "change":
                open(os.path.join(ST, "HOLD"), "w").write(oid)
    if first:
        fn = factory.change_order if a.get("kind") == "change" else factory.new_order
        args = (a, go_live, release_hold) if a.get("kind") == "change" else (a, go_live)
        threading.Thread(target=lambda: _safe(fn, *args), daemon=True).start()
    return {"accepted": True, "product_id": a.get("product_id") or oid, "message": "accepted"}


def _safe(fn, *a):
    try:
        fn(*a)
    except Exception:
        log(ev="factory_crash", err=traceback.format_exc()[-1500:])


def order_status(a):
    return jload(os.path.join(ST, "orders", str(a.get("order_id")) + ".status.json"), {"state": "queued"})


def deliver(a):
    rid = a["request_id"]; p = os.path.join(ST, "deliveries", rid + ".json")
    while True:
        with lock:
            d = jload(p)
            if d:
                return d["result"]
            ev = inflight.get(rid)
            if ev is None:
                ev = inflight[rid] = threading.Event(); mine = True
            else:
                mine = False
        if mine:
            break
        ev.wait(280)
    try:
        t0 = time.time()
        # Change-over: wait for the switch instead of deferring (see relay.py, 2026-12-19).
        if os.path.exists(os.path.join(ST, "HOLD")) and str(a.get("kind", "")).startswith("ticket"):
            while os.path.exists(os.path.join(ST, "HOLD")) and time.time() - t0 < HOLD_WAIT:
                time.sleep(0.2)
            log(ev="deliver_waited_switch", rid=rid, waited=round(time.time() - t0, 2), switched=not os.path.exists(os.path.join(ST, "HOLD")))
        ver = LIVE["version"]
        if True:
            try:
                res = load_live().deliver(a, orders(), {})
            except Exception as e:
                log(ev="deliver_crash", rid=rid, err=traceback.format_exc()[-1500:])
                res = {"status": "deferred", "summary": "Accepted; a service error delayed it, it will be finished shortly."}
        res.setdefault("request_id", rid); res.setdefault("served_by_version", ver)
        jsave(p, {"args": a, "result": res, "version": ver, "secs": round(time.time() - t0, 2), "at": factory.now()})
        log(ev="deliver", rid=rid, ver=ver, status=res.get("status"))
        return res
    finally:
        with lock:
            inflight.pop(rid, None)
        ev.set()


TOOLS = {"describe": lambda a: describe(), "submit_order": submit_order, "order_status": order_status, "deliver": deliver}
SCHEMAS = [{"name": n, "description": n, "inputSchema": {"type": "object"}} for n in TOOLS]


def verify(headers, body, secret):
    if not secret:
        return True
    wid, ts, sig = headers.get("webhook-id"), headers.get("webhook-timestamp"), headers.get("webhook-signature", "")
    if not (wid and ts) or abs(time.time() - int(ts)) > 300:
        return False
    key = base64.b64decode(secret.split("_", 1)[1])
    mac = base64.b64encode(hmac.new(key, ("%s.%s." % (wid, ts)).encode() + body, hashlib.sha256).digest()).decode()
    return any(hmac.compare_digest(mac, s.split(",", 1)[1]) for s in sig.split() if "," in s)


class H(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        self._send(200, {"ok": True, "live_version": LIVE["version"]})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
        if self.path.startswith("/webhook"):
            o = [x for x in orders() if x and x.get("kind") != "change"]
            secret = o[-1]["world"].get("webhook_secret") if o else None
            if not verify(self.headers, body, secret):
                return self._send(401, {"error": "bad signature"})
            wid = self.headers.get("webhook-id") or str(time.time())
            p = os.path.join(ST, "webhooks", wid.replace("/", "_") + ".json")
            with lock:
                if os.path.exists(p):
                    return self._send(200, {"duplicate": True})
                jsave(p, {"state": "received"})
            ev = json.loads(body or b"{}")
            try:
                out = load_live().webhook({"type": ev.get("type"), "body": ev, "webhook_id": wid}, orders())
            except Exception:
                out = {"err": traceback.format_exc()[-500:]}
            jsave(p, {"state": "done", "body": ev, "out": out})
            return self._send(200, {"ok": True})
        front_secret = os.environ.get("FRONTDOOR_WEBHOOK_SECRET")
        if front_secret and not verify(self.headers, body, front_secret):
            return self._send(401, {"error": "bad signature"})
        try:
            m = json.loads(body)
        except Exception:
            return self._send(400, {"error": "bad json"})
        mid, meth = m.get("id"), m.get("method")
        if meth == "initialize":
            return self._send(200, {"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "tenacious-front-door", "version": "2.0.0"}}})
        if meth and meth.startswith("notifications/"):
            self.send_response(202); self.end_headers(); return
        if meth == "tools/list":
            return self._send(200, {"jsonrpc": "2.0", "id": mid, "result": {"tools": SCHEMAS}})
        if meth == "tools/call":
            n = m["params"]["name"]; a = m["params"].get("arguments") or {}
            try:
                out = TOOLS[n](a)
                return self._send(200, {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": json.dumps(out)}], "structuredContent": out}})
            except Exception as e:
                return self._send(200, {"jsonrpc": "2.0", "id": mid, "result": {"isError": True, "content": [{"type": "text", "text": str(e)}]}})
        return self._send(200, {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "unknown method"}})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    threading.Thread(target=sweeper, daemon=True).start()
    port = int(os.environ.get("PORT", "8080"))
    log(ev="start", port=port)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
