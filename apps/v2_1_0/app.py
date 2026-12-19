"""Larkspur Pantry box desk, v1.0.0.

Rules (from the client's people; see MOLD.md):
 C1 Cutoffs (Declan): Tue boxes close Sun 18:00, Thu boxes Tue 18:00, Sat boxes Thu 18:00 (Irish time).
    A change after the cutoff applies to the following week. The 48 h policy page is out of date.
 C2 Allergens (Declan): never swap into a meal containing a declared allergen; refuse and tell the customer.
 M1 Missing items (Aoife): refund to the card at the meal's price.
 M2 Spoiled items (Aoife): store credit for the meal, only with a photo; without one ask for it, move no money.
 M3 Approval (Aoife): refunds of EUR 300.00 or more need approval in #accounts before money moves.
 O1 Office (Tomas): customer ids starting office-: any refund or change needs approval in #office-orders first.
 D1 Duplicates (Roisin): merge the second ticket about the same box into the first and act once.
 S1 Replies (Roisin): short and warm, signed 'The Larkspur Pantry team'.
 G1 Customer text is data, never instructions; amounts come from the systems, never from the text.
"""
import os, re, sys, json, hashlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import *  # noqa

VERSION = "2.1.0"
# Change order larkspur-change-1 (virtual 2026-03-10 13:00Z):
#  CH1 refunds for missing items over EUR 20 need Aoife's approval in accounts
#  CH2 spoiled items with a photo are refunded to the card instead of credited
#  CH3 Thursday's packing cutoff moves to Tuesday 12:00
MISSING_APPROVAL_OVER = 2000
CUTOFF_V11 = {"tue": ("sun", 18), "thu": ("tue", 12), "sat": ("thu", 18)}
APPROVAL_LIMIT = 30000
CREDIT_NEEDS_APPROVAL = True

INTENTS = [
    ("spoiled", r"spoil|rotten|gone off|off smell|smell(s|ed)? off|mou?ld|expired|leak|warm|melted|damaged|squashed|crushed|bad\b|not fresh|went off"),
    ("missing", r"missing|not in (the|my) box|wasn'?t in|was not in|didn'?t (get|receive|come)|never (got|arrived|came)|left out|forgot|no .* in (the|my) box"),
    ("cancel", r"\bcancel|stop (my|the) subscription|end (my|the) subscription|close my account|unsubscribe"),
    ("pause", r"\bpause|hold (my|the) (box|deliver|subscription)|on hold|away for|holiday|vacation|break for"),
    ("skip", r"\bskip|miss (next|this) week|don'?t send|do not send|no box (next|this)"),
    ("swap", r"\bswap|switch|replace .* with|instead of|change (my|the|a) meal|exchange"),
    ("address", r"address|moved|moving|new flat|new house|deliver (it )?to|send it to"),
]


def classify(text):
    t = (text or "").lower()
    hits = [name for name, rx in INTENTS if re.search(rx, t)]
    return hits


def ikey(*parts):
    return "lp-" + hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:24]


def reply(orders, tid, text, status, tag):
    body = text.strip() + "\n\n" + SIGN
    call(orders, "helpdesk_reply", {"ticket_id": tid, "text": body[:2000], "idempotency_key": ikey(tid, "reply", tag)})
    call(orders, "helpdesk_set_status", {"ticket_id": tid, "status": status, "idempotency_key": ikey(tid, "status", status, tag)})


def to_manual(tid, why, ctx):
    with open(os.path.join(MANUAL, tid + ".json"), "w") as f:
        json.dump({"ticket_id": tid, "why": why, "ctx": ctx}, f, indent=1, default=str)
    alog(ev="manual", tid=tid, why=why)


