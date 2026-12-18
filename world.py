"""CLI for the world's tools. usage: world.py [--app] [--order ORDER_ID] tool '{json}' | world.py --list"""
import json, os, sys, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mcpc import Client
HOME = os.path.dirname(os.path.abspath(__file__))
a = sys.argv[1:]
app = "--app" in a; a = [x for x in a if x != "--app"]
orders = [json.load(open(p)) for p in sorted(glob.glob(HOME + "/state/orders/*.order.json"), key=os.path.getmtime)]
o = [x for x in orders if x.get("kind") != "change"][-1]
w = o["world"]
c = Client(w["mcp_url"], w["app_token"] if app else w["factory_token"])
if a[0] == "--list":
    for t in c.list_tools(): print(json.dumps(t)); print()
else:
    print(json.dumps(c.call(a[0], json.loads(a[1]) if len(a) > 1 else {}, timeout=120), indent=1))
