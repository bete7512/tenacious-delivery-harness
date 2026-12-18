import json, glob, os
H = os.path.dirname(os.path.abspath(__file__)); R = H + "/records"
rows = []
for p in sorted(glob.glob(H + "/state/deliveries/*.json")):
    d = json.load(open(p)); rows.append({"request_id": d["args"].get("request_id"), "kind": d["args"].get("kind"), "virtual_now": d["args"].get("virtual_now"), "payload": d["args"].get("payload"), "served_by_version": d.get("version"), "secs": d.get("secs"), "result": d["result"]})
rows.sort(key=lambda r: (r["virtual_now"] or "", r["request_id"]))
with open(R + "/deliveries.jsonl", "w") as f:
    for r in rows: f.write(json.dumps(r) + "\n")
with open(R + "/questions.jsonl", "w") as f:
    for l in open(H + "/state/qa.jsonl"):
        d = json.loads(l); a = d["a"]
        try: a = json.loads(a)["data"]["reply"]
        except Exception: pass
        f.write(json.dumps({"persona": d["p"], "question": d["q"], "reply": a}) + "\n")
orders = []
for p in sorted(glob.glob(H + "/state/orders/*.order.json")):
    o = json.load(open(p)); o.pop("world", None); orders.append(o)
json.dump(orders, open(R + "/orders.json", "w"), indent=1)
hooks = []
for p in sorted(glob.glob(H + "/state/webhooks/*.json")):
    d = json.load(open(p)); it = d["item"]; hooks.append({"webhook_id": it.get("webhook_id"), "type": it.get("type"), "body": it.get("body"), "state": d.get("state"), "out": d.get("out")})
json.dump(hooks, open(R + "/webhooks.json", "w"), indent=1)
os.system(f"cp {H}/state/app.jsonl {R}/service_calls.jsonl")
print(len(rows), "deliveries;", len(hooks), "webhooks")