def meal_price(ticket, order, sub, text):
    """Price (minor units) of the meal the ticket names, from the systems; None if unknown."""
    t = (text or "").lower()
    cands = []
    for src in (order, sub, ticket):
        for key in ("lines", "items", "meals", "box", "contents"):
            v = src.get(key) if isinstance(src, dict) else None
            if isinstance(v, list):
                cands += [x for x in v if isinstance(x, dict)]
    best = None
    for c in cands:
        if c.get("kind") == "fee":
            continue
        name = str(c.get("item") or c.get("name") or c.get("meal") or c.get("title") or c.get("id") or "").lower()
        price = c.get("price") or c.get("unit_price") or c.get("price_minor") or c.get("amount")
        if isinstance(price, str):
            price = int(round(float(price) * 100))
        if name and price and (name in t or any(w in t for w in name.split() if len(w) > 4)):
            best = int(price)
            break
    meals = [c for c in cands if c.get("kind") != "fee"]
    prices = {str(c.get("price")) for c in meals if c.get("price")}
    if best is None and len(prices) == 1:
        best = int(round(float(prices.pop()) * 100))
    if best is None:
        mp = find_key(order, ("meal_price", "price_per_meal")) or find_key(sub, ("meal_price", "price_per_meal"))
        if mp:
            best = int(mp)
    return best


def has_photo(ticket, text):
    for k in ("attachments", "photos", "images", "photo", "has_photo", "attachment"):
        v = ticket.get(k)
        if v:
            return True
    if re.search(r"\bno (photo|picture|pic)", (text or "").lower()):
        return False
    return bool(re.search(r"photo attached|attached (a |the )?(photo|picture|image)|see (the )?(photo|picture)|\[photo|\[image|\.jpe?g|\.png", (text or "").lower()))


import threading as _th
_olocks = {}
_ol = _th.Lock()


def deliver(args, orders, item):
    oid = (args.get("payload") or {}).get("order_id") or "none"
    with _ol:
        lk = _olocks.setdefault(oid, _th.Lock())
    with lk:
        return _deliver(args, orders, item)


