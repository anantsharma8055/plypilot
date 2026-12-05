"""Synthetic dealer catalogue, customers and stock.

All brands, prices and customers here are fictional demo data. Replace
app/data/*.json with a real dealer's export to run on real data.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path


# Where PlyPilot keeps its working files when no database is set. Vercel's filesystem is read-only
# apart from /tmp, so there the files live in /tmp (they last only as long as the instance).
DATA_DIR = Path(os.environ.get("PLYPILOT_DATA_DIR")
                or ("/tmp/plypilot" if os.environ.get("VERCEL") else Path(__file__).parent / "data"))

# Standard sheet sizes in mm, keyed by the trade name ("8x4" = 8 ft x 4 ft).
SHEET_SIZES = {
    "8x4": (2440, 1220),
    "7x4": (2135, 1220),
    "8x3": (2440, 915),
    "6x4": (1830, 1220),
}

GRADES = {
    "MR": {"name": "Commercial (MR)", "aliases": ["commercial", "comm", "mr", "kamersial", "commercial ply", "normal"]},
    "BWR": {"name": "BWR", "aliases": ["bwr", "water resistant", "semi marine"]},
    "BWP": {"name": "BWP Marine", "aliases": ["bwp", "marine", "waterproof", "water proof", "marin"]},
}

BRANDS = {
    "KAL": {"name": "Kalpataru", "aliases": ["kalpataru", "kalptaru", "kt", "kalpa"], "tier": "premium"},
    "SHK": {"name": "Shaktiman", "aliases": ["shaktiman", "shakti", "shaktimaan"], "tier": "mid"},
    "SAG": {"name": "Sagar", "aliases": ["sagar", "saagar"], "tier": "economy"},
}

# Base rate in Rs per sq ft by (brand, grade, thickness_mm). Synthetic.
_PLY_RATES = {
    ("KAL", "BWP"): {6: 62, 9: 78, 12: 96, 16: 118, 18: 128, 19: 134},
    ("KAL", "BWR"): {12: 82, 18: 108},
    ("KAL", "MR"): {6: 38, 12: 58, 18: 82},
    ("SHK", "BWP"): {12: 84, 18: 112, 19: 118},
    ("SHK", "MR"): {6: 32, 9: 40, 12: 49, 16: 62, 18: 68},
    ("SAG", "MR"): {6: 26, 12: 41, 18: 56},
    ("SAG", "BWR"): {18: 79},
}

# Sheets in stock by (brand, grade, thickness, size). Anything missing = 0.
_PLY_STOCK = {
    ("KAL", "BWP", 18, "8x4"): 40, ("KAL", "BWP", 12, "8x4"): 25, ("KAL", "BWP", 6, "8x4"): 30,
    ("KAL", "BWP", 9, "8x4"): 12, ("KAL", "BWP", 16, "8x4"): 8, ("KAL", "BWP", 19, "8x4"): 6,
    ("KAL", "BWR", 18, "8x4"): 18, ("KAL", "BWR", 12, "8x4"): 10,
    ("KAL", "MR", 18, "8x4"): 22, ("KAL", "MR", 12, "8x4"): 14, ("KAL", "MR", 6, "8x4"): 20,
    ("SHK", "BWP", 18, "8x4"): 4, ("SHK", "BWP", 12, "8x4"): 9, ("SHK", "BWP", 19, "8x4"): 0,
    ("SHK", "MR", 18, "8x4"): 60, ("SHK", "MR", 18, "7x4"): 15, ("SHK", "MR", 12, "8x4"): 35,
    ("SHK", "MR", 6, "8x4"): 50, ("SHK", "MR", 9, "8x4"): 10, ("SHK", "MR", 16, "8x4"): 6,
    ("SAG", "MR", 18, "8x4"): 30, ("SAG", "MR", 12, "8x4"): 25, ("SAG", "MR", 6, "8x4"): 40,
    ("SAG", "BWR", 18, "8x4"): 16, ("SAG", "MR", 18, "6x4"): 12,
}

# Sizes each (brand, grade) line is sold in.
_PLY_SIZES = {
    ("SHK", "MR"): ["8x4", "7x4"],
    ("SAG", "MR"): ["8x4", "6x4"],
}

_HARDWARE = [
    # sku, name, unit, rate, stock, aliases
    ("LAM-1MM-WHT", "Laminate 1mm Frosty White 8x4", "sheet", 1450, 30, ["white laminate", "safed laminate", "sunmica white", "frosty white"]),
    ("LAM-1MM-WAL", "Laminate 1mm Walnut Matt 8x4", "sheet", 1650, 18, ["walnut laminate", "wood laminate", "sunmica walnut"]),
    ("LAM-08-LINER", "Liner Laminate 0.8mm 8x4", "sheet", 720, 60, ["liner", "inner laminate", "andar ka laminate"]),
    ("EB-22-WHT", "Edge Band 22mm x 0.8mm White", "m", 9, 2000, ["edge band", "patti", "edge banding white", "pvc patti"]),
    ("EB-22-WAL", "Edge Band 22mm x 0.8mm Walnut", "m", 11, 600, ["walnut patti", "edge band walnut"]),
    ("HNG-SC-35", "Hinge Soft-Close 35mm Full Overlay", "pc", 165, 300, ["soft close hinge", "hinge", "kabza", "auto hinge"]),
    ("HNG-NM-35", "Hinge Normal 35mm Full Overlay", "pc", 55, 500, ["normal hinge", "sasta hinge", "kabza", "hinge"]),
    ("CH-TEL-18", "Telescopic Channel 18 inch (pair)", "pair", 420, 80, ["channel", "drawer channel", "telescopic", "18 inch channel"]),
    ("CH-TEL-20", "Telescopic Channel 20 inch (pair)", "pair", 460, 40, ["20 inch channel"]),
    ("HDL-SS-128", "Handle SS 128mm", "pc", 95, 200, ["handle", "ss handle", "hatha"]),
    ("ADH-FV-5", "Fevibond-type Adhesive 5kg", "can", 980, 25, ["fevicol", "gum", "adhesive", "glue"]),
]

DEFAULT_CUSTOMERS = [
    {"id": "C001", "name": "Ramesh Kumar (Carpenter)", "aliases": ["ramesh", "ramesh mistri", "ramesh bhai"], "phone": "+91-98xxxxxx01",
     "type": "carpenter", "language": "hi-Latn", "credit_limit": 150000, "outstanding": 42000, "overdue_days": 0,
     "discount_pct": {"ply": 6, "hardware": 4}, "usual_brands": {"BWP": "KAL", "MR": "SHK"}},
    {"id": "C002", "name": "Shree Interiors (Contractor)", "aliases": ["shree interiors", "shree", "gupta ji"], "phone": "+91-98xxxxxx02",
     "type": "contractor", "language": "en", "credit_limit": 500000, "outstanding": 180000, "overdue_days": 12,
     "discount_pct": {"ply": 9, "hardware": 6}, "usual_brands": {"MR": "SHK", "BWR": "KAL"}},
    {"id": "C003", "name": "Mohd. Salim Furniture Works", "aliases": ["salim", "salim bhai", "salim furniture"], "phone": "+91-98xxxxxx03",
     "type": "carpenter", "language": "hi", "credit_limit": 100000, "outstanding": 96500, "overdue_days": 47,
     "discount_pct": {"ply": 5, "hardware": 3}},
    {"id": "C004", "name": "Walk-in Retail", "aliases": ["retail", "cash"], "phone": "",
     "type": "retail", "language": "en", "credit_limit": 0, "outstanding": 0, "overdue_days": 0,
     "discount_pct": {"ply": 0, "hardware": 0}},
    {"id": "C005", "name": "Verma Modular Kitchens", "aliases": ["verma", "verma ji", "verma kitchens"], "phone": "+91-98xxxxxx05",
     "type": "contractor", "language": "hi-Latn", "credit_limit": 300000, "outstanding": 60000, "overdue_days": 0,
     "discount_pct": {"ply": 8, "hardware": 5}, "usual_brands": {"BWP": "KAL"}},
]

GST_PCT = {"ply": 18, "hardware": 18}
MAX_OVERDUE_DAYS = 30  # credit rule: no new credit if any bill is older than this


@dataclass
class Product:
    sku: str
    name: str
    category: str  # "ply" | "hardware"
    unit: str  # "sheet" | "m" | "pc" | "pair" | "can"
    rate: float  # Rs per unit (ply: per sheet, derived from sq ft rate)
    stock: int
    aliases: list[str] = field(default_factory=list)
    brand: str | None = None
    grade: str | None = None
    thickness_mm: int | None = None
    size: str | None = None
    rate_per_sqft: float | None = None
    group: str | None = None  # Plywood | Laminates | Hardware | Others (display)
    dimensions: str | None = None  # free text for non-ply items, e.g. "22mm x 0.8mm"
    reorder_level: int | None = None
    cost: float | None = None  # purchase price per unit, from the dealer's own data (never shown to customers)

    @property
    def display_group(self) -> str:
        if self.group:
            return self.group
        if self.category == "ply":
            return "Plywood"
        if self.sku.startswith("LAM"):
            return "Laminates"
        if self.sku.split("-")[0] in ("HNG", "CH", "HDL", "EB"):
            return "Hardware"
        return "Others"

    @property
    def display_dims(self) -> str:
        if self.size in SHEET_SIZES:
            l, w = SHEET_SIZES[self.size]
            return f"{self.size.replace('x', ' × ')} ft ({l} × {w} mm)"
        return self.dimensions or "—"

    @property
    def search_text(self) -> str:
        parts = [self.name, *self.aliases]
        if self.category == "ply":
            b = BRANDS[self.brand]
            g = GRADES[self.grade]["aliases"] if self.grade in GRADES else []
            parts += [f"{self.thickness_mm}mm", f"{self.thickness_mm} mm", self.size,
                      *b["aliases"], *g, "plywood", "ply"]
        return " | ".join(parts)

    def to_dict(self) -> dict:
        return asdict(self) | {"display_group": self.display_group, "display_dims": self.display_dims}


def _sqft(size: str) -> float:
    a, b = size.split("x")
    return float(a) * float(b)


def build_catalogue() -> list[Product]:
    products: list[Product] = []
    for (brand, grade), by_thk in _PLY_RATES.items():
        for thk, rate_sqft in by_thk.items():
            for size in _PLY_SIZES.get((brand, grade), ["8x4"]):
                sku = f"PLY-{brand}-{grade}-{thk}-{size.replace('x', 'X')}"
                name = f"{BRANDS[brand]['name']} {GRADES[grade]['name']} {thk}mm {size}"
                products.append(Product(
                    sku=sku, name=name, category="ply", unit="sheet",
                    rate=round(rate_sqft * _sqft(size), 2), stock=_PLY_STOCK.get((brand, grade, thk, size), 0),
                    brand=brand, grade=grade, thickness_mm=thk, size=size, rate_per_sqft=rate_sqft,
                ))
    for sku, name, unit, rate, stock, aliases in _HARDWARE:
        thk, dims = _HW_META.get(sku, (None, None))
        products.append(Product(sku=sku, name=name, category="hardware", unit=unit, rate=rate, stock=stock,
                                aliases=aliases, thickness_mm=thk, dimensions=dims))
    return products


# thickness (mm) and dimensions shown in the catalogue for non-ply items
_HW_META = {
    "LAM-1MM-WHT": (1, "8 × 4 ft"), "LAM-1MM-WAL": (1, "8 × 4 ft"), "LAM-08-LINER": (0.8, "8 × 4 ft"),
    "EB-22-WHT": (0.8, "22 mm wide"), "EB-22-WAL": (0.8, "22 mm wide"),
    "HNG-SC-35": (None, "35 mm cup"), "HNG-NM-35": (None, "35 mm cup"),
    "CH-TEL-18": (None, "18 in (450 mm)"), "CH-TEL-20": (None, "20 in (500 mm)"),
    "HDL-SS-128": (None, "128 mm c/c"), "ADH-FV-5": (None, "5 kg"),
}
CATALOGUE_FILE = DATA_DIR / "catalogue.json"
def _use_saved_data() -> bool:
    # PLYPILOT_DATA=demo forces the synthetic data (tests, eval, a clean demo).
    return os.environ.get("PLYPILOT_DATA", "").lower() != "demo"


# ------------------------------------------------- products from the shop's billing database
_NOT_PLY = ("laminate", "sunmica", "mica", "liner", "veneer", "block board", "blockboard", "flush door", "door", "mdf", "hdhmr", "particle")
_GRADE_WORDS = [("BWP", ("bwp", "marine", "waterproof", "water proof")), ("BWR", ("bwr", "semi marine", "water resistant")),
                ("MR", ("mr", "commercial", "comm", "kamersial"))]
_KNOWN_FT = {(8, 4): (2440, 1220), (7, 4): (2135, 1220), (8, 3): (2440, 915), (6, 4): (1830, 1220), (7, 3): (2135, 915), (6, 3): (1830, 915)}


def _num(v) -> float | None:
    m = re.search(r"\d+(?:\.\d+)?", str(v or ""))
    if not m:
        return None
    x = float(m.group())
    return int(x) if x.is_integer() else x


def _grade_of(text: str) -> str | None:
    words = set(re.findall(r"[a-z]+", text.lower()))
    low = text.lower()
    for code, keys in _GRADE_WORDS:
        if any((k in words) if " " not in k else (k in low) for k in keys):
            return code
    return None


def _size_of(row: dict) -> str | None:
    """'8x4', '8 X 4', '8*4 ft' or length/breadth in feet -> '8x4' (and register its size in mm)."""
    nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", str(row.get("size") or ""))][:2]
    if len(nums) < 2 and row.get("length") and row.get("breadth"):
        nums = [float(row["length"]), float(row["breadth"])]
    if len(nums) < 2 or min(nums) <= 0:
        return None
    a, b = max(nums), min(nums)
    key = f"{a:g}x{b:g}"
    if key not in SHEET_SIZES:
        SHEET_SIZES[key] = _KNOWN_FT.get((a, b), (round(a * 304.8), round(b * 304.8)))
    return key


def _brand_code(name: str) -> str | None:
    name = (name or "").strip()
    if not name or name.lower() in ("na", "n/a", "-", "generic", "local", "none"):
        return None
    name = name if any(c.isupper() for c in name) else name.title()
    for code, b in BRANDS.items():
        if b["name"].lower() == name.lower():
            return code
    base = (re.sub(r"[^A-Za-z]", "", name).upper() or "BR")[:3]
    code, n = base, 2
    while code in BRANDS:
        code, n = f"{base}{n}", n + 1
    first = name.lower().split()[0]
    BRANDS[code] = {"name": name, "aliases": sorted({name.lower(), first}), "tier": "mid"}
    return code


def ply_name(brand: str, grade: str | None, thk, size: str) -> str:
    parts = [BRANDS[brand]["name"], GRADES[grade]["name"] if grade in GRADES else None, f"{thk:g}mm" if thk else None, size]
    return " ".join(p for p in parts if p)


def product_from_row(row: dict) -> Product:
    """One row of the billing app's `products` table -> a PlyPilot product. The row id is the SKU."""
    name, category, brand = (row.get("name") or "").strip(), (row.get("category") or "").strip(), (row.get("brand") or "").strip()
    text = f"{name} {category}"
    area = (row.get("pricingType") or "area") != "unit"
    size = _size_of(row) if area else None
    sell, buy = float(row.get("sellingPrice") or 0), float(row.get("purchasePrice") or 0)
    extra_aliases = [a for a in (row.get("pp_aliases") or []) if a]
    common = dict(stock=int(row.get("quantity") or 0), reorder_level=row.get("pp_reorder_level"))
    grade = row.get("pp_grade") or _grade_of(text)
    thk = _num(row.get("thickness"))
    # A sheet sold by area with a thickness is plywood unless it is named as something else (laminate, door, MDF...).
    is_ply = area and size and not any(w in text.lower() for w in _NOT_PLY) and ("ply" in text.lower() or grade or thk)
    if is_ply:
        # The grade is left unknown rather than guessed when the shop's data doesn't record it;
        # the dealer can set it in the catalogue screen.
        code = _brand_code(brand) or _brand_code("Unbranded")
        sqft = _sqft(size)
        return Product(sku=str(row["id"]), name=ply_name(code, grade, thk, size),
                       category="ply", unit="sheet", rate=round(sell * sqft, 2), rate_per_sqft=sell, cost=round(buy * sqft, 2) if buy else None,
                       aliases=sorted({name.lower(), *extra_aliases}), brand=code, grade=grade,
                       thickness_mm=int(thk) if thk else None, size=size, **common)
    low = text.lower()
    group = row.get("pp_group") or ("Laminates" if any(w in low for w in ("laminate", "sunmica", "mica", "liner", "veneer"))
                                    else "Hardware" if area is False and any(w in low for w in ("hinge", "kabza", "channel", "handle", "lock", "screw", "edge", "patti", "hardware"))
                                    else "Plywood" if any(w in low for w in ("board", "door", "mdf", "ply")) else "Others")
    full = name if (not brand or brand.lower() in name.lower()) else f"{name} ({brand})"
    if area and size:
        sqft = _sqft(size)
        return Product(sku=str(row["id"]), name=full, category="hardware", unit="sheet", rate=round(sell * sqft, 2), rate_per_sqft=sell,
                       cost=round(buy * sqft, 2) if buy else None, aliases=sorted({a for a in (name.lower(), brand.lower(), *extra_aliases) if a}),
                       group=group, thickness_mm=thk, size=size, dimensions=row.get("pp_dimensions") or size.replace("x", " × ") + " ft", **common)
    return Product(sku=str(row["id"]), name=full, category="hardware", unit=row.get("pp_unit") or "pc", rate=sell, cost=buy or None,
                   aliases=sorted({a for a in (name.lower(), brand.lower(), *extra_aliases) if a}), group=group,
                   thickness_mm=thk, dimensions=row.get("pp_dimensions") or (row.get("size") or None), **common)


