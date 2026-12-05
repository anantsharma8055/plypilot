"""Cut list -> bill of materials.

Turns the panels a carpenter writes down into the things a dealer sells:
plywood sheets (via the packer), edge banding, hinges, channels and handles.
Every number carries the rule that produced it, so the quote can show its working.
"""
from __future__ import annotations

import re

from .catalogue import SHEET_SIZES
from .packer import Piece, pack, edge_band_metres

SHUTTER_WORDS = ("shutter", "door", "darwaza", "palla", "pallaa")
DRAWER_WORDS = ("drawer", "draz", "daraz", "drawar")


def _is(label: str, words: tuple[str, ...]) -> bool:
    l = label.lower()
    return any(w in l for w in words)


def hinges_for_height(h_mm: int) -> int:
    """Hinges per shutter by height: the usual carpenter rule of thumb."""
    if h_mm <= 900:
        return 2
    if h_mm <= 1600:
        return 3
    return 4


def build_bom(groups: list[dict], hinge_type: str = "soft close") -> dict:
    """groups: [{"material": {"thickness_mm", "grade", "brand", "size"}, "pieces": [Piece-like dicts]}]

    Returns {"lines": [...requested lines for the matcher...], "packing": [...], "working": [...]}.
    """
    lines: list[dict] = []
    packing: list[dict] = []
    working: list[str] = []
    all_pieces: list[Piece] = []

    for g in groups:
        mat = g["material"]
        pieces = [Piece(label=p["label"], length=int(p["length"]), width=int(p["width"]),
                        qty=int(p.get("qty", 1)), can_rotate=p.get("can_rotate", True),
                        edge_band_sides=int(p.get("edge_band_sides", 0))) for p in g["pieces"]]
        all_pieces += pieces
        size = mat.get("size") or "8x4"
        sl, sw = SHEET_SIZES.get(size, SHEET_SIZES["8x4"])
        result = pack(pieces, sl, sw)
        desc = " ".join(str(x) for x in [mat.get("brand") or "", mat.get("grade") or "",
                                          f"{mat.get('thickness_mm')}mm" if mat.get("thickness_mm") else "", size] if x).strip()
        packing.append({"material": mat, "description": desc, **result.to_dict()})
        working.append(
            f"{desc}: {result.pieces_total} panels packed onto {result.sheet_count} sheet(s) "
            f"(area lower bound {result.lower_bound}, utilisation {result.utilisation * 100:.0f}%)")
        if result.unplaceable:
            working.append(f"WARNING: {', '.join(p.label for p in result.unplaceable)} larger than a {size} sheet")
        lines.append({"kind": "ply", "query": desc, "qty": result.sheet_count, "unit": "sheet",
                      "material": mat, "source": "cut-list packing"})

    eb = edge_band_metres(all_pieces)
    if eb > 0:
        lines.append({"kind": "hardware", "query": "edge band patti 22mm", "qty": eb, "unit": "m",
                      "source": "sum of banded edges + 10% wastage"})
        working.append(f"Edge band: banded edges total {eb / 1.1:.1f} m + 10% wastage = {eb} m")

    hinges = 0
    shutters = 0
    drawers = 0
    for p in all_pieces:
        if _is(p.label, SHUTTER_WORDS):
            shutters += p.qty
            n = hinges_for_height(max(p.length, p.width))
            hinges += n * p.qty
            working.append(f"{p.qty} x {p.label} ({max(p.length, p.width)}mm tall) -> {n} hinges each")
        elif _is(p.label, DRAWER_WORDS) and re.search(r"front|face|samne", p.label.lower()):
            drawers += p.qty
    if hinges:
        lines.append({"kind": "hardware", "query": f"hinge {hinge_type}", "qty": hinges, "unit": "pc",
                      "source": "2 hinges up to 900mm, 3 up to 1600mm, 4 above"})
    if drawers:
        lines.append({"kind": "hardware", "query": "telescopic drawer channel 18 inch", "qty": drawers, "unit": "pair",
                      "source": "1 pair per drawer front"})
        working.append(f"{drawers} drawer front(s) -> {drawers} channel pair(s)")
    if shutters + drawers:
        lines.append({"kind": "hardware", "query": "handle ss", "qty": shutters + drawers, "unit": "pc",
                      "source": "1 handle per shutter and drawer front"})
    return {"lines": lines, "packing": packing, "working": working}
