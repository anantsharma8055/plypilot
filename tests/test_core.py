import json
import random
from pathlib import Path

import pytest

from app import matcher, sie
from app.bom import build_bom, hinges_for_height
from app.catalogue import CUSTOMER_BY_ID
from app.interpret import parse_rules, detect_language, transliterate
from app.packer import Piece, pack, KERF_MM, TRIM_MM
from app.replies import guard
from app.rules import check_credit, price_line

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.delenv("SIE_API_KEY", raising=False)
    monkeypatch.delenv("SIE_BASE_URL", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("PLYPILOT_PARSER", raising=False)
    monkeypatch.setattr(matcher, "ALIAS_FILE", tmp_path / "aliases.json")
    from app import pipeline
    monkeypatch.setattr(pipeline, "ORDERS_DIR", tmp_path / "orders")
    from app import settings
    monkeypatch.setattr(settings, "SETTINGS_FILE", tmp_path / "settings.json")


# ------------------------------------------------------------------ packer
def _overlap(a, b):
    return not (a.x + a.length + KERF_MM <= b.x or b.x + b.length + KERF_MM <= a.x or
                a.y + a.width + KERF_MM <= b.y or b.y + b.width + KERF_MM <= a.y)


@pytest.mark.parametrize("seed", range(25))
def test_packing_is_physically_valid(seed):
    rnd = random.Random(seed)
    pieces = [Piece(f"p{i}", rnd.randint(150, 2000), rnd.randint(100, 1100), rnd.randint(1, 4)) for i in range(rnd.randint(1, 12))]
    res = pack(pieces)
    placed = [p for s in res.sheets for p in s.placements]
    assert len(placed) + len(res.unplaceable) == sum(p.qty for p in pieces)
    assert res.sheet_count >= res.lower_bound
    for s in res.sheets:
        for p in s.placements:
            assert p.x >= TRIM_MM and p.y >= TRIM_MM
            assert p.x + p.length <= s.length - TRIM_MM and p.y + p.width <= s.width - TRIM_MM
        for i, a in enumerate(s.placements):
            for b in s.placements[i + 1:]:
                assert not _overlap(a, b), f"{a} overlaps {b}"


def test_oversize_piece_reported_not_placed():
    res = pack([Piece("worktop", 3000, 600)])
    assert res.sheet_count == 0 and res.unplaceable[0].label == "worktop"


def test_rotation_respected_when_locked():
    res = pack([Piece("grain", 1200, 2400, can_rotate=False)])
    assert res.unplaceable  # 1200 wide x 2400 long does not fit a 2440x1220 sheet without turning it


def test_bom_hardware_rules():
    bom = build_bom([{"material": {"thickness_mm": 18, "grade": "bwp"}, "pieces": [
        {"label": "shutter", "length": 2100, "width": 450, "qty": 2, "edge_band_sides": 4},
        {"label": "drawer front", "length": 860, "width": 180, "qty": 3, "edge_band_sides": 4}]}])
    q = {l["query"].split()[0]: l["qty"] for l in bom["lines"]}
    assert hinges_for_height(2100) == 4 and q["hinge"] == 8
    assert q["telescopic"] == 3 and q["handle"] == 5
    expected_eb = round(((2100 * 2 + 450 * 2) * 2 + (860 * 2 + 180 * 2) * 3) / 1000 * 1.1, 1)
    assert q["edge"] == expected_eb


# ------------------------------------------------------------- interpret
def test_language_detection():
    assert detect_language("सलीम भाई 18mm शीट") == "hi"
    assert detect_language("Bhai 18mm commercial ke 10 sheet bhej dena") == "hi-Latn"
    assert detect_language("Please send 10 sheets of 18mm BWP") == "en"


def test_transliteration_supports_fuzzy_brand_match():
    assert transliterate("कल्पतरु") == "kalpataru"


def test_rule_parser_item_and_cutlist():
    p = parse_rules("18mm BWP Kalptru\nshutter 720x450 - 6 nos\nside 720x560 - 4 nos\nsoft close kabza 20 pc")
    assert len(p.cut_lists) == 1 and len(p.cut_lists[0].pieces) == 2
    assert p.cut_lists[0].material.thickness_mm == 18
    assert p.items[0].kind == "hardware" and p.items[0].qty == 20


def test_inches_are_converted():
    p = parse_rules("18mm bwp\nshutter 30x18 - 2 nos")
    piece = p.cut_lists[0].pieces[0]
    assert (piece.length_mm, piece.width_mm) == (762, 457) and p.unit_assumptions


# --------------------------------------------------------------- matcher
def test_typo_brand_resolves():
    code, conf, _ = matcher.resolve_attribute("brand", "kalptru")
    assert code == "KAL" and conf >= matcher.MATCH_THRESHOLD


def test_unknown_brand_is_not_guessed():
    r = matcher.match_ply({"material": {"brand": "century", "grade": "bwp", "thickness_mm": 18}}, None)
    assert r.status == "not_found"


def test_ambiguous_grade_asks():
    r = matcher.match_ply({"material": {"grade": "commercial", "thickness_mm": 18}}, CUSTOMER_BY_ID["C005"])
    assert r.status == "ambiguous" and len(r.candidates) == 3


def test_history_breaks_tie():
    r = matcher.match_ply({"material": {"grade": "commercial", "thickness_mm": 18}}, CUSTOMER_BY_ID["C001"])
    assert r.status == "matched" and r.sku == "PLY-SHK-MR-18-8X4" and r.assumptions


def test_learned_correction_is_reused():
    mat = {"grade": "commercial", "thickness_mm": 18}
    matcher.learn_alias(matcher.ply_key(mat, "C005"), "PLY-SAG-MR-18-8X4")
    r = matcher.match_ply({"material": mat}, CUSTOMER_BY_ID["C005"])
    assert r.status == "matched" and r.sku == "PLY-SAG-MR-18-8X4"


# ----------------------------------------------------------------- rules
def test_credit_rules():
    assert check_credit(CUSTOMER_BY_ID["C003"], 100)["status"] == "hold"  # overdue
    assert check_credit(CUSTOMER_BY_ID["C001"], 200000)["status"] == "hold"  # over limit
    assert check_credit(CUSTOMER_BY_ID["C001"], 1000)["status"] == "ok"
    assert check_credit(CUSTOMER_BY_ID["C004"], 1000)["status"] == "advance"


def test_pricing_arithmetic():
    l = price_line("PLY-KAL-BWP-18-8X4", 3, CUSTOMER_BY_ID["C001"])
    assert l["list_rate"] == 128 * 32
    assert l["unit_rate"] == round(4096 * 0.94, 2)
    assert l["amount"] == round(l["taxable"] * 1.18, 2)


def test_guard_blocks_invented_amount():
    g = guard("Total Rs 9,999 only", lang="en", allowed_amounts=[1000.0], commits_money=True)
    assert not g["passed"] and g["send_policy"] == "blocked"


def test_guard_blocks_wrong_script():
    g = guard("Namaste, quote ready", lang="hi", allowed_amounts=[], commits_money=False)
    assert not g["passed"]


# --------------------------------------------------------- demo end to end
def test_demo_cases_reach_expected_decision():
    from app.pipeline import process
    cases = json.loads((ROOT / "demo/cases/manifest.json").read_text())
    for c in cases:
        p = ROOT / "demo/cases" / c["file"]
        r = process(filename=p.name, data=p.read_bytes(), path=p, customer_id=c["customer_id"])
        assert r["decision"] == c["expect"], (c["file"], r["reasons"])
        for m in r["messages"]:
            assert m["guard"]["passed"], m
            if m["commits_money"]:
                assert m["status"] == "pending_approval"


def test_llm_provider_selection(monkeypatch):
    from app.interpret import llm_provider
    assert llm_provider() is None
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert llm_provider() == "claude"
    monkeypatch.setenv("GEMINI_API_KEY", "y")
    assert llm_provider() == "gemini"
    monkeypatch.setenv("PLYPILOT_PARSER", "rules")
    assert llm_provider() is None


def test_llm_failure_falls_back_to_rules(monkeypatch):
    from app import interpret as it
    monkeypatch.setenv("GEMINI_API_KEY", "bad")
    monkeypatch.setattr(it, "parse_gemini", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("401")))
    t = sie.Trace()
    p = it.interpret("kalpataru marine 12mm 5 sheet", "whatsapp_text", t)
    assert p.items and any(s.get("fallback") == "rule-parser" for s in t.steps)


