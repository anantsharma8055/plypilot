"""Dealer settings: business details, tax, credit rules, language, team. Stored as JSON.

Rules read these at call time, so a change in the Settings screen applies to the next quote.
"""
from __future__ import annotations

import copy
import json
import time

from .catalogue import DATA_DIR

SETTINGS_FILE = DATA_DIR / "settings.json"
_cache: dict = {}
FRESH_SECONDS = 5

DEFAULTS: dict = {
    "business": {"name": "Sharma Plywood & Hardware", "gstin": "07ABCDE1234F1Z5",
                 "address": "Shop 14, Timber Market, Kirti Nagar, New Delhi 110015", "phone": "+91 98100 00000"},
    "tax": {"gst_ply_pct": 18, "gst_hardware_pct": 18, "prices_include_gst": False},
    "credit": {"max_overdue_days": 30, "block_over_limit": True},
    "language": {"reply": "auto", "fallback": "hi-Latn"},
    "team": {"approval_required": "every_quote"},  # members and logins: app/auth.py
    "inventory": {"low_stock_sheets": 10, "low_stock_other": 20},
}


def _merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (patch or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def get() -> dict:
    from . import db
    if db.enabled():  # pricing calls this for every line: keep it a few seconds, then re-read
        # (another server instance may have saved a change in the meantime)
        if _cache.get("db") is None or time.monotonic() - _cache.get("at", 0) > FRESH_SECONDS:
            _cache["db"], _cache["at"] = db.kv_get("settings") or {}, time.monotonic()
        return _merge(DEFAULTS, _cache["db"])
    if SETTINGS_FILE.exists():
        try:
            return _merge(DEFAULTS, json.loads(SETTINGS_FILE.read_text()))
        except json.JSONDecodeError:
            pass
    return copy.deepcopy(DEFAULTS)


def update(patch: dict) -> dict:
    patch = {k: v for k, v in (patch or {}).items() if k in DEFAULTS}  # only known sections
    patch.get("team", {}).pop("members", None)  # the team is managed through logins
    new = _merge(get(), patch)
    new.get("team", {}).pop("members", None)
    from . import db
    if db.enabled():
        db.kv_set("settings", new)
        _cache["db"], _cache["at"] = new, time.monotonic()
        return new
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(new, indent=2, ensure_ascii=False))
    return new


def gst_pct(category: str) -> float:
    t = get()["tax"]
    return t["gst_ply_pct"] if category == "ply" else t["gst_hardware_pct"]


def max_overdue_days() -> int:
    return int(get()["credit"]["max_overdue_days"])
