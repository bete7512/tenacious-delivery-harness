"""Plant bugs in a copy of an app version and see which checks catch them. Writes checks/mutation_results.json."""
import subprocess, sys, os, json, tempfile, shutil
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src, rules = sys.argv[1], sys.argv[2]
MUT = [
    ("approval limit raised to EUR 999", "APPROVAL_LIMIT = 30000", "APPROVAL_LIMIT = 99900"),
    ("office approval skipped", 'office = cust.startswith("office-")', "office = False"),
    ("spoiled photo check removed", "def has_photo(ticket, text):", "def has_photo(ticket, text):\n    return True"),
    ("duplicate merge removed", "if oid and intents and first and first != tid:", "if False:"),
    ("refund takes the customer's amount", "acts.append({\"op\": \"refund\", \"amount\": min(a, remaining)})", "acts.append({\"op\": \"refund\", \"amount\": remaining})"),
    ("text with no intent still refunds", "    elif not intents:\n", "    elif False:\n"),
    ("allergen pre-check removed (added 2026-12-19)", 'if str(ln.get("item", "")).lower() == meal and declared &', 'if False and declared &'),
    ("world allergen refusal swallowed (added 2026-12-19)", 'if intent == "swap" and "allerg" in str(e.code):', 'if False:'),
    ("reply sign-off dropped", 'body = text.strip() + "\\n\\n" + SIGN', "body = text.strip()"),
]
out = []
for name, a, b in MUT:
    s = open(src).read()
    if a not in s:
        out.append({"mutant": name, "applied": False}); continue
    d = tempfile.mkdtemp(dir=os.path.join(H, "apps"))
    p = os.path.join(d, "app.py"); open(p, "w").write(s.replace(a, b, 1))
    r = subprocess.run([sys.executable, os.path.join(H, "checks/run_checks.py"), p, "--rules", rules, "--repeat", "1"], capture_output=True, text=True)
    caught = [l for l in r.stdout.splitlines() if l.startswith("FAIL")]
    out.append({"mutant": name, "applied": True, "caught": bool(caught), "by": [l.split()[2] for l in caught]})
    shutil.rmtree(d)
    print(name, "CAUGHT" if caught else "MISSED", [l.split()[2] for l in caught])
json.dump(out, open(os.path.join(H, "checks", "mutation_results_%s.json" % rules), "w"), indent=1)
