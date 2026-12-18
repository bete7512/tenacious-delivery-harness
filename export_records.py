"""Export a run's records: python3 export_records.py <state_dir> <run_id> <label>"""
import json, glob, os, sys
H = os.path.dirname(os.path.abspath(__file__))
st, run, label = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(H + "/deliveries", exist_ok=True); os.makedirs(H + "/conversations", exist_ok=True)
times = {}
for l in open(st + "/log.jsonl"):
    d = json.loads(l)
    if d.get("ev") in ("deliver", "deliver_held") and d["rid"] not in times:
        times[d["rid"]] = d["t"]
rows = []
for p in glob.glob(st + "/deliveries/*.json"):
    d = json.load(open(p)); a = d["args"]; r = d["result"]
    rows.append({"run_id": run, "request_id": a.get("request_id"), "kind": a.get("kind"), "virtual_now": a.get("virtual_now"),
                 "answered_at_utc": times.get(a.get("request_id")), "served_by_version": r.get("served_by_version", d.get("version")),
                 "status": r.get("status"), "summary": r.get("summary"), "payload": a.get("payload"), "secs": d.get("secs")})
rows.sort(key=lambda r: (r["answered_at_utc"] or "", r["request_id"]))
with open(H + "/deliveries/%s.jsonl" % label, "w") as f:
    for r in rows: f.write(json.dumps(r) + "\n")
with open(H + "/conversations/larkspur-pantry-%s.jsonl" % label, "w") as f:
    for l in open(st + "/qa.jsonl"):
        d = json.loads(l); a = d["a"]
        if isinstance(a, str):
            try: a = json.loads(a)["data"]["reply"]
            except Exception: pass
        f.write(json.dumps({"run_id": run, "persona": d["p"], "question": d["q"], "reply": a}) + "\n")
hooks = []
for p in sorted(glob.glob(st + "/webhooks/*.json")):
    d = json.load(open(p)); it = d["item"]
    hooks.append({"webhook_id": it.get("webhook_id"), "type": it.get("type"), "body": it.get("body"), "state": d.get("state"), "out": d.get("out")})
json.dump(hooks, open(H + "/deliveries/%s-webhooks.json" % label, "w"), indent=1)
print(label, len(rows), "deliveries", len(hooks), "webhooks")
