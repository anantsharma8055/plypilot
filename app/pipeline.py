"""The agent: input -> read -> interpret -> BOM -> match -> rules -> quote -> guarded reply.

Each run produces one structured JSON record with every decision and its reason.
Nothing that commits money leaves without a dealer's approval.
"""
from __future__ import annotations

import datetime as dt
import json
import uuid
from pathlib import Path

from . import db, sie
from .bom import build_bom, _is, SHUTTER_WORDS, DRAWER_WORDS
from .catalogue import BY_SKU, CUSTOMER_BY_ID, DATA_DIR, GRADES, BRANDS
from .interpret import interpret, ParsedOrder
from .matcher import match_ply, match_hardware, match_customer, learn_alias, clean_query, ply_key
from .replies import quote_message, clarify_message, not_found_message, hold_message, guard
from .rules import price_line, check_stock, check_credit, totals

ORDERS_DIR = DATA_DIR / "orders"
IMAGE_EXT = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "webp": "webp"}
AUDIO_EXT = {"ogg", "opus", "mp3", "m4a", "wav", "aiff", "aac"}


def read_input(*, text: str | None, filename: str | None, data: bytes | None, path: Path | None,
               trace: sie.Trace) -> tuple[str, str]:
    """Returns (source_kind, text)."""
    if text and not data:
        trace.add("read", kind="text", chars=len(text))
        return "whatsapp_text", text
    ext = (filename or "").rsplit(".", 1)[-1].lower()
    if ext in IMAGE_EXT:
        return "photo", sie.ocr_image(data, IMAGE_EXT[ext], path=path, trace=trace)
    if ext in AUDIO_EXT:
        return "voice_note", sie.transcribe(data, filename, path=path, trace=trace)
    if ext == "pdf":
        return "pdf", sie.pdf_to_text(data, path=path, trace=trace)
    if ext == "txt":
        return "whatsapp_text", data.decode()
    raise ValueError(f"unsupported input type: {filename}")


_FAMILIES = [("patti", "edge band", "edge"), ("hinge", "kabza"), ("channel",), ("handle", "hatha")]


def _same_family(a: str, b: str) -> bool:
    a, b = a.lower(), b.lower()
    return any(any(w in a for w in fam) and any(w in b for w in fam) for fam in _FAMILIES)


_EN_WORDS = ("please", "send", "need", "required", "kindly", "dear", "order", "purchase", "delivery", "quote")


def reply_language(parsed_lang: str, text: str, customer: dict | None) -> str:
    """Reply in the language of the message. A terse chit ("18mm BWP, shutter 720x450") has no
    language of its own, so fall back to the customer's usual language. A fixed language in Settings wins."""
    from . import settings
    fixed = settings.get()["language"]["reply"]
    if fixed in ("en", "hi", "hi-Latn"):
        return fixed
    if parsed_lang in ("hi", "hi-Latn"):
        return parsed_lang
    if customer and customer.get("language") != "en" and not any(w in text.lower() for w in _EN_WORDS):
        return customer["language"]
    return "en"


def default_edge_band(label: str) -> int:
    l = label.lower()
    if _is(l, SHUTTER_WORDS) or (_is(l, DRAWER_WORDS) and "front" in l):
        return 4
    if "back" in l:
        return 0
    return 1  # sides, shelves, top, bottom: the visible front edge


def _option_label(c: dict) -> str:
    # Options name products only: prices go out in a quote, after approval.
    return c.get("name", str(c))


