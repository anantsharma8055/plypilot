"""Messy text -> typed order request.

Two interpreters with the same output shape:
  * Claude (structured outputs) when ANTHROPIC_API_KEY is set or PLYPILOT_PARSER=llm.
  * A deterministic Hinglish/Hindi rule parser otherwise (offline demo, tests, and
    a baseline to measure the LLM against).
The interpreter only reads. It never prices, checks stock or decides.
"""
from __future__ import annotations

import difflib
import os
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .catalogue import BRANDS, GRADES
from .sie import Trace

# ----------------------------------------------------------------- schema
class Material(BaseModel):
    brand: Optional[str] = Field(None, description="Brand exactly as the customer wrote it, e.g. 'kalptaru', 'century'")
    grade: Optional[str] = Field(None, description="Grade words as written, e.g. 'commercial', 'bwp', 'marine'")
    thickness_mm: Optional[int] = None
    size: Optional[str] = Field(None, description="Sheet size like '8x4' if stated, else null")


class ItemRequest(BaseModel):
    raw_text: str = Field(description="The customer's words for this line, verbatim")
    kind: Literal["ply", "hardware"]
    material: Material = Field(default_factory=Material)
    qty: Optional[float] = None
    unit: Optional[str] = Field(None, description="sheet, pc, pair, m, can...")


class CutPiece(BaseModel):
    label: str = Field(description="Panel name as written: shutter, side, shelf, bottom, back...")
    length_mm: int
    width_mm: int
    qty: int = 1
    edge_band_sides: Optional[int] = Field(None, description="Banded edges if the customer said; else null")


class CutGroup(BaseModel):
    material: Material
    pieces: list[CutPiece]


class ParsedOrder(BaseModel):
    customer_hint: Optional[str] = Field(None, description="Name of the sender/customer if mentioned")
    language: Literal["hi", "hi-Latn", "en", "mr", "other"] = Field(
        description="hi = Hindi in Devanagari, hi-Latn = Hinglish in Latin script")
    items: list[ItemRequest] = Field(default_factory=list)
    cut_lists: list[CutGroup] = Field(default_factory=list)
    unit_assumptions: list[str] = Field(default_factory=list,
                                        description="Any unit conversions you made, e.g. 'inches converted to mm'")
    unclear: list[str] = Field(default_factory=list, description="Anything you could not read or interpret")


SYSTEM = """You read orders sent to an Indian plywood and hardware dealer: WhatsApp texts, voice-note
transcripts, OCR of handwritten chits and purchase-order PDFs, in Hindi, Hinglish, Marathi or English.

Extract what the customer asked for. Rules:
- Do NOT guess products, prices or brands. Copy brand and grade words as written; leave a field null if not stated.
- A plain request like "18mm commercial 10 sheet" is an item (kind=ply, unit=sheet).
- A list of panel dimensions (shutter 600x720, side 560x720...) is a cut list: put it in cut_lists, grouped by
  material. Convert all dimensions to millimetres; if numbers look like inches or feet, convert and record that in
  unit_assumptions. Do not compute sheet counts yourself.
- Hardware (hinge/kabza, channel, handle, edge band/patti, laminate/sunmica, fevicol) is kind=hardware.
- Hindi number words count: "das" = 10, "bees" = 20. "8 by 4" = size 8x4.
- If part of the text is illegible or contradictory, say so in `unclear` instead of inventing it."""


def parse_llm(text: str, source: str, trace: Trace | None = None) -> ParsedOrder:
    import time
    import anthropic

    client = anthropic.Anthropic()
    t0 = time.perf_counter()
    resp = client.beta.messages.parse(
        model=os.getenv("PLYPILOT_LLM", "claude-opus-5-5"),
        max_tokens=8000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=SYSTEM,
        messages=[{"role": "user", "content": f"Source: {source}\n\n<order>\n{text}\n</order>"}],
        output_format=ParsedOrder,
    )
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        raise RuntimeError(f"LLM did not return an order (stop_reason={resp.stop_reason})")
    if trace:
        trace.add("interpret", model=resp.model, mode="llm", ms=round((time.perf_counter() - t0) * 1000, 1),
                  input_tokens=resp.usage.input_tokens, output_tokens=resp.usage.output_tokens)
    return resp.parsed_output


