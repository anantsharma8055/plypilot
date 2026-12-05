"""Messy reference -> catalogue entry, with confidence, and abstention when unsure.

Plywood lines are matched on attributes (brand, grade, thickness, size). The
informal words for each attribute ("Kalptaru", "marine", "comm") are resolved
with SIE embeddings + reranking against the alias lists. Hardware lines are
matched semantically against the whole catalogue. A line is only "matched"
when exactly one SKU survives; otherwise the agent asks or says "not found".
"""
from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass, field

import numpy as np

from . import db, sie
from .catalogue import BRANDS, GRADES, CATALOGUE, CUSTOMERS, DATA_DIR, Product, BY_SKU as BY_SKU_LOCAL

MATCH_THRESHOLD = 0.62  # min confidence to accept an attribute or hardware match
MARGIN = 0.08  # top candidate must beat the runner-up by this much
ALIAS_FILE = DATA_DIR / "learned_aliases.json"


@dataclass
class MatchResult:
    status: str  # matched | ambiguous | not_found
    sku: str | None = None
    confidence: float = 0.0
    candidates: list[dict] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return vars(self)


# ----------------------------------------------------------- learned aliases
def load_learned() -> dict[str, str]:
    if db.enabled():
        return db.load_aliases()
    return json.loads(ALIAS_FILE.read_text()) if ALIAS_FILE.exists() else {}


def learn_alias(phrase: str, sku: str) -> None:
    """Dealer corrected a match: remember the phrase so the next order matches directly."""
    key = phrase if "|" in phrase else _norm(phrase)
    if db.enabled():
        db.save_alias(key, sku)
        return
    data = load_learned()
    data[key] = sku
    ALIAS_FILE.parent.mkdir(parents=True, exist_ok=True)
    ALIAS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False))


def reset_caches() -> None:
    """The product list or brands changed: rebuild alias and hardware embeddings on the next match."""
    global _hw_cache
    _hw_cache = None
    _alias_cache.clear()


def ply_key(material: dict, customer_id: str | None) -> str:
    """What a customer means by e.g. '18mm commercial' is learned per customer."""
    return "|".join([customer_id or "-", _norm(material.get("grade") or ""), str(material.get("thickness_mm") or ""),
                     _norm(material.get("brand") or ""), material.get("size") or ""])


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ऀ-ॿ ]", " ", s.lower())).strip()


# --------------------------------------------------------- attribute resolve
_alias_cache: dict[str, tuple[list[str], list[str], np.ndarray]] = {}


def _alias_index(kind: str) -> tuple[list[str], list[str], np.ndarray]:
    if kind not in _alias_cache:
        table = BRANDS if kind == "brand" else GRADES
        keys, texts = [], []
        for code, info in table.items():
            for a in [info["name"], *info["aliases"]]:
                keys.append(code)
                texts.append(a)
        _alias_cache[kind] = (keys, texts, sie.embed(texts))
    return _alias_cache[kind]


def resolve_attribute(kind: str, mention: str | None, trace: sie.Trace | None = None) -> tuple[str | None, float, str]:
    """Map an informal brand/grade mention to its code. Returns (code|None, confidence, note)."""
    if not mention:
        return None, 0.0, f"no {kind} mentioned"
    m = _norm(mention)
    keys, texts, mat = _alias_index(kind)
    for k, t in zip(keys, texts):  # exact alias hit
        if _norm(t) == m:
            return k, 1.0, f"'{mention}' is a known {kind} alias"
    q = sie.embed([m], is_query=True, trace=trace)[0]
    sims = mat @ q
    top = np.argsort(-sims)[:6]
    docs = {f"{i}": texts[i] for i in top}
    scores = sie.rerank(m, docs, trace=trace)
    best_by_code: dict[str, float] = {}
    for i in top:
        s = 0.5 * float(sims[i]) + 0.5 * scores.get(f"{i}", 0.0)
        best_by_code[keys[i]] = max(best_by_code.get(keys[i], 0.0), s)
    # Spelling signal for typos and transliterations ("kalptru", "kalapataru").
    for k, t in zip(keys, texts):
        r = difflib.SequenceMatcher(None, m, _norm(t)).ratio()
        if len(m) > 3 and r >= 0.75:
            best_by_code[k] = max(best_by_code.get(k, 0.0), r)
    ranked = sorted(best_by_code.items(), key=lambda kv: -kv[1])
    code, conf = ranked[0]
    runner = ranked[1][1] if len(ranked) > 1 else 0.0
    if conf >= MATCH_THRESHOLD and conf - runner >= MARGIN:
        return code, round(conf, 3), f"'{mention}' resolved to {kind} {code} (score {conf:.2f})"
    return None, round(conf, 3), f"'{mention}' does not clearly match any {kind} (best {code} {conf:.2f})"