def build_lines(interp: dict, customer: dict | None, trace: sie.Trace) -> tuple[list[dict], dict | None]:
    """Typed interpretation -> requested lines (explicit items + BOM from cut lists) -> catalogue matches."""
    requested: list[dict] = []
    for it in interp.get("items", []):
        requested.append({"kind": it["kind"], "raw_text": it["raw_text"], "query": it["raw_text"],
                          "material": dict(it.get("material") or {}), "qty": it.get("qty"), "unit": it.get("unit"),
                          "source": "customer"})
    bom = None
    if interp.get("cut_lists"):
        groups = []
        for g in interp["cut_lists"]:
            groups.append({"material": dict(g["material"]), "pieces": [
                {"label": p["label"], "length": p["length_mm"], "width": p["width_mm"], "qty": p["qty"],
                 "edge_band_sides": p["edge_band_sides"] if p.get("edge_band_sides") is not None else default_edge_band(p["label"])}
                for p in g["pieces"]]})
        bom = build_bom(groups)
        for l in bom["lines"]:
            # A qty-less note like "patti white" or "soft close kabza" refines the BOM line it belongs to.
            for r in [r for r in requested if r["kind"] == "hardware" and not r.get("qty")]:
                if _same_family(r["raw_text"], l["query"]):
                    l = {**l, "query": f"{r['raw_text']} {l['query']}", "note": f"customer said '{r['raw_text']}'"}
                    requested.remove(r)
            requested.append({**l, "raw_text": l["query"]})
        trace.add("bom", groups=len(groups), lines=len(bom["lines"]))
    lines = [_match_line(r, customer, trace) for r in requested]
    return lines, bom


def _match_line(r: dict, customer: dict | None, trace: sie.Trace) -> dict:
    m = (match_ply(r, customer, trace) if r["kind"] == "ply" else match_hardware(r, trace)).to_dict()
    return {**r, "match": m, "sku": m["sku"] if m["status"] == "matched" else None}


def reserved_stock(exclude: str | None = None) -> dict[str, float]:
    """Stock held by approved quotes that have not been dispatched."""
    held: dict[str, float] = {}
    for r in list_orders("approved"):
        if r["id"] != exclude:
            for l in r["quote"]["lines"]:
                held[l["sku"]] = held.get(l["sku"], 0) + l["qty"]
    return held


def process(*, text: str | None = None, filename: str | None = None, data: bytes | None = None,
            path: Path | None = None, customer_id: str | None = None) -> dict:
    trace = sie.Trace()
    oid = "Q-" + dt.datetime.now().strftime("%m%d") + "-" + uuid.uuid4().hex[:4].upper()
    source, raw_text = read_input(text=text, filename=filename, data=data, path=path, trace=trace)
    parsed: ParsedOrder = interpret(raw_text, source, trace)

    # Who is this? The WhatsApp sender's number normally tells us; else the name in the message.
    if customer_id and customer_id in CUSTOMER_BY_ID:
        cust_match = {"status": "matched", "sku": customer_id, "reasons": ["identified by sender number"]}
    else:
        cust_match = match_customer(parsed.customer_hint, trace).to_dict()
    customer = CUSTOMER_BY_ID.get(cust_match.get("sku") or "")
    lang = reply_language(parsed.language, raw_text, customer)
    evidence = sie.entities(raw_text, ["thickness", "sheet size", "quantity", "brand", "plywood grade", "dimension"], trace=trace)

    interp = parsed.model_dump()
    lines, bom = build_lines(interp, customer, trace)
    record = {
        "id": oid,
        "created_at": dt.datetime.now().isoformat(timespec="seconds"),
        "status": "pending",
        "input": {"source": source, "filename": filename, "path": str(path) if path else None, "text": raw_text},
        "language": lang,
        "customer": {"match": cust_match, "id": customer and customer["id"], "name": customer["name"] if customer else ""},
        "interpretation": interp,
        "evidence_entities": evidence,
        "bom": bom,
        "lines": lines,
        "outbox": [],
        "audit": [],
        "sie_mode": sie.mode(),
    }
    finalise(record, trace)
    record["trace"] = trace.steps
    save(record)
    return record


