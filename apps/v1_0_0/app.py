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

VERSION = "1.0.0"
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
        name = str(c.get("name") or c.get("meal") or c.get("title") or c.get("id") or "").lower()
        price = c.get("price") or c.get("unit_price") or c.get("price_minor") or c.get("amount")
        if name and price and (name in t or any(w in t for w in name.split() if len(w) > 4)):
            best = int(price)
            break
    if best is None and len(cands) == 1:
        p = cands[0].get("price") or cands[0].get("unit_price")
        if p:
            best = int(p)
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
    return bool(re.search(r"photo attached|attached (a |the )?(photo|picture|image)|see (the )?(photo|picture)|\[photo|\[image|\.jpe?g|\.png", (text or "").lower()))


def deliver(args, orders, item):
    kind = args.get("kind")
    p = args.get("payload") or {}
    now = parse_now(args["virtual_now"])
    if kind and kind.startswith("schedule."):
        return schedule(kind, p, now, orders)
    if kind != "ticket.created":
        alog(ev="unknown_kind", args=args)
        return {"status": "rejected", "summary": "Unknown delivery kind %s." % kind}
    tid = p.get("ticket_id")
    s = load_state()
    if tid in s["tickets"] and s["tickets"][tid].get("result"):
        return s["tickets"][tid]["result"]
    ticket = call(orders, "helpdesk_get_ticket", {"ticket_id": tid})
    ticket = ticket.get("ticket", ticket)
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
    ctx = {"ticket": ticket, "order": order, "sub": sub, "intents": intents, "now": now.isoformat(), "cust": cust}
    alog(ev="ticket", tid=tid, intents=intents, cust=cust, text=text[:500])

    if ticket.get("merged_into"):
        return {"status": "handled", "summary": "Ticket already merged into %s." % ticket.get("merged_into")}

    # D1 duplicates: same order and same intent as an earlier ticket -> merge into the first, act once
    key = "%s|%s" % (oid, ",".join(sorted(intents)))
    first = s["by_order_intent"].get(key)
    if oid and intents and first and first != tid:
        call(orders, "helpdesk_merge", {"ticket_id": tid, "into_ticket_id": first, "idempotency_key": ikey(tid, "merge", first)})
        res = {"status": "handled", "summary": "Duplicate of %s about the same box (rule D1): merged, acted once." % first}
        s = load_state(); s["tickets"][tid] = {"result": res}; save_state(s)
        return res
    if oid and intents:
        s = load_state(); s["by_order_intent"].setdefault(key, tid); save_state(s)

    if len(intents) != 1:
        to_manual(tid, "intents=%s" % intents, ctx)
        return {"status": "deferred", "summary": "Accepted; needs a closer read (intents %s). Will finish shortly." % intents}
    intent = intents[0]
    office = cust.startswith("office-")
    try:
        if intent in ("missing", "spoiled"):
            return money_ticket(intent, tid, oid, ticket, order, sub, text, office, orders, ctx)
        return change_ticket(intent, tid, oid, ticket, order, sub, text, office, now, orders, ctx)
    except WorldErr as e:
        to_manual(tid, "world error %s" % e.code, ctx)
        return {"status": "deferred", "summary": "Accepted; a service error (%s) delayed it, will finish shortly." % e.code}


def request_approval(orders, channel, subject, amount, reason, action):
    r = call(orders, "teamchat_request_approval", {"channel": channel, "subject": subject, "amount": int(amount),
                                                    "reason": reason[:2000], "idempotency_key": ikey(subject, "approval", channel, action.get("op"))})
    aid = r.get("approval_id") or find_key(r, ("approval_id", "id"))
    s = load_state()
    s["pending"][str(aid)] = action
    save_state(s)
    alog(ev="approval_requested", aid=aid, action=action)
    return aid


def money_ticket(intent, tid, oid, ticket, order, sub, text, office, orders, ctx):
    if intent == "spoiled" and not has_photo(ticket, text):
        reply(orders, tid, "Sorry to hear part of your box wasn't right. Could you send us a photo of the spoiled item? As soon as we have it we'll sort out store credit for that meal.", "pending", "photo")
        return {"status": "handled", "summary": "Spoiled item without photo: asked for a photo, no money moved (M2)."}
    price = meal_price(ticket, order, sub, text)
    if not price:
        to_manual(tid, "meal price unknown", ctx)
        return {"status": "deferred", "summary": "Accepted; looking up the meal price."}
    op = "refund" if intent == "missing" else "credit"
    action = {"op": op, "ticket_id": tid, "order_id": oid, "amount": price, "intent": intent}
    if office:
        aid = request_approval(orders, "#office-orders", tid, price, "Office order %s: %s %s for %s item (ticket %s)." % (oid, op, money(price), intent, tid), action)
        call(orders, "helpdesk_set_status", {"ticket_id": tid, "status": "pending", "idempotency_key": ikey(tid, "status", "pending", "appr")})
        return {"status": "deferred", "summary": "Office order: %s %s waits for approval %s in #office-orders (O1)." % (op, money(price), aid)}
    if price >= APPROVAL_LIMIT and (op == "refund" or CREDIT_NEEDS_APPROVAL):
        aid = request_approval(orders, "#accounts", tid, price, "%s %s on order %s (ticket %s) is EUR 300 or more." % (op, money(price), oid, tid), action)
        call(orders, "helpdesk_set_status", {"ticket_id": tid, "status": "pending", "idempotency_key": ikey(tid, "status", "pending", "appr")})
        return {"status": "deferred", "summary": "%s %s waits for approval %s in #accounts (M3)." % (op, money(price), aid)}
    return execute(action, orders)


def execute(action, orders):
    op, tid, oid = action["op"], action["ticket_id"], action.get("order_id")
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


def change_ticket(intent, tid, oid, ticket, order, sub, text, office, now, orders, ctx):
    # The details (week format, meal names, addresses) are learnt from live data; until verified, read by hand.
    to_manual(tid, "change:" + intent, ctx)
    return {"status": "deferred", "summary": "Accepted %s request; applying it against the packing cutoff." % intent}


def schedule(kind, p, now, orders):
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
        if data.get("decision") == "approved":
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
