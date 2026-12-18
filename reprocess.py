import json, sys, os, glob, importlib.util
HOME = os.path.dirname(os.path.abspath(__file__))
ver = open(HOME + "/state/live_version").read().strip()
spec = importlib.util.spec_from_file_location("app", f"{HOME}/apps/v{ver.replace('.','_')}/app.py")
app = importlib.util.module_from_spec(spec); spec.loader.exec_module(app)
orders = [json.load(open(p)) for p in sorted(glob.glob(HOME + "/state/orders/*.order.json"), key=os.path.getmtime)]
ids = sys.argv[1:] or [os.path.basename(p)[:-5] for p in glob.glob(HOME + "/state/manual/*.json")]
for tid in ids:
    if tid.startswith("schedule"):
        continue
    d = json.load(open(f"{HOME}/state/deliveries/{tid}.json"))
    os.rename(f"{HOME}/state/manual/{tid}.json", f"{HOME}/state/manual/{tid}.json.old") if os.path.exists(f"{HOME}/state/manual/{tid}.json") else None
    try:
        r = app.deliver(d["args"], orders, {})
    except Exception as e:
        r = {"crash": str(e)}
    print(tid, json.dumps(r)[:300])
