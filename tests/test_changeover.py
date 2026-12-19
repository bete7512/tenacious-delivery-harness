"""Change-over test (2026-12-19): tickets that arrive while a change ships are answered by the
new version after the switch, never "deferred". Runs the sandbox front door in-process with stub apps."""
import os, sys, tempfile, threading, time, json
W = tempfile.mkdtemp(); os.environ["SIMHOURS_WORKDIR"] = W; os.environ["HOLD_WAIT"] = "10"
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(HERE), "sandbox"))
import serve


def stub(ver):
    d = os.path.join(W, "v" + ver); os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "app.py"), "w").write(
        "def deliver(a, o, i):\n    return {'status': 'handled', 'summary': 'rules of %s'}\n" % ver)
    return d


serve.go_live(stub("1.0.0"), "1.0.0")
r0 = serve.deliver({"request_id": "before", "kind": "ticket.created", "payload": {}})
open(os.path.join(serve.ST, "HOLD"), "w").write("change-1")          # change order arrives
out = {}
ths = [threading.Thread(target=lambda i=i: out.__setitem__(i, serve.deliver({"request_id": "during-%d" % i, "kind": "ticket.created", "payload": {}}))) for i in range(5)]
[t.start() for t in ths]
time.sleep(1.5)                                                        # build + gate time
serve.go_live(stub("1.1.0"), "1.1.0"); serve.release_hold()            # switch
[t.join() for t in ths]
t0 = time.time()
r2 = serve.deliver({"request_id": "after", "kind": "ticket.created", "payload": {}})
assert r0["served_by_version"] == "1.0.0"
for i, r in out.items():
    assert r["status"] == "handled", r
    assert r["served_by_version"] == "1.1.0", r
assert r2["served_by_version"] == "1.1.0" and time.time() - t0 < 1
print(json.dumps({"before": r0["served_by_version"], "during": sorted({r["served_by_version"] for r in out.values()}),
                  "during_status": sorted({r["status"] for r in out.values()}), "after": r2["served_by_version"]}))
print("PASS change-over: 0 deferred, all tickets during the switch served by the new version")
