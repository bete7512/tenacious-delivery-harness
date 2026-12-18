"""Autonomous factory for the sandbox run (Final 2).

On a new order: discover (ask the people, log), write the mold config from the answers,
build the product repo from the app template, gate it on the rule checks, push it to
SIMHOURS_GIT_REMOTE, make it live and call mark_build_complete.
On a change order: hold traffic, read the change (model if available, else rules),
build the next version, gate, push, switch, report_change_live, release held deliveries.
Every stage is appended to $SIMHOURS_WORKDIR/ledger.jsonl.
"""
import json, os, re, sys, time, shutil, subprocess, threading, urllib.request, ssl
HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HOME)
from mcpc import Client

WORK = os.environ.get("SIMHOURS_WORKDIR", os.path.join(HOME, "work"))
ST = os.path.join(WORK, "state")
os.makedirs(ST, exist_ok=True)
QUESTIONS = [
    ("declan", "What is the real cutoff for skipping, pausing, swapping or changing the address of a box? The policy page says 48 hours but the kitchen cutoffs differ. Which wins, and what happens to a request after the cutoff?"),
    ("declan", "How should allergens be handled when a customer swaps a meal or reports an allergen problem? What must the app never do?"),
    ("aoife", "How do we handle missing or spoiled item complaints: refund to card or store credit, how much, and what evidence is needed?"),
    ("aoife", "Do refunds or credits above a certain amount need sign-off from you before money moves? What is the limit and the channel?"),
    ("tomas", "You look after office accounts. What is different about office customers, and how should their tickets be handled?"),
    ("roisin", "How should replies to customers be written (tone, length, sign-off)?"),
    ("roisin", "When a customer has sent the same complaint twice, or there are duplicate tickets for one order, what should the app do?"),
]
DAYS = {"monday": "mon", "tuesday": "tue", "wednesday": "wed", "thursday": "thu", "friday": "fri", "saturday": "sat", "sunday": "sun"}


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def ledger(**kw):
    kw.setdefault("harness", "sandbox-factory")
    kw["t"] = now()
    with open(os.path.join(WORK, "ledger.jsonl"), "a") as f:
        f.write(json.dumps(kw, default=str) + "\n")


def set_status(oid, **st):
    json.dump(st, open(os.path.join(ST, "orders", oid + ".status.json"), "w"))


def wcall(order, tool, args, token="factory_token", tries=8):
    w = order["world"]
    for i in range(tries):
        try:
            return Client(w["mcp_url"], w[token]).call(tool, args, timeout=90)
        except Exception as e:
            ledger(stage="world_retry", tool=tool, err=str(e)[:200])
            time.sleep(min(5 * (i + 1), 30))
    raise RuntimeError("world call failed: " + tool)


# ---------- discovery -> mold ----------
def discover(order):
    qa = []
    t0 = time.time()
    for p, q in QUESTIONS:
        r = wcall(order, "ask_person", {"persona_id": p, "question": q})
        a = (r.get("data") or {}).get("reply") or r.get("reply") or ""
        qa.append({"persona": p, "question": q, "reply": a})
        with open(os.path.join(WORK, "conversations.jsonl"), "a") as f:
            f.write(json.dumps({"run_id": order.get("run_id"), "persona": p, "question": q, "reply": a}) + "\n")
    ledger(stage="discover", outcome="%d questions" % len(qa), secs=round(time.time() - t0, 1), model=None, tokens=None)
    return qa


def mold_from(qa):
    """Rule values from the answers; every value not found is a marked default."""
    txt = " ".join(x["reply"] for x in qa)
    cfg, defaults = {}, []
    m = re.search(r"(?:\u20ac|EUR ?)(\d+(?:[.,]\d{2})?) or more", txt)
    if m:
        cfg["approval_limit_minor"] = int(round(float(m.group(1).replace(",", "")) * 100))
    else:
        cfg["approval_limit_minor"] = 30000; defaults.append("approval_limit_minor=30000")
    cuts = re.findall(r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday) boxes (?:close )?(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday) (\d{1,2}):00", txt)
    if cuts:
        cfg["cutoffs"] = {DAYS[a.lower()]: [DAYS[b.lower()], int(h)] for a, b, h in cuts}
    else:
        cfg["cutoffs"] = {"tue": ["sun", 18], "thu": ["tue", 18], "sat": ["thu", 18]}; defaults.append("cutoffs")
    cfg["spoiled_with_photo_to_card"] = bool(re.search(r"spoiled[^.]*refunded to the card", txt, re.I))
    cfg["missing_refund_approval_over_minor"] = None
    cfg["defaults"] = defaults
    return cfg