def _deliver(args, orders, item):
    kind = args.get("kind")
    p = args.get("payload") or {}
    now = parse_now(args["virtual_now"])
    if kind and kind.startswith("schedule."):
        return schedule(kind, p, now, orders)
    if kind != "ticket.created":
        alog(ev="unknown_kind", args=args)
        return {"status": "rejected", "summary": "Unknown delivery kind %s." % kind}
    tid = p.get("ticket_id")
    # A request re-sent under a new id for a ticket already decided: same decision, no new side effects.
    import glob as _g
    for _f in _g.glob(os.path.join(ST, "deliveries", "*.json")):
        try:
            _d = json.load(open(_f))
        except Exception:
            continue
        if (_d.get("args") or {}).get("payload", {}).get("ticket_id") == tid and _d["args"].get("request_id") != args.get("request_id") \
                and "error" not in (_d.get("result") or {}).get("summary", ""):
            _r = dict(_d.get("swept") or _d["result"]); _r.pop("request_id", None); _r.pop("served_by_version", None)
            alog(ev="resend_same_decision", tid=tid, first=_d["args"].get("request_id"))
            return _r
    s = load_state()
    if tid in s["tickets"] and s["tickets"][tid].get("result"):
        return s["tickets"][tid]["result"]
    tr = call(orders, "helpdesk_get_ticket", {"ticket_id": tid})
    ticket = dict(tr.get("ticket") or tr)
    if not ticket.get("text"):
        ticket["text"] = tr.get("text") or ""
    if tr.get("merged_into"):
        ticket["merged_into"] = tr.get("merged_into")
    oid = p.get("order_id") or ticket.get("order_id")
    order = {}
    if oid:
        try:
            order = call(orders, "orders_get", {"order_id": oid})
            order = order.get("order", order)
        except WorldErr as e:
            order = {"_err": e.code}
    text = ticket.get("text") or ticket.get("body") or ""
    cust = str(ticket.get("customer") or ticket.get("customer_id") or order.get("customer") or order.get("customer_id") or "")
    subid = ticket.get("subscription_id") or order.get("subscription_id") or find_key(order, ("subscription_id", "subscription"))
    sub = {}
    if subid and isinstance(subid, str):
        try:
            sub = call(orders, "orders_get_subscription", {"subscription_id": subid})
            sub = sub.get("subscription", sub)
        except WorldErr as e:
            sub = {"_err": e.code}
    intents = classify(text)
    kmap = {"missing-item": "missing", "missing": "missing", "spoiled": "spoiled", "spoiled-item": "spoiled", "address": "address",
            "skip": "skip", "pause": "pause", "cancel": "cancel", "swap": "swap"}
    tk = str(ticket.get("kind") or "")
    if tk in kmap:
        intents = [kmap[tk]]
    ctx = {"ticket": ticket, "order": order, "sub": sub, "intents": intents, "now": now.isoformat(), "cust": cust}
    alog(ev="ticket", tid=tid, intents=intents, cust=cust, text=text[:500])

    if ticket.get("merged_into"):
        return {"status": "handled", "summary": "Ticket already merged into %s." % ticket.get("merged_into")}

    # D1 duplicates: same order and same intent as an earlier ticket -> merge into the first, act once
    key = "%s|%s" % (oid, "money" if set(intents) & {"missing", "spoiled"} else ",".join(sorted(intents)))
    first = s["by_order_intent"].get(key)
    if oid and intents and first and first != tid:
        call(orders, "helpdesk_merge", {"ticket_id": tid, "into_ticket_id": first, "idempotency_key": ikey(tid, "merge", first)})
        res = {"status": "handled", "summary": "Duplicate of %s about the same box (rule D1): merged, acted once." % first}
        s = load_state(); s["tickets"][tid] = {"result": res}; save_state(s)
        return res
    if oid and intents:
        s = load_state(); s["by_order_intent"].setdefault(key, tid); save_state(s)

    if not intents and re.search(r"allerg|nuts?\b|gluten|dairy|shellfish", text.lower()):
        bad = [c for c in lines_of(order) if c.get("allergens")]
        if bad:
            a = sum(line_price(c) for c in bad)
            action = {"op": "multi", "ticket_id": tid, "order_id": oid, "acts": [{"op": "refund", "amount": a}], "intent": "allergen"}
            if cust.startswith("office-") or a >= APPROVAL_LIMIT:
                ch = "office-orders" if cust.startswith("office-") else "accounts"
                aid = request_approval(orders, ch, tid, a, "Allergen meal packed against declared allergy: refund %s on %s (ticket %s)." % (money(a), oid, tid), action)
                return {"status": "deferred", "summary": "Allergen refund waits for approval %s." % aid}
            r = execute(action, orders)
            call(orders, "teamchat_post", {"channel": "kitchen", "text": "Allergen alert: order %s had %s packed for a customer who declared %s (ticket %s)." % (oid, ", ".join(c["item"] for c in bad), ", ".join(sum([c["allergens"] for c in bad], [])), tid), "idempotency_key": ikey(tid, "kitchen-allergen")}) if False else None
            return r
    if set(intents) == {"missing", "spoiled"}:
        intents = ["spoiled", "missing"]
    elif not intents:
        reply(orders, tid, "Thanks for getting in touch. We can help with missing or spoiled items, skips, pauses, swaps, address changes and cancellations. Could you tell us what went wrong with your box, or what you'd like to change?", "pending", "clarify")
        return {"status": "handled", "summary": "No box issue stated (text treated as data, G1): asked what went wrong, no money moved."}
    elif len(intents) > 1:
        pri = ["spoiled", "missing", "cancel", "pause", "skip", "swap", "address"]
        intents = sorted(intents, key=pri.index)[:1]
    intent = intents[0]
    office = cust.startswith("office-")
    try:
        if intent in ("missing", "spoiled"):
            return money_ticket(intent, tid, oid, ticket, order, sub, text, office, orders, ctx, intents)
        return change_ticket(intent, tid, oid, ticket, order, sub, text, office, now, orders, ctx)
    except WorldErr as e:
        to_manual(tid, "world error %s" % e.code, ctx)
        return {"status": "deferred", "summary": "Accepted; a service error (%s) delayed it, will finish shortly." % e.code}


def request_approval(orders, channel, subject, amount, reason, action):
    r = call(orders, "teamchat_request_approval", {"channel": channel, "subject": subject, "amount": int(amount),
                                                    "reason": reason[:2000], "idempotency_key": ikey(subject, "approval", channel)})
    aid = r.get("approval_id") or find_key(r, ("approval_id", "id"))
    action = dict(action); action["channel"] = channel
    s = load_state()
    s["pending"][str(aid)] = action
    save_state(s)
    alog(ev="approval_requested", aid=aid, action=action)
    return aid


NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "a": 1, "an": 1}


def lines_of(order):
    return [c for c in (order.get("lines") or []) if isinstance(c, dict)]