# ------------------------------------------------------------------ plywood
def match_ply(line: dict, customer: dict | None, trace: sie.Trace | None = None) -> MatchResult:
    mat = line.get("material") or line
    learned = load_learned().get(ply_key(mat, customer and customer["id"]))
    if learned:
        return MatchResult("matched", learned, 0.99, candidates=[_cand(BY_SKU_LOCAL[learned])],
                           reasons=[f"learned: this customer confirmed '{line.get('raw_text', '')[:40]}' means {learned}"])

    reasons, assumptions = [], []
    brand, bconf, note = resolve_attribute("brand", mat.get("brand"), trace)
    reasons.append(note)
    grade, gconf, note = resolve_attribute("grade", mat.get("grade"), trace)
    reasons.append(note)
    thk = mat.get("thickness_mm")
    size = mat.get("size")
    if not size:
        size = "8x4"
        assumptions.append("size not given: assumed 8x4, the standard sheet")

    if mat.get("brand") and brand is None:
        return MatchResult("not_found", confidence=bconf, reasons=reasons + [f"brand '{mat.get('brand')}' is not in our catalogue"])
    if mat.get("grade") and grade is None:
        return MatchResult("ambiguous", confidence=gconf, reasons=reasons,
                           candidates=[{"grade": g, "name": GRADES[g]["name"]} for g in GRADES])

    cands: list[Product] = [p for p in CATALOGUE if p.category == "ply"
                            and (thk is None or p.thickness_mm == thk)
                            and p.size == size
                            and (grade is None or p.grade in (grade, None))
                            and (brand is None or p.brand == brand)]
    if not thk:
        reasons.append("thickness missing")
    if not cands:
        near = [p for p in CATALOGUE if p.category == "ply" and (grade is None or p.grade == grade)
                and (brand is None or p.brand == brand)]
        return MatchResult("not_found", reasons=reasons + ["no SKU has this combination"],
                           candidates=[_cand(p) for p in near[:4]], assumptions=assumptions)

    if len(cands) > 1 and brand is None and customer:
        usual = customer.get("usual_brands", {}).get(grade or "", None)
        hist = [p for p in cands if p.brand == usual]
        if len(hist) == 1:
            assumptions.append(f"brand not given: {customer['name']} usually buys {BRANDS[usual]['name']} for this grade")
            cands = hist

    if grade and any(p.grade is None for p in cands):
        if any(p.grade == grade for p in cands):
            cands = [p for p in cands if p.grade == grade]
        else:
            assumptions.append(f"customer asked for {GRADES[grade]['name']}; the catalogue doesn't record a grade for these sheets")
    if len(cands) == 1 and thk:
        p = cands[0]
        conf = min([c for c in (bconf, gconf) if c > 0] or [0.9])
        conf = round(conf * (0.95 if assumptions else 1.0), 3)
        return MatchResult("matched", p.sku, conf, [_cand(p)], reasons, assumptions)

    if not thk and len({p.thickness_mm for p in cands}) > 1:
        reasons.append("ask: thickness")
    return MatchResult("ambiguous", confidence=0.0, candidates=[_cand(p) for p in cands[:8]],
                       reasons=reasons + [f"{len(cands)} SKUs fit; need the customer to choose"], assumptions=assumptions)


def _cand(p: Product) -> dict:
    return {"sku": p.sku, "name": p.name, "rate": p.rate, "stock": p.stock}


# ----------------------------------------------------------------- hardware
_hw_cache: tuple[list[Product], list[int], np.ndarray] | None = None


_FILLER = re.compile(r"\b(\d+(\.\d+)?(?!\s*(?:inch|in\b|mm|kg|\"))|pcs?|piece|nos?|pair|jodi|m|meter|mtr|can|bhej|do|dena|de|chahiye|bhai|bhaiya|"
                     r"bhaiyaa|sir|please|pls|aur|ke|ka|ki|wala|wali|sheets?)\b")


def clean_query(text: str) -> str:
    """Drop quantities and filler so the model compares product words only."""
    t = _FILLER.sub(" ", _norm(text))
    return re.sub(r"\s+", " ", t).strip() or _norm(text)


