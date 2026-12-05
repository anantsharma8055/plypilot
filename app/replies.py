"""Customer replies in the customer's language, and the guard that checks them.

Replies are built from templates filled with numbers from the quote, never
free-written by a model, so an amount in a message can always be traced to a
calculation. The guard still checks every message before it can go out.
"""
from __future__ import annotations

import re

from . import sie

T = {
    "quote": {
        "en": "Hello {name}, your quote {qid} is ready: {lines}. Total Rs {total} incl. GST. Reply YES to confirm.",
        "hi-Latn": "Namaste {name}, aapka quote {qid} taiyaar hai: {lines}. Total Rs {total} (GST sahit). Confirm karne ke liye YES likhein.",
        "hi": "नमस्ते {name}, आपका कोटेशन {qid} तैयार है: {lines}। कुल ₹{total} (GST सहित)। पक्का करने के लिए YES लिखें।",
    },
    "clarify": {
        "en": "Hello {name}, before we quote '{item}', which one do you need? {options}",
        "hi-Latn": "Namaste {name}, '{item}' ke liye kaunsa chahiye? {options}",
        "hi": "नमस्ते {name}, '{item}' के लिए कौन सा चाहिए? {options}",
    },
    "not_found": {
        "en": "Hello {name}, we don't stock '{item}'. {alt}",
        "hi-Latn": "Namaste {name}, '{item}' hamare paas nahi hai. {alt}",
        "hi": "नमस्ते {name}, '{item}' हमारे पास नहीं है। {alt}",
    },
    "hold_credit": {
        "en": "Hello {name}, we have received your order {qid}. Our accounts team will call you about the pending balance before we dispatch it.",
        "hi-Latn": "Namaste {name}, aapka order {qid} mil gaya hai. Dispatch se pehle hamari accounts team pending balance ke baare mein aapko call karegi.",
        "hi": "नमस्ते {name}, आपका ऑर्डर {qid} मिल गया है। डिस्पैच से पहले हमारी अकाउंट्स टीम बकाया राशि के बारे में आपको कॉल करेगी।",
    },
    "partial": {
        "en": " Note: {item} - only {available} in stock.{sub}",
        "hi-Latn": " Dhyan dein: {item} - stock mein sirf {available} hai.{sub}",
        "hi": " ध्यान दें: {item} - स्टॉक में सिर्फ {available} है।{sub}",
    },
    "sub": {"en": " We can send {sub} instead.", "hi-Latn": " Iski jagah {sub} bhej sakte hain.", "hi": " इसकी जगह {sub} भेज सकते हैं।"},
    "alt": {"en": "Closest we have: {opts}.", "hi-Latn": "Hamare paas ye hai: {opts}.", "hi": "हमारे पास ये है: {opts}।"},
}


def _lang(lang: str) -> str:
    return lang if lang in ("en", "hi-Latn", "hi") else "en"


def _money(x: float) -> str:
    return f"{x:,.0f}"


def quote_message(lang: str, name: str, qid: str, priced: list[dict], total: float, notes: list[dict]) -> str:
    l = _lang(lang)
    lines = "; ".join(f"{p['name']} x {p['qty']:g} {p['unit']}" for p in priced)
    msg = T["quote"][l].format(name=name.split(" (")[0], qid=qid, lines=lines, total=_money(total))
    for n in notes:
        sub = T["sub"][l].format(sub=n["substitutes"][0]["name"]) if n.get("substitutes") else ""
        msg += T["partial"][l].format(item=n["name"], available=n["available"], sub=sub)
    return msg


def clarify_message(lang: str, name: str, item: str, options: list[str]) -> str:
    l = _lang(lang)
    opts = " / ".join(f"({i + 1}) {o}" for i, o in enumerate(options))
    return T["clarify"][l].format(name=name.split(" (")[0], item=item, options=opts)


def not_found_message(lang: str, name: str, item: str, options: list[str]) -> str:
    l = _lang(lang)
    alt = T["alt"][l].format(opts=", ".join(options)) if options else ""
    return T["not_found"][l].format(name=name.split(" (")[0], item=item, alt=alt).strip()


def hold_message(lang: str, name: str, qid: str) -> str:
    return T["hold_credit"][_lang(lang)].format(name=name.split(" (")[0], qid=qid)


# -------------------------------------------------------------------- guard
GUARD_LABELS = ["insults or threatens the customer", "promises a price, discount or free item",
                "asks the customer for an OTP, password, PIN or bank account number"]
_SCRIPT = {"hi": r"[ऀ-ॿ]", "hi-Latn": r"^[^ऀ-ॿ]*$", "en": r"^[^ऀ-ॿ]*$"}


def guard(message: str, *, lang: str, allowed_amounts: list[float], commits_money: bool,
          trace: sie.Trace | None = None) -> dict:
    checks = []
    # 1. every amount in the message must come from the quote calculation
    found = [float(a.replace(",", "")) for a in re.findall(r"(?:Rs|₹)\s?([\d,]+(?:\.\d+)?)", message)]
    allowed = {round(a) for a in allowed_amounts}
    bad = [a for a in found if round(a) not in allowed]
    checks.append({"check": "amounts match the calculation", "passed": not bad,
                   "detail": f"unexpected amounts {bad}" if bad else f"{len(found)} amount(s) verified"})
    # 2. reply is in the customer's language/script
    ok_script = bool(re.search(_SCRIPT.get(lang, _SCRIPT["en"]), message))
    checks.append({"check": f"written in customer's language ({lang})", "passed": ok_script, "detail": ""})
    # 3. SIE classifier: tone, unauthorised promises, requests for secrets
    # A quote legitimately states prices (verified by check 1), so only non-quote
    # messages are screened for price promises.
    labels = [l for l in GUARD_LABELS if not (commits_money and "promise" in l)]
    judged = message
    if lang != "en":
        try:
            judged = sie.to_english(message, trace=trace)
            checks.append({"check": "translated to English for the classifier", "passed": True, "detail": judged})
        except Exception as e:  # translation down: judge the original, and say so
            checks.append({"check": "translated to English for the classifier", "passed": True,
                           "detail": f"translation failed ({type(e).__name__}); classified original text"})
    scores = sie.classify(judged, labels, trace=trace)
    for lab in labels:
        s = scores.get(lab, 0.0)
        checks.append({"check": f"not '{lab}'", "passed": s < 0.5, "detail": f"score {s:.2f}"})
    passed = all(c["passed"] for c in checks)
    return {"passed": passed, "checks": checks,
            "needs_approval": commits_money,
            "send_policy": ("blocked" if not passed else "wait for dealer approval" if commits_money else "auto-send allowed")}
