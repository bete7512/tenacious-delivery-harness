"""Shared helpers for the Larkspur box desk app versions."""
import json, os, re, time, threading, datetime as dt, sys
from zoneinfo import ZoneInfo
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from mcpc import Client

ST = os.path.join(os.path.dirname(HERE), "state")
APPST = os.path.join(ST, "app_state.json")
MANUAL = os.path.join(ST, "manual")
os.makedirs(MANUAL, exist_ok=True)
TZ = ZoneInfo("Europe/Dublin")
SIGN = "The Larkspur Pantry team"
lock = threading.RLock()
_clients = {}


def alog(**kw):
    kw["t"] = time.strftime("%H:%M:%S", time.gmtime())
    with lock:
        with open(os.path.join(ST, "app.jsonl"), "a") as f:
            f.write(json.dumps(kw, default=str) + "\n")


def world(orders):
    o = [x for x in orders if x.get("kind") != "change"][-1]
    return o["world"]


def client(orders):
    w = world(orders)
    k = (w["mcp_url"], w["app_token"])
    if k not in _clients:
        _clients[k] = Client(w["mcp_url"], w["app_token"])
    return _clients[k]


class WorldErr(Exception):
    def __init__(self, code, resp):
        super().__init__(code)
        self.code, self.resp = code, resp


def call(orders, tool, args, budget=35):
    """Call a live service tool; retry transient errors; return response dict or raise WorldErr."""
    t0, n = time.time(), 0
    while True:
        n += 1
        try:
            out = client(orders).call(tool, args, timeout=30)
            d = out.get("data") or {}
            resp = d.get("response", d)
            st = d.get("status")
            alog(ev="call", tool=tool, args=args, status=st, resp=resp)
            if st == "error":
                code = (resp or {}).get("error") if isinstance(resp, dict) else str(resp)
                if code in ("unavailable", "service_unavailable", "timeout", "brownout", "busy", "rate_limited",
                            "internal", "internal_error", "503", "temporarily_unavailable") and time.time() - t0 < budget:
                    time.sleep(min(2 * n, 6))
                    continue
                raise WorldErr(code, resp)
            if out.get("error") and not d:
                raise WorldErr(str(out.get("error")), out)
            return resp
        except WorldErr:
            raise
        except Exception as e:
            alog(ev="call_exc", tool=tool, err=str(e)[:500])
            if time.time() - t0 < budget:
                time.sleep(min(2 * n, 6))
                continue
            raise WorldErr("transport", str(e))


def load_state():
    with lock:
        try:
            return json.load(open(APPST))
        except Exception:
            return {"pending": {}, "done_approvals": [], "by_order_intent": {}, "tickets": {}, "events": []}


def save_state(s):
    with lock:
        tmp = APPST + ".tmp"
        json.dump(s, open(tmp, "w"), indent=1, default=str)
        os.replace(tmp, APPST)


def parse_now(v):
    d = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
    return d.astimezone(TZ)


DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
CUTOFF = {"tue": ("sun", 18), "thu": ("tue", 18), "sat": ("thu", 18)}
CUTOFF_V11 = {"tue": ("sun", 18), "thu": ("tue", 12), "sat": ("thu", 18)}


def next_box(now_local, day, extra_weeks=0, cutoffs=None):
    """The next delivery date (local date) on `day` whose packing cutoff has not passed."""
    day = (day or "").lower()[:3]
    if day not in DAYS:
        return None
    di = DAYS.index(day)
    cday, chour = (cutoffs or CUTOFF).get(day, (DAYS[(di - 2) % 7], 18))
    d0 = now_local.date()
    for k in range(0, 21):
        cand = d0 + dt.timedelta(days=k)
        if cand.weekday() != di or cand < d0:
            continue
        # cutoff before cand
        back = (di - DAYS.index(cday)) % 7 or 7
        cut = dt.datetime.combine(cand - dt.timedelta(days=back), dt.time(chour, 0), TZ)
        if now_local < cut:
            return cand + dt.timedelta(weeks=extra_weeks)
    return None


def iso_week(d):
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def money(minor):
    return "\u20ac%.2f" % (minor / 100.0)


def find_key(obj, names):
    """Search a nested dict/list for the first value under any of the keys."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in names and v not in (None, "", []):
                return v
        for v in obj.values():
            r = find_key(v, names)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, names)
            if r is not None:
                return r
    return None