# ------------------------------------------------------------ review edits
def _demo(i):
    from app import pipeline
    c = json.loads((ROOT / "demo/cases/manifest.json").read_text())[i]
    path = ROOT / "demo/cases" / c["file"]
    return pipeline.process(filename=path.name, data=path.read_bytes(), path=path, customer_id=c["customer_id"])


def test_dealer_pick_resolves_ambiguous_line_and_reprices():
    from app import pipeline
    r = _demo(3)  # '18mm commercial' fits several brands
    assert r["decision"] == "needs_clarification" and r["quote"]["grand_total"] == 0
    i = next(i for i, l in enumerate(r["lines"]) if l["status"] == "needs_clarification")
    sku = r["lines"][i]["match"]["candidates"][0]["sku"]
    r2 = pipeline.edit(r["id"], lines=[{"index": i, "sku": sku}])
    assert r2["lines"][i]["status"] in ("ok", "stock_short") and r2["lines"][i]["match"]["confidence"] == 1.0
    assert r2["quote"]["grand_total"] > 0
    assert all(m["status"] == "unchecked" for m in r2["messages"])  # guard re-runs before sending


def test_qty_edit_changes_totals_and_approve_needs_clear_order():
    from app import pipeline
    r = _demo(0)
    assert r["decision"] == "ready_for_approval"
    i = next(i for i, l in enumerate(r["lines"]) if l["kind"] == "ply")
    before = r["quote"]["grand_total"]
    r2 = pipeline.edit(r["id"], lines=[{"index": i, "qty": r["lines"][i]["qty"] + 1}])
    assert r2["quote"]["grand_total"] > before
    r3 = pipeline.approve(r["id"], "Anil")
    assert r3["status"] == "approved" and any(m["type"] == "quote" for m in r3["outbox"])
    with pytest.raises(ValueError):
        pipeline.edit(r["id"], lines=[{"index": i, "qty": 1}])  # locked after approval


