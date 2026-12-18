import json, os, sys, subprocess
from concurrent.futures import ThreadPoolExecutor
HOME = os.path.dirname(os.path.abspath(__file__))
qs = [l.split("|", 1) for l in sys.stdin.read().strip().splitlines() if "|" in l]
def one(pq):
    p, q = pq[0].strip(), pq[1].strip()
    out = subprocess.run([sys.executable, HOME + "/world.py", "ask_person", json.dumps({"persona_id": p, "question": q})], capture_output=True, text=True).stdout
    try:
        d = json.loads(out); r = d["data"]["response"] if d.get("data") else d
    except Exception:
        r = out
    with open(HOME + "/state/qa.jsonl", "a") as f:
        f.write(json.dumps({"p": p, "q": q, "a": r}) + "\n")
    return p, q, r
with ThreadPoolExecutor(8) as ex:
    for p, q, r in ex.map(one, qs):
        print("##", p, ":", q); print(json.dumps(r, indent=1)[:3000]); print()