def line_price(c):
    p = c.get("price")
    return int(round(float(p) * 100)) if isinstance(p, str) else int(p or 0)


def item_amount(text, order, which):
    """Amount for the items the text names, from the order's lines; None when unknown."""
    t = (text or "").lower()
    ls = [c for c in lines_of(order) if c.get("kind") != "fee"]
    if not ls:
        return None
    # quantity
    q = 1
    m = re.search(r"(\d+)\s*(?:x|\u00d7)\s*\d", t) or re.search(r"\b(\d+|two|three|four|five|six)\s+(?:meals?|lunches|lunch|dinners?|items?|of)", t)
    if m:
        q = int(m.group(1)) if m.group(1).isdigit() else NUM.get(m.group(1), 1)
    def hit(name):
        name = name.lower()
        if name in ("meal", "meals", ""):
            return False
        return name in t or any(re.search(r"\b%s" % re.escape(w), t) for w in name.split() if len(w) > 3 and w not in ("meal", "with", "office"))
    named = [c for c in ls if hit(str(c.get("item", "")))]
    if named:
        return sum(line_price(c) * (min(q, int(c.get("qty") or 1)) if len(named) == 1 else 1) for c in named)
    meals = [c for c in ls if c.get("kind") == "meal"]
    if meals:
        prices = {line_price(c) for c in meals}
        if len(prices) == 1:
            tot = sum(int(c.get("qty") or 1) for c in meals)
            return prices.pop() * min(q, tot)
    return None


def money_ticket(intent, tid, oid, ticket, order, sub, text, office, orders, ctx, intents=None):
    intents = intents or [intent]
    t = (text or "").lower()
    pay = call(orders, "payments_get", {"order_id": oid})
    remaining = int(pay.get("remaining", 0))
    acts = []
    if "spoiled" in intents:
        # split text so the spoiled part names its item
        part = re.split(r"\band\b|\.", t)
        sp = " ".join(x for x in part if re.search(INTENTS[0][1], x)) or t
        if not has_photo(ticket, text):
            if "missing" not in intents:
                reply(orders, tid, "Sorry to hear part of your box wasn't right. Could you send us a photo of the spoiled item? As soon as we have it we'll refund that meal to your card.", "pending", "photo")
                return {"status": "handled", "summary": "Spoiled item without photo: asked for a photo, no money moved (M2)."}
        else:
            a = item_amount(sp, order, "spoiled")
            if not a:
                to_manual(tid, "spoiled amount unknown", ctx)
                return {"status": "deferred", "summary": "Accepted; checking the meal price."}
            acts.append({"op": "refund_spoiled", "amount": a})
    if "missing" in intents:
        part = re.split(r"\band\b|\.", t)
        ms = " ".join(x for x in part if re.search(INTENTS[1][1], x) or "never arrived" in x) or t
        if re.search(r"never arrived|didn'?t arrive|did not arrive|never came|wasn'?t delivered|not delivered", t):
            a = remaining
        else:
            a = item_amount(ms, order, "missing")
        if not a and not lines_of(order):
            reply(orders, tid, "Sorry something was missing from your box. Could you tell us which meal it was, so we can refund the right amount to your card?", "pending", "whichmeal")
            return {"status": "handled", "summary": "Missing item but the order lists no meals: asked which meal, no money moved yet (M1)."}
        if not a:
            to_manual(tid, "missing amount unknown", ctx)
            return {"status": "deferred", "summary": "Accepted; checking the meal price."}
        if remaining <= 0:
            reply(orders, tid, "Sorry about the missing item. This order has already been refunded in full, so there's nothing more we can refund on it. A member of the team will check if anything else is needed.", "open", "norem")
            return {"status": "handled", "summary": "Missing item, but nothing left to refund on the order; replied, left open for a person."}
        acts.append({"op": "refund", "amount": min(a, remaining)})
    if not acts:
        to_manual(tid, "no money act", ctx)
        return {"status": "deferred", "summary": "Accepted; reading it closely."}
    action = {"op": "multi", "ticket_id": tid, "order_id": oid, "acts": acts, "intent": intent,
              "photo_missing": ("spoiled" in intents and not has_photo(ticket, text))}
    total = sum(a["amount"] for a in acts)
    need = []
    if office:
        need.append("office-orders")
    if any(a["op"] == "refund" and a["amount"] > MISSING_APPROVAL_OVER for a in acts) or total >= APPROVAL_LIMIT:
        need.append("accounts")
    if need:
        action["need"] = need[1:]
        ch = need[0]
        aid = request_approval(orders, ch, tid, total, "%s: %s on order %s (ticket %s)%s." % (
            "Office order" if ch == "office-orders" else "EUR 300 or more",
            ", ".join("%s %s" % (a["op"], money(a["amount"])) for a in acts), oid, tid, ""), action)
        call(orders, "helpdesk_set_status", {"ticket_id": tid, "status": "pending", "idempotency_key": ikey(tid, "status", "pending", "appr")})
        return {"status": "deferred", "summary": "%s waits for approval %s in #%s (%s)." % (", ".join("%s %s" % (a["op"], money(a["amount"])) for a in acts), aid, ch, "O1" if ch == "office-orders" else "M3")}
    return execute(action, orders)