_loaded = {"catalogue": False, "customers": False}


def load_catalogue() -> list[Product]:
    """Billing database if DATABASE_URL works; else the dealer's edited file; else the synthetic demo catalogue."""
    from . import db
    if db.enabled():
        BRANDS.clear()  # the demo brands are fictional; the shop's own brands come from its products
        try:
            rows = db.product_rows()
        except db.DatabaseUnavailable:
            return []  # ensure_loaded() fills it in on the first request that reaches the database
        _loaded["catalogue"] = True
        return [product_from_row(r) for r in rows]
    if _use_saved_data() and CATALOGUE_FILE.exists():
        return [Product(**{k: v for k, v in d.items() if k in Product.__dataclass_fields__})
                for d in json.loads(CATALOGUE_FILE.read_text())]
    return build_catalogue()


def refresh_stock() -> bool:
    """Pick up sales made in the billing app since the last look: stock and prices change in place,
    new products are added. Returns True when the product list changed (matcher caches must reset)."""
    from . import db
    if not db.enabled():
        return False
    changed = False
    for row in db.product_rows():
        p = BY_SKU.get(str(row["id"]))
        if p is None:
            p = product_from_row(row)
            CATALOGUE.append(p)
            BY_SKU[p.sku] = p
            changed = True
        else:
            fresh = product_from_row(row)
            p.stock, p.rate, p.rate_per_sqft, p.cost = fresh.stock, fresh.rate, fresh.rate_per_sqft, fresh.cost
            p.reorder_level, p.dimensions = fresh.reorder_level, fresh.dimensions
            if (fresh.aliases, fresh.name, fresh.group, fresh.unit) != (p.aliases, p.name, p.group, p.unit) and p.category != "ply":
                p.aliases, p.name, p.group, p.unit = fresh.aliases, fresh.name, fresh.group, fresh.unit
                changed = True  # the matcher's hardware index uses names and aliases
            if p.category == "ply" and fresh.grade != p.grade and row.get("pp_grade"):
                p.grade, p.name = fresh.grade, fresh.name
    return changed


