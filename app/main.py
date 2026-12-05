"""HTTP API + dealer console.  Run: uv run uvicorn app.main:app --reload"""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, db, matcher, pipeline, settings, sie
from .catalogue import BY_SKU, CATALOGUE, CUSTOMERS, CUSTOMER_BY_ID, DATA_DIR, BRANDS, GRADES, SHEET_SIZES, Product, save_catalogue, save_customers, refresh_stock, ply_name, ensure_loaded
from .matcher import learn_alias, clean_query, ply_key

ROOT = Path(__file__).resolve().parent.parent
CASES = ROOT / "demo" / "cases"
UPLOADS = DATA_DIR / "uploads"

app = FastAPI(title="PlyPilot", version="0.1.0")
app.mount("/cases", StaticFiles(directory=CASES), name="cases")
app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")


PUBLIC_API = {"/api/auth/state", "/api/auth/login", "/api/auth/setup", "/api/auth/logout"}


@app.middleware("http")
async def require_login(request: Request, call_next):
    """Every API call and uploaded file needs a signed-in team member. Changes also need the
    X-PlyPilot header, which another site's page can't add without a CORS preflight we never allow."""
    path = request.url.path
    if path.startswith("/api/") or path.startswith("/uploads/"):
        if os.environ.get("VERCEL") and not db.enabled():
            # Vercel runs many short-lived copies of the app, each with its own /tmp: logins and orders kept
            # in files would exist on one copy only. A hosted PlyPilot needs its database.
            why = db.status()["error"] or "DATABASE_URL is not set for this deployment"
            return JSONResponse({"detail": f"No shop database: {why}. Add DATABASE_URL in Vercel > Settings > "
                                           "Environment Variables (Supabase > Connect > Transaction pooler), then redeploy."},
                                status_code=503)
        if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-plypilot") != "1":
            return JSONResponse({"detail": "missing X-PlyPilot header"}, status_code=403)
        try:
            if path not in PUBLIC_API:
                user = auth.user_from_token(request.cookies.get(auth.COOKIE))
                if user is None:
                    return JSONResponse({"detail": "sign in first"}, status_code=401)
                request.state.user = user
                if ensure_loaded():
                    matcher.reset_caches()
            return await call_next(request)
        except db.DatabaseUnavailable as e:
            # 503, not 401: a busy database must never look like being signed out
            return JSONResponse({"detail": str(e)}, status_code=503, headers={"Retry-After": "2"})
    return await call_next(request)


@app.exception_handler(db.DatabaseUnavailable)
async def database_unavailable(request: Request, exc: db.DatabaseUnavailable):
    return JSONResponse({"detail": str(exc)}, status_code=503, headers={"Retry-After": "2"})


def me(request: Request) -> dict:
    return request.state.user


def owner_only(request: Request) -> dict:
    u = me(request)
    if u["role"] != "owner":
        raise HTTPException(403, "only an owner can change this")
    return u


@app.middleware("http")
async def no_stale_ui(request, call_next):
    """Browsers revalidate the dashboard's JS/CSS, so an update shows up on the next reload."""
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/uploads/{name}")
def uploaded_file(name: str):
    """Files a dealer uploaded. A route, not a static mount, because on Vercel they live in /tmp."""
    path = (UPLOADS / name).resolve()
    if path.parent != UPLOADS.resolve() or not path.is_file():
        raise HTTPException(404, "file not found")
    return FileResponse(path)


@app.get("/")
def index():
    return FileResponse(ROOT / "web" / "index.html", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- sign-in and team
class LoginIn(BaseModel):
    username: str
    password: str


class SetupIn(BaseModel):
    username: str
    name: str
    password: str


def _set_session(request: Request, response: Response, u: dict) -> None:
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(auth.COOKIE, auth.make_token(u), max_age=auth.SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=https, path="/")


@app.get("/api/auth/state")
def auth_state(request: Request):
    u = auth.user_from_token(request.cookies.get(auth.COOKIE))
    return {"setup_needed": auth.setup_needed(), "user": auth.public(u) if u else None,
            "business": settings.get()["business"]["name"]}


@app.post("/api/auth/setup")
def auth_setup(body: SetupIn, request: Request, response: Response):
    try:
        u = auth.setup_owner(username=body.username, name=body.name, password=body.password)
    except auth.AuthError as e:
        raise HTTPException(400, str(e))
    _set_session(request, response, u)
    return {"user": auth.public(u)}


@app.post("/api/auth/login")
def auth_login(body: LoginIn, request: Request, response: Response):
    client = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "")
    try:
        u = auth.login(body.username, body.password, client)
    except PermissionError as e:
        raise HTTPException(429, str(e))
    except auth.AuthError as e:
        raise HTTPException(401, str(e))
    _set_session(request, response, u)
    return {"user": auth.public(u)}