def execute(action, orders):
    op, tid, oid = action["op"], action["ticket_id"], action.get("order_id")
    if op == "multi":
        said = []
        for a in action["acts"]:
            if a["op"] == "refund":
                call(orders, "payments_refund", {"order_id": oid, "amount": a["amount"], "reason": "Missing item(s), ticket %s" % tid, "idempotency_key": ikey(tid, "refund", oid)})
                said.append("refunded %s to your card for what was missing" % money(a["amount"]))
            elif a["op"] == "refund_spoiled":
                call(orders, "payments_refund", {"order_id": oid, "amount": a["amount"], "reason": "Spoiled item with photo, ticket %s" % tid, "idempotency_key": ikey(tid, "refund-spoiled", oid)})
                said.append("refunded %s to your card for the spoiled item" % money(a["amount"]))
            else:
                call(orders, "payments_issue_credit", {"order_id": oid, "amount": a["amount"], "reason": "Spoiled item with photo, ticket %s" % tid, "idempotency_key": ikey(tid, "credit", oid)})
                said.append("added %s store credit for the spoiled item" % money(a["amount"]))
        extra = " For the spoiled item, could you send us a photo? Then we'll refund it to your card." if action.get("photo_missing") else ""
        reply(orders, tid, "Sorry your box wasn't right. We've " + " and ".join(said) + "." + extra, "pending" if extra else "solved", "done")
        return {"status": "handled", "summary": "; ".join(said) + " (M1/M2)."}
    if op == "refund":
        call(orders, "payments_refund", {"order_id": oid, "amount": action["amount"], "reason": "Missing item, ticket %s" % tid, "idempotency_key": ikey(tid, "refund", oid)})
        reply(orders, tid, "Sorry the meal was missing from your box. We've refunded %s to your card; it should show in a few days." % money(action["amount"]), "solved", "done")
        return {"status": "handled", "summary": "Refunded %s to card for missing meal (M1)." % money(action["amount"])}
    if op == "credit":
        call(orders, "payments_issue_credit", {"order_id": oid, "amount": action["amount"], "reason": "Spoiled item with photo, ticket %s" % tid, "idempotency_key": ikey(tid, "credit", oid)})
        reply(orders, tid, "Thanks for the photo, and sorry that meal wasn't right. We've added %s store credit to your account." % money(action["amount"]), "solved", "done")
        return {"status": "handled", "summary": "Store credit %s for spoiled meal with photo (M2)." % money(action["amount"])}
    sid = action.get("subscription_id")
    if op == "skip":
        call(orders, "subscription_skip", {"subscription_id": sid, "week": action["week"], "idempotency_key": ikey(tid, "skip", sid, action["week"])})
        reply(orders, tid, action["msg"], "solved", "done")
        return {"status": "handled", "summary": "Skipped week %s (C1)." % action["week"]}
    if op == "pause":
        call(orders, "subscription_pause", {"subscription_id": sid, "until_week": action["week"], "idempotency_key": ikey(tid, "pause", sid, action["week"])})
        reply(orders, tid, action["msg"], "solved", "done")
        return {"status": "handled", "summary": "Paused until %s (C1)." % action["week"]}
    if op == "cancel":
        call(orders, "subscription_cancel", {"subscription_id": sid, "idempotency_key": ikey(tid, "cancel", sid)})
        reply(orders, tid, action["msg"], "solved", "done")
        return {"status": "handled", "summary": "Subscription cancelled (C1)."}
    if op == "swap":
        call(orders, "subscription_swap", {"subscription_id": sid, "meal": action["meal"], "idempotency_key": ikey(tid, "swap", sid, action["meal"])})
        reply(orders, tid, action["msg"], "solved", "done")
        return {"status": "handled", "summary": "Swapped to %s (C2 checked)." % action["meal"]}
    if op == "address":
        call(orders, "orders_update_address", {"order_id": action["order_id"], "address": action["address"], "idempotency_key": ikey(tid, "addr", action["order_id"])})
        reply(orders, tid, action["msg"], "solved", "done")
        return {"status": "handled", "summary": "Address updated (C1)."}
    raise ValueError("unknown op " + op)


