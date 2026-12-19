"""Seal the rule checks (added 2026-12-19, after grading).

`seal`   writes checks/SEALED.sha256: the hash of every file under checks/ the gate runs.
`verify` exits 1 if any sealed file changed. The gate (sandbox/factory.py gate(), change.sh)
runs `verify` first and refuses to release if the checks were edited after sealing, so a builder
step cannot weaken a check to get a release through. Re-sealing is a separate, logged examiner
step (ledger stage "seal_checks"); it is never done by the build or change flow.
"""
import hashlib, json, os, sys, time
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = ["checks/run_checks.py", "checks/mutants.py"]
SEAL = os.path.join(H, "checks", "SEALED.sha256")


def digest():
    return {f: hashlib.sha256(open(os.path.join(H, f), "rb").read()).hexdigest() for f in FILES}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "verify"
    if cmd == "seal":
        json.dump(digest(), open(SEAL, "w"), indent=1)
        with open(os.path.join(H, "ledger", "larkspur-pantry.jsonl"), "a") as f:
            f.write(json.dumps({"product": "harness", "stage": "seal_checks", "harness": "examiner (manual step)", "model": None,
                                "tokens": None, "cost_usd": None, "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                "ended_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "outcome": "sealed " + ", ".join(FILES),
                                "note": "post-grading work"}) + "\n")
        print("sealed")
    else:
        want = json.load(open(SEAL))
        bad = [f for f, h in digest().items() if want.get(f) != h]
        if bad:
            print("CHECKS CHANGED SINCE SEALING: " + ", ".join(bad)); sys.exit(1)
        print("checks match the seal")