GEMINI_DEFAULT_MODEL = "gemini-3.5-flash"
GEMINI_QUOTA_FALLBACK = "gemini-3.1-flash-lite"  # separate free-tier quota


def parse_gemini(text: str, source: str, trace: Trace | None = None) -> ParsedOrder:
    import time
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    primary = os.getenv("GEMINI_MODEL", GEMINI_DEFAULT_MODEL)
    models = [primary] + ([GEMINI_QUOTA_FALLBACK] if primary != GEMINI_QUOTA_FALLBACK else [])
    t0 = time.perf_counter()
    for i, model in enumerate(models):
        try:
            resp = client.models.generate_content(
                model=model,
                contents=f"Source: {source}\n\n<order>\n{text}\n</order>",
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM,
                    response_mime_type="application/json",
                    response_schema=ParsedOrder,
                ),
            )
            break
        except Exception as e:  # quota used up on this model: try the next one, else give up
            if "RESOURCE_EXHAUSTED" not in str(e) or i == len(models) - 1:
                raise
            if trace:
                trace.add("interpret", model=model, mode="llm", error="quota exhausted", fallback=models[i + 1])
    parsed = resp.parsed
    if parsed is None:  # schema-constrained output should always parse; validate the text if not
        parsed = ParsedOrder.model_validate_json(resp.text or "")
    if not isinstance(parsed, ParsedOrder):
        parsed = ParsedOrder.model_validate(parsed)
    if trace:
        u = resp.usage_metadata
        trace.add("interpret", model=model, mode="llm", ms=round((time.perf_counter() - t0) * 1000, 1),
                  input_tokens=getattr(u, "prompt_token_count", None), output_tokens=getattr(u, "candidates_token_count", None))
    return parsed


# ------------------------------------------------------ rule-based fallback
_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_NUM_WORDS = {
    "ek": 1, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "che": 6, "saat": 7,
    "aath": 8, "nau": 9, "das": 10, "baara": 12, "barah": 12, "pandrah": 15, "bees": 20, "pachees": 25, "tees": 30,
    "chalis": 40, "pachas": 50,
    "एक": 1, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
    "बारह": 12, "पंद्रह": 15, "बीस": 20, "पच्चीस": 25, "तीस": 30, "चालीस": 40, "पचास": 50,
    "अठारह": 18, "सोलह": 16, "उन्नीस": 19,
}
_DEV_WORDS = {  # Devanagari transliterations of trade words -> Latin
    "एमएम": "mm", "मिमी": "mm", "मिलीमीटर": "mm", "शीट": "sheet", "सीट": "sheet", "मरीन": "marine",
    "कमर्शियल": "commercial", "प्लाई": "ply", "बीडब्ल्यूपी": "bwp", "बीडब्ल्यूआर": "bwr", "कब्जा": "kabza",
    "हिंज": "hinge", "चैनल": "channel", "हैंडल": "handle", "पट्टी": "patti", "पीस": "pc", "जोड़ी": "pair",
    "कल्पतरु": "kalpataru", "शक्तिमान": "shaktiman", "सागर": "sagar", "मीटर": "m", "सॉफ्ट": "soft",
    "क्लोज": "close", "वाला": "wala", "वाली": "wali", "और": "aur", "भेज": "bhej", "दो": "do",
}
_HW_WORDS = ["hinge", "kabza", "channel", "handle", "hatha", "patti", "edge band", "laminate", "sunmica",
             "liner", "fevicol", "glue", "gum", "adhesive"]
_PLY_WORDS = ["ply", "plywood", "sheet", "mm", "bwp", "bwr", "marine", "commercial", "comm", "mr"]
_PIECE_WORDS = ["shutter", "door", "palla", "side", "shelf", "bottom", "top", "back", "drawer", "partition",
                "skirting", "loft", "base", "patla", "plank"]