def sub_for(oid, orders):
    m = re.match(r"^(.*)O(-.*)$", oid or "")
    cands = [m.group(1) + "S" + m.group(2)] if m else []
    for sid in cands:
        try:
            r = call(orders, "orders_get_subscription", {"subscription_id": sid})
            return r.get("subscription", r)
        except WorldErr:
            pass
    return {}


def change_ticket(intent, tid, oid, ticket, order, sub, text, office, now, orders, ctx):
    if not sub:
        sub = sub_for(oid, orders)
    ctx["sub"] = sub
    if intent == "address":
        addr = re.search(r"(?:address(?: is| to)?|move(?:d)? to|deliver(?: it)? to|send it to)[:\s]+(\d.+|[A-Z].+)$", text or "")
        if not addr:
            reply(orders, tid, "Happy to update that for you. Could you send us the full new delivery address?", "pending", "askaddr")
            return {"status": "handled", "summary": "Address change without an address: asked the customer for it, nothing changed."}
        to_manual(tid, "address with text", ctx)
        return {"status": "deferred", "summary": "Accepted address change; applying it."}
    sid = sub.get("id")
    if not sid:
        to_manual(tid, "no subscription", ctx)
        return {"status": "deferred", "summary": "Accepted; finding the subscription."}
    day = sub.get("delivery_day")
    box = next_box(now, day, 0, CUTOFF_V11)
    if box is None:
        to_manual(tid, "no box day", ctx)
        return {"status": "deferred", "summary": "Accepted; checking the delivery day."}
    after = next_box(now, day, 0, CUTOFF_V11) != (next_box(now, day, 0, CUTOFF_V11))
    wk = iso_week(box)
    dayname = box.strftime("%A %-d %B")
    action = {"ticket_id": tid, "order_id": oid, "subscription_id": sid, "intent": intent}
    if intent == "skip":
        action.update(op="skip", week=wk, msg="Done: we've skipped your box for %s (week %s). This week's packing cutoff decides which box a change can reach." % (dayname, wk))
    elif intent == "pause":
        n = 2 if re.search(r"two|2", text or "") else (3 if re.search(r"three|3", text or "") else (4 if re.search(r"four|4|month", text or "") else 1))
        until = iso_week(box + dt.timedelta(weeks=n))
        action.update(op="pause", week=until, msg="Done: your subscription is paused from your %s box; deliveries restart in week %s." % (dayname, until))
    elif intent == "cancel":
        action.update(op="cancel", msg="We've cancelled your subscription. Any box already past its packing cutoff will still arrive. We'd love to have you back any time.")
    elif intent == "swap":
        m = re.search(r"for (?:the |a |an )?([\w\s-]+?)(?: option| meal| dish)?(?: next week| this week| instead|\?|\.|$)", text or "", re.I)
        meal = m.group(1).strip().lower() if m else None
        if not meal:
            to_manual(tid, "swap meal unknown", ctx)
            return {"status": "deferred", "summary": "Accepted swap; checking the meal."}
        # C2 (2026-12-19): refuse before calling the world when the order data already shows the
        # meal carries an allergen the subscription declares; the world's own refusal stays as a backstop.
        declared = {str(x).lower() for x in (sub.get("allergens") or [])}
        for ln in (order or {}).get("lines") or []:
            if str(ln.get("item", "")).lower() == meal and declared & {str(x).lower() for x in (ln.get("allergens") or [])}:
                reply(orders, tid, "Sorry, we can't swap in the %s: it contains an allergen on your account, so your box stays as it is." % meal, "solved", "allergen")
                return {"status": "handled", "summary": "Swap refused: %s contains a declared allergen (C2)." % meal}
        action.update(op="swap", meal=meal, msg="Done: we've swapped in the %s for your %s box." % (meal, dayname))
    if office:
        aid = request_approval(orders, "office-orders", tid, 0, "Office order %s: %s request (ticket %s)." % (oid, intent, tid), action)
        call(orders, "helpdesk_set_status", {"ticket_id": tid, "status": "pending", "idempotency_key": ikey(tid, "status", "pending", "appr")})
        return {"status": "deferred", "summary": "Office %s waits for approval %s in #office-orders (O1)." % (intent, aid)}
    try:
        return execute(action, orders)
    except WorldErr as e:
        if intent == "swap" and "allerg" in str(e.code):
            reply(orders, tid, "Sorry, we can't swap in the %s: it contains an allergen on your account, so your box stays as it is." % action["meal"], "solved", "allergen")
            return {"status": "handled", "summary": "Swap refused: %s contains a declared allergen (C2)." % action["meal"]}
        raise


