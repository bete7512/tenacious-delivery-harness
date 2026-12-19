"""Measure the two routes for a change order (added 2026-12-19, after grading).

Route "config": the sandbox factory reads the change text with rules (factory.route_change), writes a new
config.json for the app template, and gates it on the sealed checks. No code is written.
Route "code": what the relay harness did in run 3: a builder (Claude Code) wrote apps/v2_1_0/app.py by hand
before the run, and change.sh gates and ships it.
Both run here on the recorded change order (orders/run3-larkspur-change-1.order.json). Results go to
ledger/routing.jsonl and are printed. The model route of route_change is not measured: no model gateway here.
"""
import json, os, subprocess, sys, tempfile, time
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W = tempfile.mkdtemp(); os.environ["SIMHOURS_WORKDIR"] = W
sys.path.insert(0, os.path.join(H, "sandbox")); sys.path.insert(0, H)
import factory

text = json.load(open(os.path.join(H, "orders", "run3-larkspur-change-1.order.json")))["request_text"]
base = {"approval_limit_minor": 30000, "cutoffs": {"tue": ["sun", 18], "thu": ["tue", 18], "sat": ["thu", 18]},
        "spoiled_with_photo_to_card": False, "missing_refund_approval_over_minor": None, "defaults": []}
want = {"missing_refund_approval_over_minor": 2000, "spoiled_with_photo_to_card": True, "cutoffs": {"thu": ["tue", 12]}}
rows = []

# config route
t0 = time.time()
cfg, delta, used = factory.read_change(text, base)
t_read = time.time() - t0
d = os.path.join(W, "cand"); os.makedirs(d)
open(os.path.join(d, "app.py"), "w").write(open(os.path.join(H, "apps", "template", "app.py")).read())
c = dict(cfg); c["version"] = "2.1.0"; json.dump(c, open(os.path.join(d, "config.json"), "w"))
t1 = time.time()
g = subprocess.run([sys.executable, os.path.join(H, "checks", "run_checks.py"), os.path.join(d, "app.py"), "--rules", "change"], capture_output=True, text=True)
t_gate = time.time() - t1
rows.append({"route": "config", "delta_correct": delta == want, "delta": delta, "read_secs": round(t_read, 4),
             "gate_secs": round(t_gate, 2), "gate": "pass" if g.returncode == 0 else "fail",
             "checks_passed": g.stdout.count("PASS"), "checks_failed": g.stdout.count("FAIL"),
             "code_written_by_builder": 0, "model_tokens": 0, "cost_usd": 0})

# code route
t1 = time.time()
g2 = subprocess.run([sys.executable, os.path.join(H, "checks", "run_checks.py"), os.path.join(H, "apps", "v2_1_0", "app.py"), "--rules", "change"], capture_output=True, text=True)
rows.append({"route": "code", "gate_secs": round(time.time() - t1, 2), "gate": "pass" if g2.returncode == 0 else "fail",
             "checks_passed": g2.stdout.count("PASS"), "checks_failed": g2.stdout.count("FAIL"),
             "code_written_by_builder": "apps/v2_1_0/app.py, written before run 3 (ledger: implement v2.1.0, about 1 min)",
             "model_tokens": "not metered (Claude Code session)", "cost_usd": "not metered"})

route_log = [json.loads(l) for l in open(os.path.join(W, "ledger.jsonl")) if '"route"' in l]
stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
with open(os.path.join(H, "ledger", "routing.jsonl"), "a") as f:
    for r in rows:
        f.write(json.dumps(dict(r, measured_utc=stamp, change_order="larkspur-change-1", note="post-grading measurement")) + "\n")
    for r in route_log:
        f.write(json.dumps(dict(r, measured_utc=stamp, note="route decision logged by factory.route_change")) + "\n")
print(json.dumps(rows, indent=1)); print(json.dumps(route_log, indent=1))