@app.post("/api/auth/logout")
def auth_logout(response: Response):
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


class MeIn(BaseModel):
    name: str | None = None
    current_password: str | None = None
    new_password: str | None = None


@app.put("/api/auth/me")
def update_me(body: MeIn, request: Request, response: Response):
    u = me(request)
    try:
        if body.new_password:
            u = auth.change_own_password(u["username"], body.current_password or "", body.new_password)
            _set_session(request, response, u)  # old sessions end; this one carries on
        if body.name is not None:
            u = auth.update_user(u["username"], by=u, name=body.name)
    except auth.AuthError as e:
        raise HTTPException(400, str(e))
    return {"user": auth.public(u)}


class MemberIn(BaseModel):
    username: str | None = None
    name: str | None = None
    title: str | None = None
    role: str | None = None
    can_approve: bool | None = None
    active: bool | None = None
    password: str | None = None


@app.get("/api/team")
def team(request: Request):
    return auth.users()


@app.post("/api/team")
def add_member(body: MemberIn, request: Request):
    owner_only(request)
    try:
        u = auth.create_user(username=body.username or "", name=body.name or "", password=body.password or "",
                             role=body.role or "staff", can_approve=bool(body.can_approve), title=body.title or "")
    except auth.AuthError as e:
        raise HTTPException(400, str(e))
    return auth.public(u)


@app.put("/api/team/{username}")
def edit_member(username: str, body: MemberIn, request: Request):
    by = owner_only(request)
    try:
        u = auth.update_user(username, by=by, name=body.name, title=body.title, role=body.role,
                             can_approve=body.can_approve, active=body.active, password=body.password or None)
    except KeyError:
        raise HTTPException(404, "no such team member")
    except auth.AuthError as e:
        raise HTTPException(400, str(e))
    return auth.public(u)


@app.delete("/api/team/{username}")
def remove_member(username: str, request: Request):
    by = owner_only(request)
    try:
        auth.delete_user(username, by=by)
    except KeyError:
        raise HTTPException(404, "no such team member")
    except auth.AuthError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


# ---------------------------------------------------------------- data
@app.get("/api/meta")
def meta(request: Request):
    manifest = json.loads((CASES / "manifest.json").read_text()) if (CASES / "manifest.json").exists() else []
    return {"sie_mode": sie.mode(), "customers": CUSTOMERS, "cases": manifest,
            "catalogue_size": len(CATALOGUE), "brands": BRANDS, "grades": GRADES, "sheet_sizes": list(SHEET_SIZES),
            "settings": settings.get(), "storage": db.status(), "user": auth.public(me(request))}


def _refresh() -> None:
    """Sales made in the billing app change stock; pick them up before showing or quoting."""
    if refresh_stock():
        matcher.reset_caches()


@app.get("/api/catalogue")
def catalogue():
    _refresh()
    return [p.to_dict() for p in CATALOGUE]


class ProductIn(BaseModel):
    sku: str | None = None
    name: str | None = None
    group: str = "Hardware"  # Plywood | Laminates | Hardware | Others
    unit: str = "pc"
    rate: float | None = None
    stock: int | None = None
    aliases: list[str] = []
    brand: str | None = None
    grade: str | None = None
    thickness_mm: float | None = None
    size: str | None = None
    rate_per_sqft: float | None = None
    dimensions: str | None = None
    reorder_level: int | None = None


def _sqft(size: str) -> float:
    a, b = size.split("x")
    return float(a) * float(b)


def _catalogue_changed(p: Product, new: bool = False) -> None:
    matcher.reset_caches()  # embeddings are rebuilt on the next match
    save_catalogue(p, new)