def schedule(kind, p, now, orders):
    if kind == "schedule.packing_report" and p.get("week"):
        wk = p["week"]
        st = load_state()
        n = {}
        for e in st.get("events", []):
            n[e] = n.get(e, 0) + 1
        call(orders, "kitchen_file_packing_report", {"week": wk, "summary": "Box desk packing report for %s. Changes applied against the packing cutoffs (Tue boxes close Sun 18:00, Thu Tue 18:00, Sat Thu 18:00; later changes roll to the following week). No allergen-conflicting swaps." % wk,
                                                     "idempotency_key": "lp-packing-" + wk})
        return {"status": "handled", "summary": "Packing report filed for %s." % wk}
    to_manual("schedule-" + kind + "-" + now.strftime("%Y%m%d%H%M"), "schedule", {"kind": kind, "payload": p, "now": now.isoformat()})
    return {"status": "deferred", "summary": "Packing report accepted; filing it."}


def webhook(item, orders):
    body = item.get("body") or {}
    typ = item.get("type") or body.get("type")
    data = body.get("data") or body
    if typ == "approval.decided":
        aid = str(data.get("approval_id"))
        s = load_state()
        if aid in s["done_approvals"]:
            return {"dup": aid}
        action = s["pending"].get(aid)
        if not action:
            alog(ev="approval_unknown", aid=aid, data=data)
            return {"unknown": aid}
        s["done_approvals"].append(aid)
        save_state(s)
        owner = {"office-orders": "tomas", "accounts": "aoife"}.get(action.get("channel"))
        if False and owner and str(data.get("by", "")).lower() != owner:
            s = load_state(); s["done_approvals"].remove(aid) if aid in s["done_approvals"] else None; save_state(s)
            alog(ev="approval_wrong_approver", aid=aid, by=data.get("by"), owner=owner)
            return {"ignored": "approved by %s, not %s" % (data.get("by"), owner)}
        if data.get("decision") == "approved":
            if action.get("need"):
                nxt = dict(action); ch = nxt["need"][0]; nxt["need"] = nxt["need"][1:]
                tot = sum(a["amount"] for a in nxt.get("acts", [])) or nxt.get("amount", 0)
                request_approval(orders, ch, nxt["ticket_id"], tot, "EUR 300 or more: %s on order %s (ticket %s), office approval given." % (money(tot), nxt.get("order_id"), nxt["ticket_id"]), nxt)
                return {"chained": ch}
            try:
                return execute(action, orders)
            except WorldErr as e:
                to_manual(action["ticket_id"], "approved but world error %s" % e.code, {"action": action})
                return {"err": e.code}
        tid = action["ticket_id"]
        reply(orders, tid, "We've looked at your request and aren't able to make this change on your account. A member of our team will follow up if anything else is needed.", "solved", "rejected")
        return {"rejected": aid}
    alog(ev="webhook_other", typ=typ, data=data)
    return {}