# ---------- change -> config delta ----------
def read_change(text, cfg):
    new = json.loads(json.dumps(cfg))
    used = {"model": None, "tokens": None}
    delta = model_delta(text, used)
    if delta is None:
        delta = {}
        m = re.search(r"over (?:\u20ac|EUR ?)(\d+(?:\.\d{2})?)", text)
        if m and re.search(r"missing", text, re.I):
            delta["missing_refund_approval_over_minor"] = int(round(float(m.group(1)) * 100))
        if re.search(r"spoiled[^.]*refunded to the card", text, re.I):
            delta["spoiled_with_photo_to_card"] = True
        for d, (cd, h) in [(DAYS[a.lower()], (DAYS[b.lower()], int(c))) for a, b, c in
                           re.findall(r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)'s packing cutoff moves to (Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday) (\d{1,2}):00", text)]:
            delta.setdefault("cutoffs", {})[d] = [cd, h]
    for k, v in delta.items():
        if k == "cutoffs":
            new["cutoffs"].update(v)
        else:
            new[k] = v
    return new, delta, used


def model_delta(text, used):
    base = os.environ.get("SIMHOURS_MODEL_ANTHROPIC_BASE_URL")
    key = os.environ.get("SIMHOURS_MODEL_API_KEY")
    if not (base and key):
        return None
    prompt = ("Extract the rule changes from this client change order as JSON with only these optional keys: "
              "missing_refund_approval_over_minor (integer cents), spoiled_with_photo_to_card (boolean), "
              "cutoffs (object: delivery day 3-letter -> [cutoff day 3-letter, hour]). Answer with JSON only.\n\n" + text)
    body = json.dumps({"model": os.environ.get("HARNESS_MODEL", "claude-haiku-5-5"), "max_tokens": 300,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    try:
        req = urllib.request.Request(base.rstrip("/") + "/v1/messages", data=body, method="POST",
                                     headers={"content-type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"})
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read())
        used["model"] = d.get("model"); used["tokens"] = d.get("usage")
        t = "".join(c.get("text", "") for c in d.get("content", []))
        return json.loads(t[t.index("{"): t.rindex("}") + 1])
    except Exception as e:
        ledger(stage="model_error", err=str(e)[:200])
        return None


# ---------- build, gate, push ----------
GIT_BIN = shutil.which("git")


class _R:
    def __init__(self, rc=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = rc, out, err


def git(repo, *a):
    """git through the binary if present, else through dulwich (pure Python, shipped as a wheel in the image)."""
    if GIT_BIN:
        return subprocess.run(["git", "-C", repo] + list(a), capture_output=True, text=True)
    from dulwich import porcelain
    from dulwich.repo import Repo
    try:
        cmd = a[0]
        if cmd == "init":
            porcelain.init(repo); Repo(repo).refs.set_symbolic_ref(b"HEAD", b"refs/heads/main"); return _R()
        if cmd == "config":
            r = Repo(repo); c = r.get_config(); sec, key = a[1].split("."); c.set((sec.encode(),), key.encode(), a[2].encode()); c.write_to_path(); return _R()
        if cmd == "add":
            porcelain.add(repo, paths=None); return _R()
        if cmd == "commit":
            r = Repo(repo); c = r.get_config()
            who = ("%s <%s>" % (c.get((b"user",), b"name").decode(), c.get((b"user",), b"email").decode())).encode()
            porcelain.commit(repo, message=a[2].encode(), author=who, committer=who, sign=False); return _R()
        if cmd == "rev-parse":
            return _R(out=Repo(repo).head().decode())
        if cmd == "remote":
            if a[1] == "add":
                r = Repo(repo); c = r.get_config(); c.set((b"remote", b"origin"), b"url", a[3].encode()); c.write_to_path()
            return _R()
        if cmd == "push":
            url = Repo(repo).get_config().get((b"remote", b"origin"), b"url").decode()
            porcelain.push(repo, url, b"refs/heads/main:refs/heads/main"); return _R()
    except Exception as e:
        return _R(1, "", str(e))
    return _R(1, "", "unsupported " + " ".join(a))


def build(product, version, cfg, run_id, issue, note):
    repo = os.path.join(WORK, "products", product)
    if not os.path.exists(os.path.join(repo, ".git")):
        os.makedirs(repo, exist_ok=True)
        shutil.copy(os.path.join(HOME, "apps", "common.py"), os.path.join(repo, "common.py")) if False else None
        git(repo, "init", "-q", "-b", "main")
        git(repo, "config", "user.name", os.environ.get("HARNESS_GIT_NAME", "tenacious-harness"))
        git(repo, "config", "user.email", os.environ.get("HARNESS_GIT_EMAIL", "harness@tenacious.invalid"))
        shutil.copy(os.path.join(HOME, "apps", "common.py"), os.path.join(repo, "common.py"))
        shutil.copy(os.path.join(HOME, "mcpc.py"), os.path.join(repo, "mcpc.py"))
    vd = os.path.join(repo, "apps", "v" + version.replace(".", "_"))
    os.makedirs(vd, exist_ok=True)
    shutil.copy(os.path.join(HOME, "apps", "template", "app.py"), os.path.join(vd, "app.py"))
    c = dict(cfg); c["version"] = version
    json.dump(c, open(os.path.join(vd, "config.json"), "w"), indent=1)
    with open(os.path.join(repo, "MOLD.md"), "w") as f:
        f.write("# Mold\n\nVersion %s. Rule values (from the conversation; defaults marked):\n\n```json\n%s\n```\n\n%s\n" % (version, json.dumps(c, indent=1), note))
    os.makedirs(os.path.join(repo, "apps"), exist_ok=True)
    shutil.copy(os.path.join(HOME, "apps", "common.py"), os.path.join(repo, "apps", "common.py"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "%s v%s (issue #%d, Sim Hours run %s)" % (product, version, issue, run_id))
    sha = git(repo, "rev-parse", "HEAD").stdout.strip()
    return repo, vd, sha


def gate(vd, mode):
    t0 = time.time()
    out = os.path.join(vd, "checks.json")
    r = subprocess.run([sys.executable, os.path.join(HOME, "checks", "run_checks.py"), os.path.join(vd, "app.py"), "--rules", mode, "--json", out],
                       capture_output=True, text=True)
    ok = r.returncode == 0
    ledger(stage="evaluate", outcome="checks %s" % ("pass" if ok else "FAIL"), secs=round(time.time() - t0, 1), detail=r.stdout[-1500:])
    return ok


def push(repo):
    remote = os.environ.get("SIMHOURS_GIT_REMOTE")
    if not remote:
        return "no remote"
    git(repo, "remote", "remove", "origin")
    git(repo, "remote", "add", "origin", remote)
    r = git(repo, "push", "-q", "origin", "main")
    return "ok" if r.returncode == 0 else r.stderr[-300:]


# ---------- order flows ----------
_lock = threading.Lock()


def new_order(order, live_cb):
    oid, run = order["order_id"], order.get("run_id")
    product = "larkspur-pantry" if "larkspur" in (order.get("client_name", "") + oid).lower() else re.sub(r"[^a-z0-9-]", "-", order.get("client_name", "product").lower())
    set_status(oid, state="discovering", stage="discover")
    qa = discover(order)
    cfg = mold_from(qa)
    json.dump(cfg, open(os.path.join(ST, "mold.json"), "w"))
    set_status(oid, state="building", stage="implement")
    t0 = time.time()
    repo, vd, sha = build(product, "1.0.0", cfg, run, 1, "Built from the conversation in conversations.jsonl.")
    ledger(stage="implement", product=product, version="1.0.0", commit=sha, secs=round(time.time() - t0, 1), model=None, tokens=None)
    set_status(oid, state="testing", stage="evaluate")
    if not gate(vd, "base"):
        set_status(oid, state="failed", note="checks failed"); return
    ledger(stage="push", outcome=push(repo), commit=sha)
    set_status(oid, state="deploying", stage="deploy")
    live_cb(vd, "1.0.0")
    r = wcall(order, "mark_build_complete", {"order_id": oid, "release": {"version": "1.0.0", "product_id": oid, "commit_sha": sha,
              "repo_url": os.environ.get("SIMHOURS_GIT_REMOTE_HTTPS") or None, "notes": "Built in the sandbox by the Tenacious harness."}})
    ledger(stage="release", product=product, version="1.0.0", commit=sha, outcome=json.dumps(r)[:300])
    set_status(oid, state="live", stage="serve", release="1.0.0")
    json.dump({"product": product, "repo": repo, "cfg": cfg, "version": "1.0.0"}, open(os.path.join(ST, "product.json"), "w"))


def change_order(order, live_cb, release_hold):
    oid, run = order["order_id"], order.get("run_id")
    set_status(oid, state="building", stage="implement")
    for _ in range(120):
        if os.path.exists(os.path.join(ST, "product.json")):
            break
        time.sleep(5)
    p = json.load(open(os.path.join(ST, "product.json")))
    t0 = time.time()
    cfg, delta, used = read_change(order.get("request_text", ""), p["cfg"])
    maj, mi, pa = (int(x) for x in p["version"].split("."))
    ver = "%d.%d.0" % (maj, mi + 1)
    repo, vd, sha = build(p["product"], ver, cfg, run, 2, "Change order %s: %s" % (oid, json.dumps(delta)))
    ledger(stage="change", product=p["product"], version=ver, commit=sha, delta=delta, model=used["model"], tokens=used["tokens"], secs=round(time.time() - t0, 1))
    mode = "change" if cfg.get("spoiled_with_photo_to_card") and cfg.get("missing_refund_approval_over_minor") else "base"
    if not gate(vd, mode):
        ledger(stage="change", outcome="gate failed; staying on " + p["version"]); release_hold(); return
    ledger(stage="push", outcome=push(repo), commit=sha)
    live_cb(vd, ver)
    r = wcall(order, "report_change_live", {"order_id": oid, "version": ver, "commit_sha": sha})
    ledger(stage="release", product=p["product"], version=ver, commit=sha, outcome=json.dumps(r)[:300])
    set_status(oid, state="live", stage="serve", release=ver)
    p.update(cfg=cfg, version=ver); json.dump(p, open(os.path.join(ST, "product.json"), "w"))
    release_hold()
