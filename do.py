"""Run an app action by hand with the live token: do.py '{"op":"refund",...}'  or do.py reply TID 'text' status"""
import json, sys, os, glob, importlib.util
HOME = os.path.dirname(os.path.abspath(__file__))
ver = open(HOME + "/state/live_version").read().strip()
spec = importlib.util.spec_from_file_location("app", f"{HOME}/apps/v{ver.replace('.','_')}/app.py")
app = importlib.util.module_from_spec(spec); spec.loader.exec_module(app)
orders = [json.load(open(p)) for p in sorted(glob.glob(HOME + "/state/orders/*.order.json"), key=os.path.getmtime)]
if sys.argv[1] == "reply":
    app.reply(orders, sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else "manual")
    print("ok")
elif sys.argv[1] == "approval":
    a = json.loads(sys.argv[2]); print(app.request_approval(orders, a.pop("channel"), a["ticket_id"], a["amount"], a.pop("reason"), a))
else:
    print(json.dumps(app.execute(json.loads(sys.argv[1]), orders), indent=1))