@app.post("/api/catalogue")
def add_product(body: ProductIn, request: Request):
    owner_only(request)
    if body.group == "Plywood":
        if body.brand not in BRANDS or body.grade not in GRADES or body.size not in SHEET_SIZES or not body.thickness_mm or not body.rate_per_sqft:
            raise HTTPException(400, "plywood needs brand, grade, thickness, size and rate per sq ft")
        thk = int(body.thickness_mm)
        sku = f"PLY-{body.brand}-{body.grade}-{thk}-{body.size.replace('x', 'X')}"
        p = Product(sku=sku, name=f"{BRANDS[body.brand]['name']} {GRADES[body.grade]['name']} {thk}mm {body.size}",
                    category="ply", unit="sheet", rate=round(body.rate_per_sqft * _sqft(body.size), 2), stock=body.stock or 0,
                    brand=body.brand, grade=body.grade, thickness_mm=thk, size=body.size, rate_per_sqft=body.rate_per_sqft,
                    reorder_level=body.reorder_level)
    else:
        if not body.name or body.rate is None:
            raise HTTPException(400, "name and price are required")
        prefix = {"Laminates": "LAM", "Hardware": "HW", "Others": "OTH"}.get(body.group, "OTH")
        sku = (body.sku or f"{prefix}-{uuid.uuid4().hex[:5].upper()}").strip().upper()
        p = Product(sku=sku, name=body.name.strip(), category="hardware", unit=body.unit, rate=body.rate, stock=body.stock or 0,
                    aliases=[a.strip().lower() for a in body.aliases if a.strip()], group=body.group,
                    thickness_mm=body.thickness_mm, dimensions=body.dimensions, reorder_level=body.reorder_level)
    if p.sku in BY_SKU:
        raise HTTPException(409, f"{p.sku} already exists")
    if db.enabled():
        p.sku = "prod_" + uuid.uuid4().hex[:12]  # same id style as the billing app
    CATALOGUE.append(p)
    BY_SKU[p.sku] = p
    _catalogue_changed(p, new=True)
    return p.to_dict()


@app.put("/api/catalogue/{sku}")
def edit_product(sku: str, body: ProductIn, request: Request):
    owner_only(request)
    p = BY_SKU.get(sku)
    if p is None:
        raise HTTPException(404, "product not found")
    if p.category == "ply":
        if body.grade is not None:  # "" = not recorded
            p.grade = body.grade if body.grade in GRADES else None
            p.name = ply_name(p.brand, p.grade, p.thickness_mm, p.size)
        if body.rate_per_sqft:
            p.rate_per_sqft = body.rate_per_sqft
            p.rate = round(body.rate_per_sqft * _sqft(p.size), 2)
    else:
        for k in ("name", "unit", "dimensions", "thickness_mm"):
            if getattr(body, k) is not None:
                setattr(p, k, getattr(body, k))
        if body.rate is not None:
            p.rate = body.rate
        if body.aliases:
            p.aliases = [a.strip().lower() for a in body.aliases if a.strip()]
        if body.group:
            p.group = body.group
    if body.stock is not None:
        p.stock = body.stock
    if body.reorder_level is not None:
        p.reorder_level = body.reorder_level
    _catalogue_changed(p)
    return p.to_dict()


def _reorder_level(p: Product) -> int:
    if p.reorder_level is not None:
        return p.reorder_level
    inv = settings.get()["inventory"]
    return inv["low_stock_sheets"] if p.unit == "sheet" else inv["low_stock_other"]


@app.get("/api/inventory")
def inventory():
    _refresh()
    held = pipeline.reserved_stock()
    by_order: dict[str, list] = {}
    for r in pipeline.list_orders():
        if r.get("status") == "approved":
            for l in r["quote"]["lines"]:
                by_order.setdefault(l["sku"], []).append({"order": r["id"], "customer": r["customer"]["name"], "qty": l["qty"]})
    out = []
    for p in CATALOGUE:
        reserved = held.get(p.sku, 0)
        free = p.stock - reserved
        level = _reorder_level(p)
        status = "out" if free <= 0 else "low" if free < level else "ok"
        out.append({**p.to_dict(), "reserved": reserved, "available": free, "reorder_level": level, "stock_status": status,
                    "reservations": by_order.get(p.sku, [])})
    return out


class StockIn(BaseModel):
    stock: int | None = None
    adjust: int | None = None
    reorder_level: int | None = None
    note: str = ""


@app.put("/api/inventory/{sku}")
def update_stock(sku: str, body: StockIn, request: Request):
    p = BY_SKU.get(sku)
    if p is None:
        raise HTTPException(404, "product not found")
    if body.stock is not None:
        p.stock = max(0, body.stock)
    if body.adjust:
        p.stock = max(0, p.stock + body.adjust)
    if body.reorder_level is not None:
        p.reorder_level = body.reorder_level
    _catalogue_changed(p)
    return p.to_dict()


@app.get("/api/settings")
def get_settings():
    return settings.get()


@app.put("/api/settings")
def put_settings(body: dict, request: Request):
    owner_only(request)
    return settings.update(body)


@app.get("/api/customers")
def customers():
    return CUSTOMERS


class CustomerIn(BaseModel):
    credit_limit: float | None = None
    outstanding: float | None = None
    overdue_days: int | None = None
    language: str | None = None
    discount_pct: dict | None = None