def save_catalogue(p: Product | None = None, new: bool = False) -> None:
    """Persist a dashboard edit. With the billing database: the product row's own columns there,
    PlyPilot-only details (customer words, low-stock level) in plypilot_product_meta."""
    from . import db
    if not db.enabled():
        CATALOGUE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CATALOGUE_FILE.write_text(json.dumps([asdict(q) for q in CATALOGUE], indent=2, ensure_ascii=False))
        return
    if p is None:
        return
    area = p.rate_per_sqft is not None
    sell = (p.rate_per_sqft if p.category == "ply" else round(p.rate / _sqft(p.size), 2)) if area and p.size else p.rate
    if new:
        L, W = (p.size or "x").split("x") if p.size else (None, None)
        db.insert_product({"id": p.sku, "name": p.name, "brand": BRANDS[p.brand]["name"] if p.brand else "",
                           "category": "Plywood" if p.category == "ply" else (p.group or "Hardware"),
                           "thickness": f"{p.thickness_mm:g}mm" if p.thickness_mm else None, "size": p.size,
                           "pricingType": "area" if area else "unit", "length": float(L) if L else None, "breadth": float(W) if W else None,
                           "purchasePrice": 0, "sellingPrice": sell, "quantity": p.stock})
    else:
        db.update_product(p.sku, {"name": p.name, "quantity": p.stock, "sellingPrice": sell} if p.category != "ply"
                          else {"quantity": p.stock, "sellingPrice": sell})
    db.save_product_meta(p.sku, aliases=[a for a in p.aliases if a != p.name.lower()], reorder_level=p.reorder_level,
                         group=p.group, dimensions=p.dimensions, grade=p.grade, unit=p.unit)