def finalise(record: dict, trace: sie.Trace, run_guard: bool = True) -> dict:
    """Matched lines -> stock -> price -> credit -> decision -> replies (-> guard). Re-run after every edit."""
    customer = CUSTOMER_BY_ID.get(record["customer"].get("id") or "")
    lang, oid = record["language"], record["id"]
    held = reserved_stock(exclude=oid)

    questions, unavailable = [], []
    for line in record["lines"]:
        line.pop("stock", None)
        line.pop("price", None)
        m = line["match"]
        if line.get("removed"):
            line["status"] = "removed"
        elif line.get("sku"):
            if not line.get("qty"):
                line["status"] = "needs_qty"
                questions.append({"item": line["raw_text"], "options": ["how many?"]})
            else:
                line["qty"] = float(line["qty"])
                line["stock"] = check_stock(line, held.get(line["sku"], 0))
                line["status"] = "ok" if line["stock"]["status"] == "ok" else "stock_short"
        elif m["status"] == "ambiguous":
            line["status"] = "needs_clarification"
            if "ask: thickness" in m["reasons"]:  # brand and grade are clear, only the thickness isn't
                thks = sorted({BY_SKU[c["sku"]].thickness_mm for c in m["candidates"] if c.get("sku") in BY_SKU})
                item = BY_SKU[m["candidates"][0]["sku"]].name.rsplit(" ", 2)[0]
                questions.append({"item": item, "options": [f"{t}mm" for t in thks]})
            else:
                questions.append({"item": line["raw_text"], "options": [_option_label(c) for c in m["candidates"][:3]]})
        else:
            line["status"] = "not_found"
            unavailable.append({"item": line["raw_text"], "options": [_option_label(c) for c in m["candidates"][:2]]})

    # ---- price what we can (customer's own rates), then the credit rule
    priced = []
    if customer:
        for l in record["lines"]:
            if l.get("stock"):
                qty = l["qty"] if l["stock"]["status"] == "ok" else l["stock"]["available"]
                if qty:
                    l["price"] = price_line(l["sku"], qty, customer)
                    priced.append(l["price"])
    tot = totals(priced)
    credit = check_credit(customer, tot["grand_total"]) if customer else None

    # ---- decision
    reasons = []
    if not customer:
        decision = "needs_clarification"
        reasons.append("could not identify the customer")
    elif questions:
        decision = "needs_clarification"
        reasons += [f"unclear: {q['item']}" for q in questions]
    elif credit and credit["status"] == "hold":
        decision = "hold"
        reasons.append(f"credit rule: {credit['rule']} ({credit['reason']})")
    elif unavailable and not priced:
        decision = "unavailable"
        reasons += [f"not stocked: {u['item']}" for u in unavailable]
    elif unavailable or any(l["status"] == "stock_short" for l in record["lines"]):
        decision = "partial"
        reasons += [f"not stocked: {u['item']}" for u in unavailable]
        reasons += [f"stock: {l['stock']['reason']}" for l in record["lines"] if l.get("status") == "stock_short"]
    elif priced:
        decision = "ready_for_approval"
        reasons.append("all lines matched, in stock, within credit")
    else:
        decision = "needs_clarification"
        reasons.append("no orderable items found")
    if credit:
        reasons.append(f"credit: {credit['reason']}")

    # ---- customer reply, then the guard
    name = customer["name"] if customer else ""
    messages = []
    if decision == "needs_clarification":
        for q in questions:
            messages.append({"type": "clarify", "text": clarify_message(lang, name, q["item"], q["options"]), "commits_money": False})
        if not customer:
            messages.append({"type": "clarify", "text": clarify_message(lang, "", "order", ["please share your name / firm"]), "commits_money": False})
    elif decision == "hold":
        messages.append({"type": "hold", "text": hold_message(lang, name, oid), "commits_money": False})
    else:
        notes = [{"name": BY_SKU[l["sku"]].name, **l["stock"]} for l in record["lines"] if l.get("status") == "stock_short"]
        if priced:
            messages.append({"type": "quote", "text": quote_message(lang, name, oid, priced, tot["grand_total"], notes),
                             "commits_money": True})
        for u in unavailable:
            messages.append({"type": "not_found", "text": not_found_message(lang, name, u["item"], u["options"]), "commits_money": False})
    record["guard_allowed"] = [tot["grand_total"]] + [l["amount"] for l in priced] + [l["unit_rate"] for l in priced]
    for msg in messages:
        if run_guard:
            guard_message(record, msg, trace)
        else:
            msg["guard"], msg["status"] = None, "unchecked"

    record.update(decision=decision, reasons=reasons, quote={"lines": priced, **tot}, credit=credit, messages=messages,
                  questions=questions)
    record["status"] = _status(record)
    return record


def guard_message(record: dict, msg: dict, trace: sie.Trace) -> dict:
    msg["guard"] = guard(msg["text"], lang=record["language"], allowed_amounts=record.get("guard_allowed", []),
                         commits_money=msg["commits_money"], trace=trace)
    msg["status"] = "blocked" if not msg["guard"]["passed"] else ("pending_approval" if msg["commits_money"] else "ready_to_send")
    return msg