_HINGLISH = ["bhai", "bhej", "dena", "chahiye", "wala", "wali", " ka ", " ke ", " ki ", "aur", "sheet ke", "jaldi", "kal"]
_UNIT_MAP = {"sheet": "sheet", "sheets": "sheet", "seet": "sheet", "pc": "pc", "pcs": "pc", "piece": "pc",
             "nos": "pc", "no": "pc", "pair": "pair", "jodi": "pair", "m": "m", "meter": "m", "mtr": "m", "can": "can"}


def detect_language(text: str) -> str:
    if re.search(r"[ऀ-ॿ]", text):
        return "hi"
    t = f" {text.lower()} "
    return "hi-Latn" if sum(w in t for w in _HINGLISH) >= 2 else "en"


_CONS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह",
                 ["k", "kh", "g", "gh", "n", "ch", "chh", "j", "jh", "n", "t", "th", "d", "dh", "n", "t", "th", "d", "dh",
                  "n", "p", "ph", "b", "bh", "m", "y", "r", "l", "v", "sh", "sh", "s", "h"]))
_VOW = dict(zip("अआइईउऊएऐओऔऋ", ["a", "aa", "i", "ee", "u", "oo", "e", "ai", "o", "au", "ri"]))
_MATRA = dict(zip("ािीुूेैोौृ", ["aa", "i", "ee", "u", "oo", "e", "ai", "o", "au", "ri"]))


def transliterate(word: str) -> str:
    """Rough Devanagari -> Latin, enough for fuzzy-matching names like कलपतरु -> kalapataru."""
    out, i = [], 0
    while i < len(word):
        ch = word[i]
        if ch in _CONS:
            out.append(_CONS[ch])
            nxt = word[i + 1] if i + 1 < len(word) else ""
            if nxt in _MATRA:
                out.append(_MATRA[nxt]); i += 1
            elif nxt == "्":
                i += 1
            else:
                out.append("a")
        elif ch in _VOW:
            out.append(_VOW[ch])
        elif ch in "ंँ":
            out.append("n")
        elif ch == "़":
            pass
        else:
            out.append(ch)
        i += 1
    w = "".join(out)
    return w[:-1] if w.endswith("a") and len(w) > 3 and not w.endswith("aa") else w


def _normalise(text: str) -> str:
    t = text.translate(_DEV_DIGITS)
    for dev, lat in sorted(_DEV_WORDS.items(), key=lambda kv: -len(kv[0])):
        t = t.replace(dev, f" {lat} ")
    t = " ".join(str(_NUM_WORDS[w]) if w in _NUM_WORDS else w for w in t.split(" "))
    t = re.sub(r"[\u0900-\u097f]+", lambda m: m.group(0) if m.group(0) in "।" else transliterate(m.group(0)), t)
    t = t.lower().replace("×", "x").replace("*", "x")
    t = re.sub(r"\bdo\s+(sheets?|seet|pcs?|piece|pair|jodi)\b", r"2 \1", t)  # "do sheet" = 2, "bhej do" = send
    t = re.sub(r"(\d)\s*(?:by|x)\s*(\d)", r"\1x\2", t)
    words = re.split(r"(\s+)", t)
    t = "".join(str(_NUM_WORDS[w]) if w in _NUM_WORDS else w for w in words)
    return t


def _fuzzy_mention(text: str, table: dict) -> str | None:
    tokens = re.findall(r"[a-z]+", text)
    aliases = {a: code for code, info in table.items() for a in [info["name"].lower(), *info["aliases"]]}
    for n in (2, 1):  # prefer two-word aliases ("water proof")
        for i in range(len(tokens) - n + 1):
            phrase = " ".join(tokens[i:i + n])
            if phrase in aliases:
                return phrase
            if n == 1 and len(phrase) > 3 and difflib.get_close_matches(
                    phrase, [a for a in aliases if len(a) > 3 and " " not in a], n=1, cutoff=0.78):
                return phrase
    return None