def load_customers() -> list[dict]:
    from . import db
    if db.enabled():
        try:
            saved = db.kv_get("customers")
        except db.DatabaseUnavailable:
            return []  # filled in by ensure_loaded(), never the demo customers
        _loaded["customers"] = True
        return saved if saved else [dict(c) for c in DEFAULT_CUSTOMERS]
    path = DATA_DIR / "customers.json"
    if _use_saved_data() and path.exists():
        return json.loads(path.read_text())
    return [dict(c) for c in DEFAULT_CUSTOMERS]


def save_customers() -> None:
    from . import db
    if db.enabled():
        db.kv_set("customers", CUSTOMERS)
    else:
        (DATA_DIR / "customers.json").write_text(json.dumps(CUSTOMERS, indent=2, ensure_ascii=False))


CATALOGUE: list[Product] = load_catalogue()
BY_SKU: dict[str, Product] = {p.sku: p for p in CATALOGUE}
CUSTOMERS: list[dict] = load_customers()
CUSTOMER_BY_ID: dict[str, dict] = {c["id"]: c for c in CUSTOMERS}


def ensure_loaded() -> bool:
    """With a database, the first load can fail on a cold start. Finish it on a later request.
    Raises db.DatabaseUnavailable while the database is still unreachable. Returns True if it loaded now."""
    from . import db
    if not db.enabled():
        return False
    refresh_customers()
    if _loaded["catalogue"]:
        return False
    if not _loaded["catalogue"]:
        rows = db.product_rows()
        for row in rows:
            p = product_from_row(row)
            if p.sku not in BY_SKU:
                CATALOGUE.append(p)
                BY_SKU[p.sku] = p
        _loaded["catalogue"] = True
    return True


def refresh_customers() -> None:
    """Customer terms (credit, discounts) can be edited on another server instance: re-read every few seconds."""
    import time
    from . import db
    if not db.enabled() or time.monotonic() - _loaded.get("customers_at", 0) < 5:
        return
    saved = db.kv_get("customers")
    fresh = saved if saved else [dict(c) for c in DEFAULT_CUSTOMERS]
    by_id = {c["id"]: c for c in fresh}
    for c in CUSTOMERS:  # update in place: other modules hold these dicts
        if c["id"] in by_id:
            c.clear()
            c.update(by_id[c["id"]])
    CUSTOMERS.extend(c for c in fresh if c["id"] not in CUSTOMER_BY_ID)
    CUSTOMERS[:] = [c for c in CUSTOMERS if c["id"] in by_id]
    CUSTOMER_BY_ID.clear()
    CUSTOMER_BY_ID.update({c["id"]: c for c in CUSTOMERS})
    _loaded["customers"] = True
    _loaded["customers_at"] = time.monotonic()