def _status(record: dict) -> str:
    """Dealer-facing status: pending | draft | awaiting_customer | on_hold | approved."""
    if record.get("status") == "approved":
        return "approved"
    if record["decision"] == "hold":
        return "on_hold"
    if record.get("draft"):
        return "draft"
    if record.get("outbox") and record["decision"] == "needs_clarification":
        return "awaiting_customer"
    return "pending"


def _audit(record: dict, action: str, by: str = "dealer", **kw) -> None:
    record.setdefault("audit", []).append({"action": action, "by": by, "at": dt.datetime.now().isoformat(timespec="seconds"), **kw})


def edit(oid: str, *, customer_id: str | None = None, lines: list[dict] | None = None,
         pieces: list[dict] | None = None, add: list[dict] | None = None, by: str = "dealer") -> dict:
    """Dealer edits from the review screen. Totals, stock and the decision are recomputed by the same rules.
    The guard re-runs before anything is sent (approve / clarify), not on every keystroke."""
    r = load(oid)
    if r is None:
        raise KeyError(oid)
    if r.get("status") == "approved":
        raise ValueError("approved orders are locked")
    trace = sie.Trace()
    customer = CUSTOMER_BY_ID.get(r["customer"].get("id") or "")
    rebuild = False
    if customer_id and customer_id != r["customer"].get("id"):
        if customer_id not in CUSTOMER_BY_ID:
            raise ValueError("unknown customer")
        customer = CUSTOMER_BY_ID[customer_id]
        r["customer"] = {"match": {"status": "matched", "sku": customer_id, "reasons": ["set by dealer"]},
                         "id": customer_id, "name": customer["name"]}
        r["language"] = reply_language(r["interpretation"]["language"], r["input"]["text"], customer)
        rebuild = True
        _audit(r, "customer", by, customer_id=customer_id)
    for pe in pieces or []:
        piece = r["interpretation"]["cut_lists"][pe["group"]]["pieces"][pe["index"]]
        for k in ("length_mm", "width_mm", "qty"):
            if pe.get(k) is not None:
                piece[k] = int(pe[k])
        rebuild = True
        _audit(r, "cut_piece", by, **pe)
    if rebuild:  # dealer's earlier picks survive through learned aliases
        r["lines"], r["bom"] = build_lines(r["interpretation"], customer, trace)
    for le in lines or []:
        line = r["lines"][le["index"]]
        if le.get("thickness_mm") is not None and line["kind"] == "ply":
            line["material"] = {**line["material"], "thickness_mm": int(le["thickness_mm"])}
            redo = _match_line(line, customer, trace)
            line["match"], line["sku"] = redo["match"], redo["sku"]
        if le.get("sku"):
            if le["sku"] not in BY_SKU:
                raise ValueError("unknown sku")
            p = BY_SKU[le["sku"]]
            line["sku"] = p.sku
            line["match"] = {**line["match"], "status": "matched", "sku": p.sku, "confidence": 1.0,
                             "reasons": line["match"].get("reasons", []) + [f"set by dealer: {p.name}"]}
            phrase = ply_key(line["material"], customer and customer["id"]) if line["kind"] == "ply" else clean_query(line["raw_text"])
            learn_alias(phrase, p.sku)
        if le.get("qty") is not None:
            line["qty"] = float(le["qty"]) if float(le["qty"]) > 0 else None
        if "removed" in le:
            line["removed"] = bool(le["removed"])
        _audit(r, "line", by, **le)
    for a in add or []:
        p = BY_SKU.get(a.get("sku", ""))
        if p is None:
            raise ValueError("unknown sku")
        r["lines"].append({"kind": p.category, "raw_text": p.name, "query": p.name, "material": {}, "qty": float(a.get("qty") or 1),
                           "unit": p.unit, "source": "dealer", "sku": p.sku,
                           "match": {"status": "matched", "sku": p.sku, "confidence": 1.0, "reasons": ["added by dealer"],
                                     "candidates": [], "assumptions": []}})
        _audit(r, "add_line", by, sku=p.sku)
    r["draft"] = False
    finalise(r, trace, run_guard=False)
    r["trace"] = r.get("trace", []) + trace.steps
    save(r)
    return r