_KNOWN_WORDS = set(
    "please send need needs kindly quote quotation sheets sheet seet bhai bhaiya bhej bhejo dena chahiye wala wali "
    "nos required urgent kal tak aaj jaldi plywood board plain size thick thickness grade order want have give "
    "supply deliver delivery rate price with from same also more only some each total".split()
) | {w for t in (BRANDS, GRADES) for info in t.values() for a in [info["name"], *info["aliases"]] for w in a.lower().split()} \
  | set(_PIECE_WORDS) | {w for h in _HW_WORDS for w in h.split()}

_FOREIGN_BRAND = re.compile(r"\b([a-z]+)\s+(?:ka|ki|ke|wala|wali|brand|company)\b")


def _material(text: str) -> dict:
    thk = re.search(r"(\d{1,2})\s*(?:mm|ml|wala|wali)\b", text)
    size = re.search(r"\b([678])x([34])\b", text)
    grade = _fuzzy_mention(text, GRADES)
    brand = _fuzzy_mention(text, BRANDS)
    if brand is None and grade:  # an unknown word right next to the grade is probably a brand we don't stock
        toks = re.findall(r"[a-z]+", text)
        gi = next((i for i, t in enumerate(toks) if t in grade.split()), None)
        for j in ([gi - 1, gi + 1] if gi is not None else []):
            if 0 <= j < len(toks) and len(toks[j]) > 3 and toks[j] not in _KNOWN_WORDS:
                brand = toks[j]
                break
    if brand is None:  # "century ka", "xyz wala": a brand we may not stock
        stop = {"bhai", "ply", "sheet", "mm", "aur", "ye", "wo", "isme", "plywood"} | set(_PIECE_WORDS)
        for m in _FOREIGN_BRAND.finditer(text):
            w = m.group(1)
            if w not in stop and not w.isdigit() and not _fuzzy_mention(w, GRADES) and len(w) > 3:
                brand = w
                break
    return {"brand": brand, "grade": grade, "thickness_mm": int(thk.group(1)) if thk else None,
            "size": f"{size.group(1)}x{size.group(2)}" if size else None}


def _to_mm(a: int, b: int, assumptions: list[str]) -> tuple[int, int]:
    if max(a, b) <= 120:  # 24x30 written by a carpenter is inches
        if "dimensions under 120 read as inches" not in assumptions:
            assumptions.append("dimensions under 120 read as inches")
        return round(a * 25.4), round(b * 25.4)
    return a, b


_PIECE_RE = re.compile(
    r"(?:(\d+)\s*(?:nos|no|pc|pcs)?\s*)?([a-z][a-z ]{1,25}?)\s*[-:]?\s*(\d{2,4})x(\d{2,4})(?:\s*[-:=]?\s*(\d+)\s*(?:nos|no|pc|pcs)?\b)?")


