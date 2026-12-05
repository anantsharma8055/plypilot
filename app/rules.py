"""Business rules and pricing. Plain Python: the model interprets, the rules decide.

Every decision carries a human-readable reason and the rule that produced it.
"""
from __future__ import annotations

from . import settings
from .catalogue import BY_SKU, CATALOGUE, BRANDS, Product


def _r(x: float) -> float:
    return round(x + 1e-9, 2)


def substitutes(p: Product, qty_needed: float) -> list[dict]:
    """Same grade, thickness and size from another brand that has the stock."""
    if p.category != "ply":
        return []
    out = [q for q in CATALOGUE if q.category == "ply" and q.sku != p.sku and q.grade == p.grade
           and q.thickness_mm == p.thickness_mm and q.size == p.size and q.stock >= qty_needed]
    tier = {"premium": 0, "mid": 1, "economy": 2}
    out.sort(key=lambda q: (abs(tier[BRANDS[q.brand]["tier"]] - tier[BRANDS[p.brand]["tier"]]), q.rate))
    return [{"sku": q.sku, "name": q.name, "rate": q.rate, "stock": q.stock} for q in out[:2]]


def price_line(sku: str, qty: float, customer: dict) -> dict:
    p = BY_SKU[sku]
    disc = customer.get("discount_pct", {}).get(p.category, 0)
    unit = _r(p.rate * (1 - disc / 100))
    taxable = _r(unit * qty)
    gst_pct = settings.gst_pct(p.category)
    gst = _r(taxable * gst_pct / 100)
    return {"sku": sku, "name": p.name, "qty": qty, "unit": p.unit, "list_rate": p.rate, "discount_pct": disc,
            "unit_rate": unit, "taxable": taxable, "gst_pct": gst_pct, "gst": gst, "amount": _r(taxable + gst),
            "working": f"{p.rate} x (1 - {disc}%) = {unit}/{p.unit}; x {qty} = {taxable}; + {gst_pct}% GST {gst}"}


def check_stock(line: dict, reserved: float = 0) -> dict:
    """Mutates nothing; returns {status: ok|partial|out, ...}. `reserved` = held by approved quotes."""
    p = BY_SKU[line["sku"]]
    qty = line["qty"]
    free = max(0, p.stock - reserved)
    held = f" ({reserved:g} reserved)" if reserved else ""
    if free >= qty:
        return {"status": "ok", "available": free, "reason": f"{free:g} {p.unit} free{held}, {qty:g} needed"}
    subs = substitutes(p, qty)
    if free == 0:
        return {"status": "out", "available": 0, "substitutes": subs,
                "reason": f"{p.name} is out of stock{held}"}
    return {"status": "partial", "available": free, "substitutes": subs,
            "reason": f"only {free:g} of {qty:g} {p.unit} free{held}"}


def check_credit(customer: dict, order_total: float) -> dict:
    limit, outstanding, overdue = customer["credit_limit"], customer["outstanding"], customer["overdue_days"]
    MAX_OVERDUE_DAYS = settings.max_overdue_days()
    if customer["type"] == "retail" or limit == 0:
        return {"status": "advance", "reason": "cash/advance customer: payment before dispatch", "rule": "no credit account"}
    if overdue > MAX_OVERDUE_DAYS:
        return {"status": "hold", "rule": f"no new credit when a bill is over {MAX_OVERDUE_DAYS} days overdue",
                "reason": f"Rs {outstanding:,.0f} outstanding, oldest bill {overdue} days overdue"}
    if outstanding + order_total > limit and settings.get()["credit"]["block_over_limit"]:
        return {"status": "hold", "rule": "outstanding + this order must stay within credit limit",
                "reason": f"Rs {outstanding:,.0f} outstanding + Rs {order_total:,.0f} this order = "
                          f"Rs {outstanding + order_total:,.0f} > limit Rs {limit:,.0f}"}
    return {"status": "ok", "rule": "within credit limit",
            "reason": f"Rs {outstanding:,.0f} + Rs {order_total:,.0f} = Rs {outstanding + order_total:,.0f} of Rs {limit:,.0f} limit"}


def totals(priced: list[dict]) -> dict:
    taxable = _r(sum(l["taxable"] for l in priced))
    gst = _r(sum(l["gst"] for l in priced))
    return {"taxable": taxable, "gst": gst, "grand_total": _r(taxable + gst)}
