"""Background follow-up: re-runs deferred deliveries that hit a service error, and held ones once a change is live."""
import json, os, glob, time, importlib.util, traceback
H = os.path.dirname(os.path.abspath(__file__)); ST = H + "/state"
def log(**kw):
    kw["t"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    open(ST + "/sweeper.jsonl", "a").write(json.dumps(kw, default=str) + "\n")
mods = {}
def app():
    ver = open(ST + "/live_version").read().strip()
    p = f"{H}/apps/v{ver.replace('.','_')}/app.py"; k = (p, os.path.getmtime(p))
    if k not in mods:
        s = importlib.util.spec_from_file_location("sw" + ver.replace(".", "_"), p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); mods[k] = m
    return mods[k], ver
done = set(json.load(open(ST + "/sweeper_done.json"))) if os.path.exists(ST + "/sweeper_done.json") else set()
while not os.path.exists(ST + "/STOP"):
    orders = [json.load(open(p)) for p in sorted(glob.glob(ST + "/orders/*.order.json"), key=os.path.getmtime)]
    todo = []
    for p in glob.glob(ST + "/deliveries/*.json"):
        d = json.load(open(p)); rid = d["args"]["request_id"]
        if rid in done: continue
        summ = d["result"].get("summary", "")
        if "internal error" in summ or "service error" in summ or (d.get("held") and not os.path.exists(ST + "/HOLD")):
            todo.append((d["args"].get("virtual_now", ""), rid, d["args"]))
    for m in glob.glob(ST + "/manual/*.json"):
        rid = os.path.basename(m)[:-5]
        if rid in done or rid.startswith("schedule"): continue
        dp = ST + "/deliveries/%s.json" % rid
        if os.path.exists(dp): todo.append((json.load(open(dp))["args"].get("virtual_now", ""), rid, json.load(open(dp))["args"]))
    for _, rid, args in sorted(todo):
        try:
            a, ver = app()
            r = a.deliver(args, orders, {})
            if r.get("status") == "handled" or "approval" in r.get("summary", ""):
                done.add(rid); json.dump(sorted(done), open(ST + "/sweeper_done.json", "w"))
                if os.path.exists(ST + "/manual/%s.json" % rid): os.rename(ST + "/manual/%s.json" % rid, ST + "/manual/%s.json.done" % rid)
            log(rid=rid, ver=ver, res=r)
        except Exception as e:
            log(rid=rid, err=str(e)[:300])
    time.sleep(20)