def parse_rules(text: str, source: str = "text", trace: Trace | None = None) -> ParsedOrder:
    lang = detect_language(text)
    norm = _normalise(text)
    assumptions: list[str] = []
    items: list[ItemRequest] = []
    groups: list[CutGroup] = []
    current: CutGroup | None = None
    customer = None
    m = re.search(r"(?:from|naam|name|customer|-)\s*[:\-]?\s*([a-z][a-z ]{2,30}?)(?:\n|$|,)", norm)
    if m and not any(w in m.group(1) for w in _PLY_WORDS + _HW_WORDS):
        customer = m.group(1).strip()

    for raw_line in re.split(r"[\n;,।]|\.\s|\baur\b|\band\b", norm):
        line = raw_line.strip(" .-")
        if not line:
            continue
        dims = [d for d in re.finditer(r"\b(\d{2,4})x(\d{2,4})\b", line)]
        piece_dims = [d for d in dims if not re.fullmatch(r"[678]x[34]", d.group(0))]
        mat = _material(line)
        if piece_dims and any(w in line for w in _PIECE_WORDS):
            if current is None or (mat["thickness_mm"] and mat["thickness_mm"] != current.material.thickness_mm):
                base = mat if (mat["thickness_mm"] or mat["grade"]) else (current.material.model_dump() if current else mat)
                current = CutGroup(material=Material(**base), pieces=[])
                groups.append(current)
            pm = _PIECE_RE.search(line)
            if pm:
                qty = int(pm.group(1) or pm.group(5) or 1)
                label = re.sub(r"\b(\d+mm|bwp|bwr|mr|marine|commercial|ply|ka|ke|ki)\b", "", pm.group(2)).strip() or "panel"
                l, w = _to_mm(int(pm.group(3)), int(pm.group(4)), assumptions)
                eb = re.search(r"(\d)\s*side\s*(?:patti|edge)", line)
                groups[-1].pieces.append(CutPiece(label=label, length_mm=max(l, w), width_mm=min(l, w), qty=qty,
                                                  edge_band_sides=int(eb.group(1)) if eb else None))
            continue
        if (mat["thickness_mm"] or mat["grade"]) and not piece_dims and not any(w in line for w in _HW_WORDS):
            # material header for the cut list that follows ("18mm bwp:")
            qtym = re.search(r"(\d+(?:\.\d+)?)\s*(sheets?|seet|pc|pcs|nos)\b", line)
            if qtym is None and not re.search(r"\d+\s*$", line):
                current = CutGroup(material=Material(**mat), pieces=[])
                groups.append(current)
                continue
        bare_line = re.sub(r"\b(bhej|bhejo|do|dena|de|chahiye|chaahie|please|pls|bhai|ji)\b", " ", line).strip(" .")
        lone_qty = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(sheets?|seet|pcs?|piece|nos|no|pair|jodi|meter|mtr|m|can)?", bare_line)
        if lone_qty and items and items[-1].qty is None:  # "9mm shaktiman mr 8x4, 10 nos"
            items[-1].qty = float(lone_qty.group(1))
            continue
        qtym = re.search(r"(\d+(?:\.\d+)?)\s*(sheets?|seet|pcs?|piece|nos|no|pair|jodi|meter|mtr|m|can)\b", line)
        is_hw = any(w in line for w in _HW_WORDS)
        is_ply = (mat["thickness_mm"] or mat["grade"] or "ply" in line) and not is_hw
        if not (is_hw or is_ply):
            continue
        qty = float(qtym.group(1)) if qtym else None
        unit = _UNIT_MAP.get(qtym.group(2), qtym.group(2)) if qtym else None
        if qty is None:
            bare = re.findall(r"\b(\d+)\b", re.sub(r"\d+\s*(mm|wala)", "", line))
            qty = float(bare[-1]) if bare else None
        raw = raw_line.strip()
        items.append(ItemRequest(raw_text=raw, kind="hardware" if is_hw else "ply",
                                 material=Material(**mat) if not is_hw else Material(),
                                 qty=qty, unit=unit or ("sheet" if not is_hw else None)))

    groups = [g for g in groups if g.pieces]
    out = ParsedOrder(customer_hint=customer, language=lang, items=items, cut_lists=groups,
                      unit_assumptions=assumptions)
    if trace:
        trace.add("interpret", model="rule-parser", mode="local", items=len(items), cut_groups=len(groups))
    return out


def llm_provider() -> str | None:
    """PLYPILOT_PARSER: auto (default) | gemini | claude | rules."""
    want = os.getenv("PLYPILOT_PARSER", "auto")
    if want in ("gemini", "claude"):
        return want
    if want == "auto":
        if os.getenv("GEMINI_API_KEY"):
            return "gemini"
        if os.getenv("ANTHROPIC_API_KEY"):
            return "claude"
    return None


def interpret(text: str, source: str, trace: Trace | None = None) -> ParsedOrder:
    provider = llm_provider()
    if provider:
        try:
            parsed = (parse_gemini if provider == "gemini" else parse_llm)(text, source, trace)
            if parsed.language not in ("hi", "hi-Latn", "en", "mr"):
                parsed.language = detect_language(text)
            return parsed
        except Exception as e:  # network, auth or refusal: fall back, and say so
            if trace:
                trace.add("interpret", model=provider, mode="llm", error=str(e)[:200], fallback="rule-parser")
    return parse_rules(text, source, trace)
