import json, os, sys, time, subprocess
H = os.path.dirname(os.path.abspath(__file__))
qs = [l.split("|", 1) for l in open(sys.argv[1]).read().strip().splitlines()]
for p, q in qs:
    for i in range(30):
        out = subprocess.run([sys.executable, H + "/world.py", "ask_person", json.dumps({"persona_id": p, "question": q})], capture_output=True, text=True).stdout
        try:
            d = json.loads(out); rep = d["data"]["reply"]
        except Exception:
            time.sleep(20); continue
        with open(H + "/state/qa.jsonl", "a") as f:
            f.write(json.dumps({"p": p, "q": q, "a": rep}) + "\n")
        print(p, "|", rep, flush=True); break