def test_hold_blocks_approval_and_clarify_goes_out():
    from app import pipeline
    r = _demo(4)
    assert r["status"] == "on_hold"
    with pytest.raises(ValueError):
        pipeline.approve(r["id"], "Anil")
    r2 = pipeline.send_clarification(r["id"], r["messages"][0]["text"])
    assert r2["outbox"][-1]["status"] == "sent"


def test_approved_quote_reserves_stock():
    from app import pipeline
    r = pipeline.approve(_demo(0)["id"], "Anil")
    held = pipeline.reserved_stock()
    assert all(held[l["sku"]] >= l["qty"] for l in r["quote"]["lines"])


def test_settings_change_gst():
    from app import settings
    from app.rules import price_line
    settings.update({"tax": {"gst_hardware_pct": 12}})
    assert price_line("HNG-SC-35", 1, CUSTOMER_BY_ID["C001"])["gst_pct"] == 12


# ------------------------------------------------------- billing-database rows
def test_billing_app_rows_map_to_products():
    from app.catalogue import product_from_row, BRANDS
    ply = product_from_row({"id": "prod_1", "name": "Marine Plywood BWP", "category": "Plywood", "brand": "Oakline",
                            "thickness": "18 mm", "size": "8 X 4", "pricingType": "area", "length": 8, "breadth": 4,
                            "purchasePrice": 98, "sellingPrice": 118, "quantity": 12})
    assert (ply.category, ply.grade, ply.thickness_mm, ply.size, ply.rate, ply.cost) == ("ply", "BWP", 18, "8x4", 3776.0, 3136.0)
    assert BRANDS[ply.brand]["name"] == "Oakline"
    plain = product_from_row({"id": "prod_2", "name": "Plywood", "category": "Plywood", "brand": "Oakline", "thickness": "12mm",
                              "size": None, "pricingType": "area", "length": 8, "breadth": 4, "purchasePrice": 0, "sellingPrice": 50, "quantity": 3})
    assert plain.grade is None and plain.category == "ply" and plain.brand == ply.brand  # grade not guessed; brand code reused
    bare = product_from_row({"id": "prod_5", "name": "himsagar", "category": "a", "brand": "himsagar", "thickness": "12mm", "size": None,
                             "pricingType": "area", "length": 7, "breadth": 3, "purchasePrice": 0, "sellingPrice": 50, "quantity": 4})
    assert (bare.category, bare.size, bare.name) == ("ply", "7x3", "Himsagar 12mm 7x3")
    lam = product_from_row({"id": "prod_3", "name": "Sunmica 1mm White", "category": "Laminate", "brand": "X", "thickness": "1mm",
                            "size": "8x4", "pricingType": "area", "purchasePrice": 38, "sellingPrice": 45, "quantity": 20})
    assert lam.category == "hardware" and lam.display_group == "Laminates" and lam.unit == "sheet"
    hw = product_from_row({"id": "prod_4", "name": "Soft Close Hinge", "category": "Hardware", "brand": "Y", "pricingType": "unit",
                           "purchasePrice": 120, "sellingPrice": 165, "quantity": 200, "pp_unit": "pc", "pp_aliases": ["kabza"]})
    assert (hw.unit, hw.rate, hw.display_group) == ("pc", 165, "Hardware") and "kabza" in hw.aliases
    for code in [c for c in BRANDS if BRANDS[c]["name"] in ("Oakline", "Unbranded", "Himsagar")]:
        del BRANDS[code]