@app.put("/api/customers/{cid}")
def edit_customer(cid: str, body: CustomerIn, request: Request):
    owner_only(request)
    c = CUSTOMER_BY_ID.get(cid)
    if c is None:
        raise HTTPException(404, "customer not found")
    c.update({k: v for k, v in body.model_dump().items() if v is not None})
    save_customers()
    return c


def _run(path: Path | None, text: str | None, customer_id: str | None) -> dict:
    _refresh()
    try:
        if path is not None:
            return pipeline.process(filename=path.name, data=path.read_bytes(), path=path, customer_id=customer_id)
        return pipeline.process(text=text, customer_id=customer_id)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(422, str(e))


@app.post("/api/orders")
async def create_order(text: str | None = Form(None), customer_id: str | None = Form(None),
                       file: UploadFile | None = File(None)):
    if file is None and not text:
        raise HTTPException(400, "send a message text or a file")
    path = None
    if file is not None:
        UPLOADS.mkdir(parents=True, exist_ok=True)
        safe = Path(file.filename or "upload").name
        path = UPLOADS / f"{uuid.uuid4().hex[:8]}_{safe}"
        path.write_bytes(await file.read())
    return _run(path, text, customer_id or None)


@app.post("/api/demo/{index}")
def run_demo(index: int):
    manifest = json.loads((CASES / "manifest.json").read_text())
    if not 0 <= index < len(manifest):
        raise HTTPException(404, "no such demo case")
    c = manifest[index]
    return _run(CASES / c["file"], None, c["customer_id"])


@app.get("/api/orders")
def orders():
    return [{k: r.get(k) for k in ("id", "created_at", "decision", "status", "customer", "language", "reasons")} | {
        "source": r["input"]["source"], "total": r["quote"]["grand_total"],
        "items": sum(1 for l in r["lines"] if l.get("status") != "removed")} for r in pipeline.list_orders()]


@app.get("/api/orders/{oid}")
def get_order(oid: str):
    r = pipeline.load(oid)
    if r is None:
        raise HTTPException(404, "order not found")
    return r


class Approval(BaseModel):
    message_index: int | None = None


def _call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except KeyError:
        raise HTTPException(404, "order not found")
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.post("/api/orders/{oid}/approve")
def approve(oid: str, body: Approval, request: Request):
    u = me(request)
    if not auth.public(u)["can_approve"]:
        raise HTTPException(403, "you can't approve quotes; ask the owner")
    return _call(pipeline.approve, oid, u["name"], body.message_index)


class Edit(BaseModel):
    customer_id: str | None = None
    lines: list[dict] = []
    pieces: list[dict] = []
    add: list[dict] = []


@app.patch("/api/orders/{oid}")
def edit_order(oid: str, body: Edit, request: Request):
    """Dealer edits a line, a cut piece or the customer: re-matched, re-priced, re-decided by the same rules."""
    return _call(pipeline.edit, oid, customer_id=body.customer_id, lines=body.lines, pieces=body.pieces, add=body.add,
                 by=me(request)["name"])


@app.post("/api/orders/{oid}/draft")
def save_draft(oid: str, request: Request):
    return _call(pipeline.save_draft, oid, me(request)["name"])


class Clarify(BaseModel):
    text: str


@app.post("/api/orders/{oid}/clarify")
def clarify(oid: str, body: Clarify, request: Request):
    if not body.text.strip():
        raise HTTPException(400, "empty message")
    return _call(pipeline.send_clarification, oid, body.text, me(request)["name"])


@app.post("/api/orders/{oid}/send")
def send(oid: str, request: Request):
    return _call(pipeline.send_unpriced, oid, me(request)["name"])


class Resolution(BaseModel):
    line_index: int
    sku: str


@app.post("/api/orders/{oid}/resolve")
def resolve(oid: str, body: Resolution):
    """Dealer (or customer reply) picks the right SKU. PlyPilot remembers the phrase and re-runs the order."""
    r = pipeline.load(oid)
    if r is None:
        raise HTTPException(404, "order not found")
    if body.sku not in BY_SKU:
        raise HTTPException(400, "unknown sku")
    line = r["lines"][body.line_index]
    phrase = ply_key(line["material"], r["customer"]["id"]) if line["kind"] == "ply" else clean_query(line["raw_text"])
    learn_alias(phrase, body.sku)
    inp = r["input"]
    new = _run(Path(inp["path"]) if inp.get("path") else None, inp["text"], r["customer"]["id"])
    new.setdefault("audit", []).append({"action": "resolved", "from_order": oid, "phrase": phrase, "sku": body.sku})
    pipeline.save(new)
    return new