def match_hardware(line: dict, trace: sie.Trace | None = None) -> MatchResult:
    global _hw_cache
    query = clean_query(line.get("raw_text") or line.get("query") or "")
    learned = load_learned().get(_norm(query))
    if learned:
        return MatchResult("matched", learned, 0.99, reasons=["learned from an earlier dealer correction"])
    if _hw_cache is None:
        # One row per name and per alias: a short alias ("kabza") is compared on its own,
        # not diluted inside a long product description.
        prods = [p for p in CATALOGUE if p.category == "hardware"]
        owner, texts = [], []
        for i, p in enumerate(prods):
            for t in [p.name, *p.aliases]:
                owner.append(i)
                texts.append(t)
        _hw_cache = (prods, owner, sie.embed(texts))
    prods, owner, mat = _hw_cache
    q = sie.embed([query], is_query=True, trace=trace)[0]
    row_sims = mat @ q
    sims = np.zeros(len(prods), dtype=np.float32)
    for row, i in enumerate(owner):
        sims[i] = max(sims[i], row_sims[row])
    top = list(np.argsort(-sims)[:5])
    scores = sie.rerank(query, {prods[i].sku: prods[i].search_text for i in top}, trace=trace)
    ranked = sorted(((0.5 * float(sims[i]) + 0.5 * scores.get(prods[i].sku, 0.0), prods[i]) for i in top),
                    key=lambda t: -t[0])
    (s1, p1), s2 = ranked[0], (ranked[1][0] if len(ranked) > 1 else 0.0)
    # Only close runners-up are worth offering as choices.
    cands = [{**_cand(p), "score": round(s, 3)} for s, p in ranked[:3] if s >= s1 - 0.15]
    if s1 >= MATCH_THRESHOLD and s1 - s2 >= MARGIN:
        return MatchResult("matched", p1.sku, round(s1, 3), cands, [f"'{query}' -> {p1.name} (score {s1:.2f}, next {s2:.2f})"])
    if s1 >= MATCH_THRESHOLD:
        # Near-identical names ("Edge Band ... White" / "... Walnut") score alike; a word that only one
        # close candidate has ("white") settles it deterministically.
        close = [p for s, p in ranked if s >= s1 - MARGIN]
        words = {p.sku: set(re.findall(r"[a-z0-9]+", _norm(" ".join([p.name, *p.aliases])))) for p in close}
        qwords = set(re.findall(r"[a-z0-9]+", query))
        decisive = {sku: (qwords & w) - set().union(*(words[o] for o in words if o != sku)) for sku, w in words.items()}
        winners = [sku for sku, d in decisive.items() if d]
        if len(winners) == 1:
            sku = winners[0]
            sc = next(s for s, p in ranked if p.sku == sku)
            return MatchResult("matched", sku, round(sc, 3), cands,
                               [f"'{query}': '{', '.join(sorted(decisive[sku]))}' only fits {BY_SKU_LOCAL[sku].name}"])
        return MatchResult("ambiguous", None, round(s1, 3), cands, [f"'{query}': top matches too close ({s1:.2f} vs {s2:.2f})"])
    return MatchResult("not_found", None, round(s1, 3), cands, [f"'{query}': nothing in the catalogue is close enough"])


# ----------------------------------------------------------------- customer
def match_customer(hint: str | None, trace: sie.Trace | None = None) -> MatchResult:
    if not hint:
        return MatchResult("not_found", reasons=["no customer named"])
    h = _norm(hint)
    for c in CUSTOMERS:
        if c["id"].lower() == h or any(_norm(a) == h for a in c["aliases"]) or _norm(c["name"]) == h:
            return MatchResult("matched", c["id"], 1.0, reasons=[f"'{hint}' is customer {c['name']}"])
    docs = {c["id"]: " | ".join([c["name"], *c["aliases"]]) for c in CUSTOMERS}
    scores = sie.rerank(h, docs, trace=trace)
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    cid, s1 = ranked[0]
    s2 = ranked[1][1] if len(ranked) > 1 else 0.0
    if s1 >= MATCH_THRESHOLD and s1 - s2 >= MARGIN:
        return MatchResult("matched", cid, round(s1, 3), reasons=[f"'{hint}' resolved to {cid} (score {s1:.2f})"])
    return MatchResult("not_found", None, round(s1, 3), reasons=[f"'{hint}' does not clearly match a customer"])
