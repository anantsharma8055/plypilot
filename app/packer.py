"""Cut-list optimiser: fits rectangular panels onto standard sheets.

Deterministic guillotine packing (every cut runs edge to edge, the way a
panel saw cuts), best-short-side-fit, pieces sorted by area. It is not
guaranteed optimal, so every result also reports the area lower bound:
the fewest sheets any layout could possibly use.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

KERF_MM = 4  # saw blade width lost on every cut
TRIM_MM = 10  # damaged factory edge trimmed off each side of a sheet


@dataclass
class Piece:
    label: str
    length: int  # mm, along the grain / sheet length
    width: int  # mm
    qty: int = 1
    can_rotate: bool = True
    edge_band_sides: int = 0  # how many long+short edges get edge banding (0-4)


@dataclass
class Placement:
    label: str
    x: int
    y: int
    length: int
    width: int
    rotated: bool


@dataclass
class Sheet:
    index: int
    length: int
    width: int
    placements: list[Placement] = field(default_factory=list)
    free: list[tuple[int, int, int, int]] = field(default_factory=list)  # x, y, l, w

    @property
    def used_area(self) -> int:
        return sum(p.length * p.width for p in self.placements)

    @property
    def utilisation(self) -> float:
        return self.used_area / (self.length * self.width)


@dataclass
class PackResult:
    sheet_length: int
    sheet_width: int
    sheets: list[Sheet]
    lower_bound: int
    unplaceable: list[Piece]
    pieces_total: int

    @property
    def sheet_count(self) -> int:
        return len(self.sheets)

    @property
    def utilisation(self) -> float:
        if not self.sheets:
            return 0.0
        used = sum(s.used_area for s in self.sheets)
        return used / (len(self.sheets) * self.sheet_length * self.sheet_width)

    def to_dict(self) -> dict:
        return {
            "sheet_size_mm": [self.sheet_length, self.sheet_width],
            "sheet_count": self.sheet_count,
            "lower_bound_sheets": self.lower_bound,
            "utilisation_pct": round(self.utilisation * 100, 1),
            "waste_sqft": round(sum((s.length * s.width - s.used_area) for s in self.sheets) / 92903.04, 1),
            "pieces_total": self.pieces_total,
            "unplaceable": [p.label for p in self.unplaceable],
            "kerf_mm": KERF_MM,
            "trim_mm": TRIM_MM,
            "sheets": [
                {
                    "index": s.index,
                    "utilisation_pct": round(s.utilisation * 100, 1),
                    "placements": [vars(p) for p in s.placements],
                }
                for s in self.sheets
            ],
        }


def _fits(l: int, w: int, fl: int, fw: int) -> bool:
    return l <= fl and w <= fw


def _new_sheet(index: int, length: int, width: int) -> Sheet:
    s = Sheet(index=index, length=length, width=width)
    s.free = [(TRIM_MM, TRIM_MM, length - 2 * TRIM_MM, width - 2 * TRIM_MM)]
    return s


def _place(sheet: Sheet, fi: int, label: str, l: int, w: int, rotated: bool) -> None:
    x, y, fl, fw = sheet.free.pop(fi)
    sheet.placements.append(Placement(label, x, y, l, w, rotated))
    # Space left to the right of the piece and above it, each cut including kerf.
    right_l, top_w = fl - l - KERF_MM, fw - w - KERF_MM
    # Guillotine split: cut along the axis that leaves the larger usable rectangle.
    if right_l * fw > fl * top_w:
        right = (x + l + KERF_MM, y, right_l, fw)
        top = (x, y + w + KERF_MM, l, top_w)
    else:
        right = (x + l + KERF_MM, y, right_l, w)
        top = (x, y + w + KERF_MM, fl, top_w)
    for r in (right, top):
        if r[2] > 0 and r[3] > 0:
            sheet.free.append(r)


def pack(pieces: list[Piece], sheet_length: int = 2440, sheet_width: int = 1220) -> PackResult:
    usable_l, usable_w = sheet_length - 2 * TRIM_MM, sheet_width - 2 * TRIM_MM
    flat: list[Piece] = []
    unplaceable: list[Piece] = []
    for p in pieces:
        for _ in range(max(0, p.qty)):
            one = Piece(p.label, p.length, p.width, 1, p.can_rotate, p.edge_band_sides)
            fits = _fits(one.length, one.width, usable_l, usable_w) or (
                one.can_rotate and _fits(one.width, one.length, usable_l, usable_w))
            (flat if fits else unplaceable).append(one)

    flat.sort(key=lambda p: (p.length * p.width, max(p.length, p.width)), reverse=True)
    sheets: list[Sheet] = []
    for p in flat:
        best = None  # (score, sheet, free_index, l, w, rotated)
        for s in sheets:
            for fi, (_, _, fl, fw) in enumerate(s.free):
                options = [(p.length, p.width, False)]
                if p.can_rotate and p.length != p.width:
                    options.append((p.width, p.length, True))
                for l, w, rot in options:
                    if _fits(l, w, fl, fw):
                        score = min(fl - l, fw - w)
                        if best is None or score < best[0]:
                            best = (score, s, fi, l, w, rot)
        if best is None:
            s = _new_sheet(len(sheets) + 1, sheet_length, sheet_width)
            sheets.append(s)
            if _fits(p.length, p.width, usable_l, usable_w):
                _place(s, 0, p.label, p.length, p.width, False)
            else:
                _place(s, 0, p.label, p.width, p.length, True)
        else:
            _, s, fi, l, w, rot = best
            _place(s, fi, p.label, l, w, rot)

    total_area = sum(p.length * p.width for p in flat)
    lower = math.ceil(total_area / (usable_l * usable_w)) if flat else 0
    return PackResult(sheet_length, sheet_width, sheets, lower, unplaceable, len(flat) + len(unplaceable))


def edge_band_metres(pieces: list[Piece]) -> float:
    """Edge banding needed: banded sides x qty, plus 10% wastage on corners/trim."""
    total_mm = 0
    for p in pieces:
        sides = max(0, min(4, p.edge_band_sides))
        # Band long edges first, then short edges.
        edges = [p.length, p.length, p.width, p.width][:sides]
        total_mm += sum(edges) * p.qty
    return round(total_mm / 1000 * 1.10, 1)
