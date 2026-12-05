"""Optional Postgres (Supabase) storage.

Set DATABASE_URL in .env (the same connection string the shop's billing app uses) and PlyPilot
  * reads products and live stock from the billing app's existing `products` table, and
  * keeps its own data in separate `plypilot_*` tables: orders, learned aliases, settings, customers
    and per-product extras (customer words, low-stock level).
It never changes the structure of the billing app's tables. Without DATABASE_URL, or if the database
can't be reached, everything stays in JSON files under app/data (the demo setup).
"""
from __future__ import annotations

import logging
import os
import threading
import time

log = logging.getLogger("plypilot.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS plypilot_orders (
    id          TEXT PRIMARY KEY,
    created_at  TIMESTAMPTZ NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    status      TEXT NOT NULL,
    customer_id TEXT,
    total       NUMERIC NOT NULL DEFAULT 0,
    record      JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS plypilot_orders_created ON plypilot_orders (created_at DESC);
CREATE INDEX IF NOT EXISTS plypilot_orders_status ON plypilot_orders (status);
CREATE TABLE IF NOT EXISTS plypilot_aliases (
    phrase     TEXT PRIMARY KEY,
    sku        TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS plypilot_kv (
    key        TEXT PRIMARY KEY,
    value      JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS plypilot_product_meta (
    product_id    TEXT PRIMARY KEY,
    aliases       JSONB NOT NULL DEFAULT '[]',
    reorder_level INTEGER,
    product_group TEXT,
    dimensions    TEXT,
    grade         TEXT,
    unit          TEXT
);
ALTER TABLE plypilot_product_meta ADD COLUMN IF NOT EXISTS unit TEXT;
"""

_lock = threading.RLock()
_conn = None
_state: dict = {"schema": False, "error": None}


class DatabaseUnavailable(RuntimeError):
    """DATABASE_URL is set but the database didn't answer. The API turns this into a 503 and the next
    request tries again; PlyPilot never quietly switches to local files while a database is configured,
    because that would split one shop's data (and its team logins) across server instances."""


def url() -> str | None:
    if os.environ.get("PLYPILOT_DATA", "").lower() == "demo":
        return None
    return os.environ.get("DATABASE_URL") or None


def _url_problem() -> str | None:
    u = url()
    if u and not u.startswith(("postgres://", "postgresql://")):
        return ("DATABASE_URL must be the Postgres connection string (postgresql://...), "
                "not the project's https URL: Supabase > Connect")
    return None


def enabled() -> bool:
    """True when a usable DATABASE_URL is set. Whether it answers right now is a separate question:
    calls raise DatabaseUnavailable when it doesn't."""
    if _url_problem():
        _state["error"] = _url_problem()
        return False
    return bool(url())


def _connect():
    import psycopg
    # prepare_threshold=None: Supabase's transaction pooler (port 6543) does not support prepared statements.
    return psycopg.connect(url(), autocommit=True, prepare_threshold=None, connect_timeout=6)


def _ready():
    """An open connection with PlyPilot's tables in place. Tries three times before giving up."""
    global _conn
    if _conn is not None and not _conn.closed:
        return _conn
    last = None
    for attempt in range(3):
        try:
            _conn = _connect()
            if not _state["schema"]:
                with _conn.cursor() as cur:
                    cur.execute(SCHEMA)
                    cur.execute("SELECT to_regclass('public.products') IS NOT NULL")
                    if not cur.fetchone()[0]:
                        raise RuntimeError("no `products` table in this database")
                _state["schema"] = True
                log.warning("PlyPilot storage: Postgres (products from the billing app's table)")
            _state["error"] = None
            return _conn
        except RuntimeError:
            raise
        except Exception as e:  # noqa: BLE001 - connection refused, pool full, timeout...
            last = e
            _conn = None
            time.sleep(0.4 * (attempt + 1))
    _state["error"] = f"{type(last).__name__}: {last}".split("\n")[0][:200]
    log.warning("PlyPilot storage: database unreachable (%s)", _state["error"])
    raise DatabaseUnavailable("The shop database didn't answer. Try again in a moment.")


def status() -> dict:
    return {"backend": "postgres" if enabled() else "files", "configured": bool(url()), "error": _state["error"]}


def query(sql: str, params: tuple | list = (), fetch: bool = True) -> list[dict]:
    """Run one statement; reconnects once if the connection dropped (Supabase closes idle ones)."""
    import psycopg
    from psycopg.rows import dict_row
    global _conn
    with _lock:
        for attempt in (1, 2):
            conn = _ready()
            try:
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(sql, params)
                    return cur.fetchall() if fetch and cur.description else []
            except psycopg.OperationalError:
                _conn = None
                if attempt == 2:
                    raise DatabaseUnavailable("The shop database dropped the connection. Try again in a moment.")
    return []


def jsonb(value):
    from psycopg.types.json import Jsonb
    return Jsonb(value, dumps=_dumps)


def _dumps(obj) -> str:
    import json
    return json.dumps(obj, ensure_ascii=False, default=str)


# ---------------------------------------------------------------- PlyPilot's own tables
def kv_get(key: str):
    rows = query("SELECT value FROM plypilot_kv WHERE key = %s", (key,))
    return rows[0]["value"] if rows else None


def kv_setdefault(key: str, value):
    """Store value only if the key is new; return whatever is stored (safe when two servers race)."""
    query("INSERT INTO plypilot_kv (key, value) VALUES (%s, %s) ON CONFLICT (key) DO NOTHING", (key, jsonb(value)), fetch=False)
    return kv_get(key)


def kv_set(key: str, value) -> None:
    query("INSERT INTO plypilot_kv (key, value) VALUES (%s, %s) "
          "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()", (key, jsonb(value)), fetch=False)


def save_order(r: dict) -> None:
    query("INSERT INTO plypilot_orders (id, created_at, status, customer_id, total, record) VALUES (%s, %s, %s, %s, %s, %s) "
          "ON CONFLICT (id) DO UPDATE SET status = EXCLUDED.status, customer_id = EXCLUDED.customer_id, "
          "total = EXCLUDED.total, record = EXCLUDED.record, updated_at = now()",
          (r["id"], r["created_at"], r.get("status", "pending"), r["customer"].get("id"),
           r.get("quote", {}).get("grand_total", 0), jsonb(r)), fetch=False)


def load_order(oid: str) -> dict | None:
    rows = query("SELECT record FROM plypilot_orders WHERE id = %s", (oid,))
    return rows[0]["record"] if rows else None


def list_orders(status: str | None = None) -> list[dict]:
    if status:
        rows = query("SELECT record FROM plypilot_orders WHERE status = %s ORDER BY created_at DESC", (status,))
    else:
        rows = query("SELECT record FROM plypilot_orders ORDER BY created_at DESC")
    return [r["record"] for r in rows]


def load_aliases() -> dict[str, str]:
    return {r["phrase"]: r["sku"] for r in query("SELECT phrase, sku FROM plypilot_aliases")}


def save_alias(phrase: str, sku: str) -> None:
    query("INSERT INTO plypilot_aliases (phrase, sku) VALUES (%s, %s) "
          "ON CONFLICT (phrase) DO UPDATE SET sku = EXCLUDED.sku, created_at = now()", (phrase, sku), fetch=False)


# ---------------------------------------------------------------- the billing app's products table
def product_rows() -> list[dict]:
    return query('SELECT p.*, m.aliases AS pp_aliases, m.reorder_level AS pp_reorder_level, m.product_group AS pp_group, '
                 'm.dimensions AS pp_dimensions, m.grade AS pp_grade, m.unit AS pp_unit '
                 'FROM products p LEFT JOIN plypilot_product_meta m ON m.product_id = p.id ORDER BY p.name')


def stock_rows() -> list[dict]:
    return query('SELECT id, quantity, "sellingPrice", "purchasePrice" FROM products')


def save_product_meta(pid: str, *, aliases: list[str], reorder_level: int | None, group: str | None,
                      dimensions: str | None, grade: str | None = None, unit: str | None = None) -> None:
    query("INSERT INTO plypilot_product_meta (product_id, aliases, reorder_level, product_group, dimensions, grade, unit) "
          "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (product_id) DO UPDATE SET aliases = EXCLUDED.aliases, "
          "reorder_level = EXCLUDED.reorder_level, product_group = EXCLUDED.product_group, "
          "dimensions = EXCLUDED.dimensions, grade = EXCLUDED.grade, "
          "unit = COALESCE(EXCLUDED.unit, plypilot_product_meta.unit)",
          (pid, jsonb(aliases), reorder_level, group, dimensions, grade, unit), fetch=False)


def update_product(pid: str, fields: dict) -> None:
    """Writes only columns the billing app already has. Column names are fixed here, never taken from input."""
    allowed = {"name": "name", "quantity": "quantity", "sellingPrice": '"sellingPrice"', "purchasePrice": '"purchasePrice"'}
    sets = [(allowed[k], v) for k, v in fields.items() if k in allowed]
    if not sets:
        return
    sql = "UPDATE products SET " + ", ".join(f"{c} = %s" for c, _ in sets) + ', "updatedAt" = now() WHERE id = %s'
    query(sql, [v for _, v in sets] + [pid], fetch=False)


def insert_product(row: dict) -> None:
    query('INSERT INTO products (id, name, category, brand, thickness, size, "pricingType", length, breadth, '
          '"purchasePrice", "sellingPrice", quantity) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)',
          (row["id"], row["name"], row["category"], row["brand"], row.get("thickness"), row.get("size"),
           row["pricingType"], row.get("length"), row.get("breadth"), row["purchasePrice"], row["sellingPrice"],
           row["quantity"]), fetch=False)