def save_draft(oid: str, by: str = "dealer") -> dict:
    r = load(oid)
    if r is None:
        raise KeyError(oid)
    if r["status"] != "approved":
        r["draft"] = True
        r["status"] = _status(r)
        _audit(r, "save_draft", by)
        save(r)
    return r


def send_clarification(oid: str, text: str, by: str = "dealer") -> dict:
    """A question commits no money: it goes out once it passes the guard."""
    r = load(oid)
    if r is None:
        raise KeyError(oid)
    trace = sie.Trace()
    msg = guard_message(r, {"type": "clarify", "text": text.strip(), "commits_money": False}, trace)
    r["trace"] = r.get("trace", []) + trace.steps
    if msg["status"] == "blocked":
        save(r)
        raise ValueError("guard blocked this message: " + "; ".join(f"{c['check']} ({c['detail']})" for c in msg["guard"]["checks"] if not c["passed"]))
    msg.update(status="sent", sent_at=dt.datetime.now().isoformat(timespec="seconds"), sent_by=by)
    r.setdefault("outbox", []).append(msg)
    r["draft"] = False
    if r["status"] not in ("approved", "on_hold"):
        r["status"] = "awaiting_customer"
    _audit(r, "clarification_sent", by)
    save(r)
    return r


def save(record: dict) -> None:
    if db.enabled():
        db.save_order(record)
        return
    ORDERS_DIR.mkdir(parents=True, exist_ok=True)
    (ORDERS_DIR / f"{record['id']}.json").write_text(json.dumps(record, indent=2, ensure_ascii=False, default=str))


def load(oid: str) -> dict | None:
    if db.enabled():
        return db.load_order(oid)
    p = ORDERS_DIR / f"{oid}.json"
    return json.loads(p.read_text()) if p.exists() else None


def list_orders(status: str | None = None) -> list[dict]:
    if db.enabled():
        return db.list_orders(status)
    if not ORDERS_DIR.exists():
        return []
    out = [json.loads(p.read_text()) for p in ORDERS_DIR.glob("Q-*.json")]
    out = [r for r in out if status is None or r.get("status") == status]
    return sorted(out, key=lambda r: r["created_at"], reverse=True)


def approve(oid: str, approver: str, message_index: int | None = None) -> dict:
    """Dealer approves: the guard re-checks the quote, then it goes to the (mock) WhatsApp outbox.
    Refused while a rule holds the order or a line is unresolved. Recorded in the audit log."""
    r = load(oid)
    if r is None:
        raise KeyError(oid)
    if r["status"] == "approved":
        raise ValueError("already approved")
    if r["decision"] == "hold":
        raise ValueError("held by a credit rule: " + (r["credit"] or {}).get("reason", ""))
    if r["decision"] in ("needs_clarification", "unavailable"):
        raise ValueError("resolve the open lines before approving")
    trace = sie.Trace()
    now = dt.datetime.now().isoformat(timespec="seconds")
    idx = [message_index] if message_index is not None else range(len(r["messages"]))
    for i in idx:
        msg = r["messages"][i]
        if msg.get("guard") is None:
            guard_message(r, msg, trace)
        if msg["status"] == "blocked":
            r["trace"] = r.get("trace", []) + trace.steps
            save(r)
            raise ValueError("guard blocked this message; it cannot be approved")
    for i in idx:
        msg = r["messages"][i]
        msg.update(status="sent", sent_at=now, approved_by=approver if msg["commits_money"] else None)
        r.setdefault("outbox", []).append(dict(msg))
    if all(m["status"] == "sent" for m in r["messages"] if m["commits_money"]):
        r["status"] = "approved"
        r["approved_by"], r["approved_at"] = approver, now
    r["trace"] = r.get("trace", []) + trace.steps
    _audit(r, "approve", approver, total=r["quote"]["grand_total"])
    save(r)
    return r


def send_unpriced(oid: str, by: str = "dealer") -> dict:
    """Messages that commit no money and passed the guard may go out without approval."""
    r = load(oid)
    for m in r["messages"]:
        if m["status"] == "ready_to_send":
            m["status"] = "sent"
            m["sent_at"] = dt.datetime.now().isoformat(timespec="seconds")
            r.setdefault("outbox", []).append(dict(m))
    if r["decision"] == "needs_clarification" and r["status"] == "pending":
        r["status"] = "awaiting_customer"
    _audit(r, "sent", by)
    save(r)
    return r
