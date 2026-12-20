"""
Stall POS - single-file FastAPI backend on MongoDB.

Views
  /            public stall page (menu + reviews)  <- customers scan the stall QR
  /counter     laptop / tablet billing counter (staff)
  /scan        phone QR scanner (staff)
  /admin       products, reviews moderation, exports (staff)
  /labels      printable QR label sheet for products (staff)
  /receipt/:id printable receipt, ?fmt=80|a4 (staff)

Data lives in MongoDB (Atlas free tier works). Set MONGODB_URI and MONGODB_DB.
Collections: products, sales (items embedded), reviews, counters.
"""

import csv
import hashlib
import hmac
import io
import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional
from urllib.parse import quote
from zoneinfo import ZoneInfo

import qrcode
import qrcode.image.svg
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fpdf import FPDF
from pydantic import BaseModel, Field
from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument

# ----------------------------------------------------------------------------
# config
# ----------------------------------------------------------------------------

VERSION = "2.1.0"

BASE_DIR = Path(__file__).resolve().parent
STATIC = BASE_DIR / "static"

STALL_NAME = os.getenv("STALL_NAME", "Christmas Candle Fest Stall")
HOUSE_NAME = os.getenv("HOUSE_NAME", "")
EVENT_NAME = os.getenv("EVENT_NAME", "Christmas Candle Fest")
STAFF_PIN = os.getenv("STAFF_PIN", "2468")
SECRET = os.getenv("SECRET_KEY", "dev-secret-change-me")
MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://127.0.0.1:27017")
MONGODB_DB = os.getenv("MONGODB_DB", "stall")

IST = ZoneInfo("Asia/Kolkata")
COOKIE = "stall_auth"
QR_PREFIX = "STALL:"

app = FastAPI(title="Stall POS", docs_url=None, redoc_url=None)

# ----------------------------------------------------------------------------
# database
# ----------------------------------------------------------------------------


def make_client():
    if os.getenv("MONGO_MOCK") == "1":  # used by the test suite only
        import mongomock

        return mongomock.MongoClient()
    return MongoClient(
        MONGODB_URI,
        serverSelectionTimeoutMS=8000,
        connectTimeoutMS=8000,
        retryWrites=True,
        appname="stall-pos",
    )


client = make_client()
db = client[MONGODB_DB]
_ready = False
_db_error = ""


def utcnow() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


def ensure_db():
    """Create indexes and seed the first items. Safe to call on every request."""
    global _ready, _db_error
    if _ready:
        return
    try:
        db.products.create_index([("code", ASCENDING)], unique=True)
        db.products.create_index([("active", ASCENDING), ("_id", ASCENDING)])
        db.sales.create_index([("day", ASCENDING), ("voided", ASCENDING)])
        db.reviews.create_index([("approved", ASCENDING), ("_id", DESCENDING)])
        db.products.find_one({})  # forces a real connection

        if db.products.count_documents({}) == 0:
            seed = [
                ("P001", "Chocolate Brownie", 6000),
                ("P002", "Red Velvet Cupcake", 5000),
                ("P003", "Handmade Candle", 12000),
                ("P004", "Cold Coffee", 4000),
                ("P005", "Masala Chai", 2000),
                ("P006", "Veg Puff", 3000),
            ]
            now = utcnow()
            for i, (code, name, price) in enumerate(seed, start=1):
                db.products.insert_one(
                    {"_id": i, "code": code, "name": name, "price_p": price,
                     "active": True, "created_at": now}
                )
            db.counters.update_one(
                {"_id": "products"}, {"$max": {"seq": len(seed)}}, upsert=True
            )
        _ready = True
        _db_error = ""
    except Exception as exc:  # keep the app up; the error shows on /healthz
        _db_error = f"{type(exc).__name__}: {exc}"
        raise


def next_id(name: str) -> int:
    doc = db.counters.find_one_and_update(
        {"_id": name}, {"$inc": {"seq": 1}}, upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return int(doc["seq"])


def today_prefix() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d")


# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------


def ist(dt_iso: str) -> datetime:
    return datetime.fromisoformat(dt_iso).astimezone(IST)


def pretty_time(dt_iso: str) -> str:
    return ist(dt_iso).strftime("%d %b %Y, %I:%M %p")


def rupees(p: int) -> str:
    return f"{p / 100:.2f}"


def token_for(pin: str) -> str:
    return hmac.new(SECRET.encode(), f"staff:{pin}".encode(), hashlib.sha256).hexdigest()


def is_staff(request: Request) -> bool:
    return hmac.compare_digest(request.cookies.get(COOKIE, ""), token_for(STAFF_PIN))


def require_staff(request: Request):
    if not is_staff(request):
        raise HTTPException(status_code=401, detail="Login required")
    ensure_db()
    return True


# ----------------------------------------------------------------------------
# throttles (in-process, per IP)
# ----------------------------------------------------------------------------
# Enough for one stall on one instance: they stop a script from guessing the PIN
# or flooding the review wall. If you ever run several workers, each keeps its
# own counters, so the real limit becomes N times these numbers.

_throttle_lock = threading.Lock()
_login_fails = {}   # ip -> [count, window_start, blocked_until]
_review_hits = {}   # ip -> [count, window_start]

LOGIN_MAX_FAILS = 8
LOGIN_WINDOW = 10 * 60      # seconds
LOGIN_BLOCK = 5 * 60        # seconds
REVIEW_MAX = 8
REVIEW_WINDOW = 30 * 60     # seconds


def client_ip(request: Request) -> str:
    """Real client IP, honouring the proxy header Render/Vercel put in front."""
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def login_block_seconds(ip: str) -> int:
    now = time.time()
    with _throttle_lock:
        row = _login_fails.get(ip)
        if not row:
            return 0
        _count, _start, blocked = row
        if blocked and blocked > now:
            return int(blocked - now) + 1
        if blocked and blocked <= now:
            _login_fails.pop(ip, None)
        return 0


def note_login_failure(ip: str) -> None:
    now = time.time()
    with _throttle_lock:
        if len(_login_fails) > 5000:
            _login_fails.clear()
        count, start, _blocked = _login_fails.get(ip, [0, now, 0])
        if now - start > LOGIN_WINDOW:
            count, start = 0, now
        count += 1
        blocked = now + LOGIN_BLOCK if count >= LOGIN_MAX_FAILS else 0
        _login_fails[ip] = [count, start, blocked]


def clear_login_failures(ip: str) -> None:
    with _throttle_lock:
        _login_fails.pop(ip, None)


def review_allowed(ip: str) -> bool:
    now = time.time()
    with _throttle_lock:
        if len(_review_hits) > 5000:
            _review_hits.clear()
        count, start = _review_hits.get(ip, [0, now])
        if now - start > REVIEW_WINDOW:
            count, start = 0, now
        count += 1
        _review_hits[ip] = [count, start]
        return count <= REVIEW_MAX


def page(name: str, staff_only: bool = False):
    def handler(request: Request):
        if staff_only and not is_staff(request):
            # come back to the page you asked for once the PIN is in
            target = request.url.path
            if request.url.query:
                target += "?" + request.url.query
            return RedirectResponse("/login?next=" + quote(target, safe=""), status_code=303)
        return FileResponse(STATIC / "pages" / name)

    return handler


def product_dict(p) -> dict:
    return {
        "id": int(p["_id"]),
        "code": p["code"],
        "name": p["name"],
        "price": int(p["price_p"]),
        "price_text": rupees(p["price_p"]),
        "active": bool(p.get("active", True)),
    }


def sale_dict(s) -> dict:
    return {
        "id": int(s["_id"]),
        "bill_no": s.get("bill_no") or f"#{int(s['_id']):04d}",
        "total": int(s["total_p"]),
        "total_text": rupees(s["total_p"]),
        "note": s.get("note", "") or "",
        "source": s.get("source", "counter"),
        "voided": bool(s.get("voided", False)),
        "created_at": s["created_at"],
        "created_text": pretty_time(s["created_at"]),
        "items": [
            {
                "name": i["name"],
                "code": i["code"],
                "price": int(i["price_p"]),
                "price_text": rupees(i["price_p"]),
                "qty": int(i["qty"]),
                "line_text": rupees(i["price_p"] * i["qty"]),
            }
            for i in s.get("items", [])
        ],
    }


# ----------------------------------------------------------------------------
# models
# ----------------------------------------------------------------------------


class LoginIn(BaseModel):
    pin: str


class ProductIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    price: float = Field(ge=0, le=100000)
    code: Optional[str] = None


class ProductPatch(BaseModel):
    name: Optional[str] = Field(default=None, max_length=80)
    price: Optional[float] = Field(default=None, ge=0, le=100000)
    active: Optional[bool] = None


class ItemIn(BaseModel):
    code: Optional[str] = None
    product_id: Optional[int] = None
    qty: int = Field(default=1, ge=1, le=200)


class SaleIn(BaseModel):
    items: List[ItemIn] = Field(min_length=1, max_length=100)
    note: str = ""
    source: str = "counter"


class ReviewIn(BaseModel):
    name: str = ""
    rating: int = Field(ge=1, le=5)
    comment: str = ""


# ----------------------------------------------------------------------------
# pages
# ----------------------------------------------------------------------------

app.mount("/static", StaticFiles(directory=STATIC), name="static")

app.add_api_route("/", page("index.html"), methods=["GET"])
app.add_api_route("/login", page("login.html"), methods=["GET"])
app.add_api_route("/counter", page("counter.html", True), methods=["GET"])
app.add_api_route("/scan", page("scan.html", True), methods=["GET"])
app.add_api_route("/admin", page("admin.html", True), methods=["GET"])
app.add_api_route("/labels", page("labels.html", True), methods=["GET"])
app.add_api_route("/receipt/{sale_id}", page("receipt.html", True), methods=["GET"])


@app.api_route("/healthz", methods=["GET", "HEAD"])
def healthz():
    try:
        ensure_db()
        db.products.find_one({})
        return {"ok": True, "version": VERSION, "db": "mongodb", "database": MONGODB_DB}
    except Exception as exc:
        return Response(
            content=json.dumps(
                {"ok": False, "version": VERSION, "db": "mongodb",
                 "error": _db_error or str(exc)}
            ),
            status_code=503,
            media_type="application/json",
        )


# ----------------------------------------------------------------------------
# auth api
# ----------------------------------------------------------------------------


@app.post("/api/login")
def login(body: LoginIn, request: Request, response: Response):
    ip = client_ip(request)
    wait = login_block_seconds(ip)
    if wait:
        raise HTTPException(
            status_code=429,
            detail=f"Too many wrong PINs. Try again in {max(1, wait // 60 + 1)} min.",
        )
    if not hmac.compare_digest(body.pin.strip(), STAFF_PIN):
        note_login_failure(ip)
        raise HTTPException(status_code=401, detail="Wrong PIN")
    clear_login_failures(ip)
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(
        COOKIE, token_for(STAFF_PIN), httponly=True, samesite="lax", path="/",
        max_age=60 * 60 * 14, secure=https,
    )
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(request: Request):
    return {"staff": is_staff(request)}


@app.get("/api/config")
def config(request: Request):
    base = str(request.base_url).rstrip("/")
    return {
        "stall_name": STALL_NAME,
        "house_name": HOUSE_NAME,
        "event": EVENT_NAME,
        "version": VERSION,
        "review_url": base + "/",
        "staff": is_staff(request),
        "qr_prefix": QR_PREFIX,
    }


# ----------------------------------------------------------------------------
# products
# ----------------------------------------------------------------------------


def next_code() -> str:
    best = 0
    for p in db.products.find({}, {"code": 1}):
        code = (p.get("code") or "").upper()
        if code.startswith("P") and code[1:].isdigit():
            best = max(best, int(code[1:]))
    return f"P{best + 1:03d}"


@app.get("/api/products")
def list_products(request: Request, all: int = 0):
    ensure_db()
    query = {} if (all and is_staff(request)) else {"active": True}
    rows = db.products.find(query).sort([("_id", ASCENDING)])
    return [product_dict(p) for p in rows]


@app.post("/api/products")
def create_product(body: ProductIn, _: bool = Depends(require_staff)):
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Item name cannot be blank")
    code = (body.code or "").strip().upper() or next_code()
    if db.products.find_one({"code": code}):
        raise HTTPException(status_code=400, detail=f"Code {code} already used")
    pid = next_id("products")
    try:
        db.products.insert_one(
            {"_id": pid, "code": code, "name": name,
             "price_p": int(round(body.price * 100)), "active": True, "created_at": utcnow()}
        )
    except Exception as exc:  # unique index on code: another request won the race
        if "uplicate" in str(exc) or "E11000" in str(exc):
            raise HTTPException(status_code=400, detail=f"Code {code} already used") from exc
        raise
    return product_dict(db.products.find_one({"_id": pid}))


@app.patch("/api/products/{pid}")
def update_product(pid: int, body: ProductPatch, _: bool = Depends(require_staff)):
    row = db.products.find_one({"_id": pid})
    if not row:
        raise HTTPException(status_code=404, detail="Product not found")
    changes = {}
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="Item name cannot be blank")
        changes["name"] = name
    if body.price is not None:
        changes["price_p"] = int(round(body.price * 100))
    if body.active is not None:
        changes["active"] = bool(body.active)
    if changes:
        db.products.update_one({"_id": pid}, {"$set": changes})
    return product_dict(db.products.find_one({"_id": pid}))


@app.delete("/api/products/{pid}")
def delete_product(pid: int, _: bool = Depends(require_staff)):
    db.products.update_one({"_id": pid}, {"$set": {"active": False}})
    return {"ok": True}


# ----------------------------------------------------------------------------
# sales
# ----------------------------------------------------------------------------


@app.post("/api/sales")
def create_sale(body: SaleIn, _: bool = Depends(require_staff)):
    lines = []
    total = 0
    for it in body.items:
        if it.product_id is not None:
            p = db.products.find_one({"_id": int(it.product_id), "active": True})
        else:
            code = (it.code or "").strip().upper().replace(QR_PREFIX, "")
            p = db.products.find_one({"code": code, "active": True})
        if not p:
            raise HTTPException(
                status_code=400, detail=f"Unknown or inactive item: {it.code or it.product_id}"
            )
        lines.append(
            {"product_id": int(p["_id"]), "code": p["code"], "name": p["name"],
             "price_p": int(p["price_p"]), "qty": int(it.qty)}
        )
        total += int(p["price_p"]) * it.qty

    if not lines:
        raise HTTPException(status_code=400, detail="Empty bill")

    sale_id = next_id("sales")
    now = utcnow()
    doc = {
        "_id": sale_id,
        "bill_no": f"#{sale_id:04d}",
        "total_p": total,
        "note": (body.note or "")[:200],
        "source": "scanner" if body.source == "scanner" else "counter",
        "voided": False,
        "created_at": now,
        "day": now[:10],
        "hour": now[11:13],
        "items": lines,
    }
    db.sales.insert_one(doc)
    return sale_dict(doc)


@app.get("/api/sales")
def list_sales(request: Request, limit: int = 30, since: int = 0, today: int = 0,
               _: bool = Depends(require_staff)):
    limit = max(1, min(limit, 200))
    query = {"_id": {"$gt": since}} if since else {}
    if today:
        query["day"] = today_prefix()
    rows = db.sales.find(query).sort([("_id", DESCENDING)]).limit(limit)
    return [sale_dict(s) for s in rows]


@app.get("/api/sales/{sale_id}")
def get_sale(sale_id: int, _: bool = Depends(require_staff)):
    sale = db.sales.find_one({"_id": sale_id})
    if not sale:
        raise HTTPException(status_code=404, detail="Bill not found")
    return sale_dict(sale)


def _set_void(sale_id: int, voided: bool) -> dict:
    result = db.sales.update_one({"_id": sale_id}, {"$set": {"voided": voided}})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Bill not found")
    return {"ok": True, "voided": voided}


@app.post("/api/sales/{sale_id}/void")
def void_sale(sale_id: int, _: bool = Depends(require_staff)):
    return _set_void(sale_id, True)


@app.post("/api/sales/{sale_id}/unvoid")
def unvoid_sale(sale_id: int, _: bool = Depends(require_staff)):
    return _set_void(sale_id, False)


# ----------------------------------------------------------------------------
# stats
# ----------------------------------------------------------------------------


@app.get("/api/stats")
def stats(request: Request, _: bool = Depends(require_staff)):
    day = today_prefix()
    today_sales = list(db.sales.find({"voided": False, "day": day}))
    all_sales = list(db.sales.find({"voided": False}, {"total_p": 1}))

    total = sum(int(s["total_p"]) for s in today_sales)
    bills = len(today_sales)

    per_product = {}
    hourly = {}
    items_today = 0
    for s in today_sales:
        hourly[s["hour"]] = hourly.get(s["hour"], 0) + int(s["total_p"])
        for i in s.get("items", []):
            key = i["code"]
            row = per_product.setdefault(
                key, {"name": i["name"], "code": i["code"], "qty": 0, "revenue": 0}
            )
            row["qty"] += int(i["qty"])
            row["revenue"] += int(i["qty"]) * int(i["price_p"])
            items_today += int(i["qty"])

    per_product = sorted(per_product.values(), key=lambda r: r["revenue"], reverse=True)
    alltime_total = sum(int(s["total_p"]) for s in all_sales)
    return {
        "today": {"total": total, "total_text": rupees(total), "bills": bills,
                  "items": items_today},
        "alltime": {"total": alltime_total, "total_text": rupees(alltime_total),
                    "bills": len(all_sales)},
        "per_product": [
            {"name": r["name"], "code": r["code"], "qty": r["qty"],
             "revenue": r["revenue"], "revenue_text": rupees(r["revenue"])}
            for r in per_product
        ],
        "hourly": [
            {"hour": h, "revenue": hourly[h],
             "bills": sum(1 for s in today_sales if s["hour"] == h)}
            for h in sorted(hourly)
        ],
    }


# ----------------------------------------------------------------------------
# reviews
# ----------------------------------------------------------------------------


@app.post("/api/reviews")
def add_review(body: ReviewIn, request: Request):
    ensure_db()
    if not review_allowed(client_ip(request)):
        raise HTTPException(
            status_code=429,
            detail="That is a lot of reviews from one device. Please try again later.",
        )
    rid = next_id("reviews")
    db.reviews.insert_one(
        {"_id": rid, "name": (body.name or "").strip()[:40], "rating": int(body.rating),
         "comment": (body.comment or "").strip()[:400], "approved": False,
         "created_at": utcnow()}
    )
    return {"ok": True, "message": "Thanks! Your review is in."}


@app.get("/api/reviews")
def public_reviews(limit: int = 20):
    ensure_db()
    limit = min(max(1, limit), 50)
    rows = list(db.reviews.find({"approved": True}).sort([("_id", DESCENDING)]).limit(limit))
    agg = list(db.reviews.find({"approved": True}, {"rating": 1}))
    count = len(agg)
    average = round(sum(r["rating"] for r in agg) / count, 1) if count else 0
    return {
        "count": count,
        "average": average,
        "items": [
            {"name": r.get("name") or "Guest", "rating": r["rating"],
             "comment": r.get("comment", ""), "when": pretty_time(r["created_at"])}
            for r in rows
        ],
    }


@app.get("/api/reviews/all")
def all_reviews(_: bool = Depends(require_staff)):
    rows = db.reviews.find().sort([("_id", DESCENDING)]).limit(300)
    return [
        {"id": int(r["_id"]), "name": r.get("name") or "Guest", "rating": r["rating"],
         "comment": r.get("comment", ""), "approved": bool(r.get("approved")),
         "when": pretty_time(r["created_at"])}
        for r in rows
    ]


@app.post("/api/reviews/{rid}/approve")
def approve_review(rid: int, _: bool = Depends(require_staff)):
    result = db.reviews.update_one({"_id": rid}, {"$set": {"approved": True}})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Review not found")
    return {"ok": True}


@app.delete("/api/reviews/{rid}")
def delete_review(rid: int, _: bool = Depends(require_staff)):
    result = db.reviews.delete_one({"_id": rid})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Review not found")
    return {"ok": True}


# ----------------------------------------------------------------------------
# qr + exports + pdf
# ----------------------------------------------------------------------------


@app.get("/api/qr/{code}.svg")
def qr_svg(code: str, request: Request):
    """QR for a product label, or ?data=... for any payload."""
    data = request.query_params.get("data") or (QR_PREFIX + code.upper())
    if len(data) > 400:
        raise HTTPException(status_code=400, detail="QR payload is too long (400 characters max)")
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=1)
    buf = io.BytesIO()
    img.save(buf)
    return Response(content=buf.getvalue(), media_type="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=3600"})


def csv_safe(value) -> str:
    """Stop a spreadsheet from running an item name as a formula."""
    text = "" if value is None else str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


@app.get("/api/export.csv")
def export_csv(_: bool = Depends(require_staff)):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["bill", "time_ist", "voided", "item_code", "item", "qty",
                "unit_price", "line_total", "source"])
    for s in db.sales.find().sort([("_id", ASCENDING)]):
        for i in s.get("items", []):
            w.writerow([
                csv_safe(s.get("bill_no") or int(s["_id"])), pretty_time(s["created_at"]),
                "yes" if s.get("voided") else "no", csv_safe(i["code"]), csv_safe(i["name"]),
                i["qty"], rupees(i["price_p"]),
                rupees(int(i["price_p"]) * int(i["qty"])),
                s.get("source", "counter"),
            ])
    # the BOM makes Excel read the file as UTF-8 instead of mojibake
    body = "\ufeff" + out.getvalue()
    return Response(
        content=body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="sales.csv"'},
    )


@app.get("/api/backup.json")
def backup_json(_: bool = Depends(require_staff)):
    data = {
        "exported_at": utcnow(),
        "version": VERSION,
        "store": "mongodb",
        "products": list(db.products.find()),
        "sales": list(db.sales.find()),
        "reviews": list(db.reviews.find()),
    }
    return Response(
        content=json.dumps(data, indent=1, default=str),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="stall-backup.json"'},
    )


def pdf_receipt(sale: dict, review_url: str) -> bytes:
    pdf = FPDF(format=(80, 150), unit="mm")
    pdf.set_auto_page_break(auto=True, margin=6)
    pdf.add_page()
    pdf.set_margins(6, 6, 6)

    pdf.set_font("helvetica", "B", 10)
    pdf.multi_cell(0, 5, STALL_NAME, align="C", new_x="LMARGIN", new_y="NEXT")
    if HOUSE_NAME:
        pdf.set_font("helvetica", size=7)
        pdf.multi_cell(0, 4, HOUSE_NAME, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    pdf.set_font("helvetica", size=7)
    pdf.cell(0, 4, f"Bill {sale['bill_no']}", align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 4, pretty_time(sale["created_at"]), align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 4, "-" * 46, new_x="LMARGIN", new_y="NEXT")

    for it in sale["items"]:
        pdf.cell(34, 4, it["name"][:26], new_x="RIGHT", new_y="TOP")
        pdf.cell(12, 4, f"x{it['qty']}", align="R", new_x="RIGHT", new_y="TOP")
        pdf.cell(18, 4, it["line_text"], align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.cell(0, 3, "-" * 46, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "B", 9)
    pdf.cell(40, 6, "TOTAL", new_x="RIGHT", new_y="TOP")
    pdf.cell(24, 6, f"Rs {sale['total_text']}", align="R", new_x="LMARGIN", new_y="NEXT")
    if sale["voided"]:
        pdf.cell(0, 5, "*** VOID ***", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", size=7)
    pdf.ln(2)
    pdf.multi_cell(0, 4, "Thank you! Scan below to leave a review.", align="C",
                   new_x="LMARGIN", new_y="NEXT")
    try:
        qimg = qrcode.make(review_url, box_size=4, border=1)
        buf = io.BytesIO()
        qimg.save(buf, format="PNG")
        buf.seek(0)
        pdf.image(buf, x=25, w=30)
    except Exception:
        pass
    pdf.ln(2)
    pdf.set_font("helvetica", size=6)
    pdf.cell(0, 3, review_url[:52], align="C", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


@app.get("/api/sales/{sale_id}/pdf")
def sale_pdf(sale_id: int, request: Request, _: bool = Depends(require_staff)):
    sale = db.sales.find_one({"_id": sale_id})
    if not sale:
        raise HTTPException(status_code=404, detail="Bill not found")
    base = str(request.base_url).rstrip("/")
    pdf = pdf_receipt(sale_dict(sale), base + "/")
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="receipt-{sale_id}.pdf"'},
    )


# first connection attempt at import so a bad URI shows up in the deploy log
try:
    ensure_db()
except Exception as exc:  # noqa: BLE001 - reported by /healthz, retried per request
    print(f"[stall-pos] MongoDB not reachable yet: {exc}")

# ----------------------------------------------------------------------------
# a loud warning if this is still running on the dev defaults
# ----------------------------------------------------------------------------
_DEV_SECRETS = {"", "dev-secret-change-me", "change-this-to-a-long-random-string"}
if SECRET in _DEV_SECRETS:
    print("[stall-pos] WARNING: SECRET_KEY is still the default value. Set it before going live.")
if STAFF_PIN in ("", "2468"):
    print("[stall-pos] WARNING: STAFF_PIN is still 2468. Anyone who reads the README knows it.")
if MONGODB_URI.startswith("mongodb://127.0.0.1") or MONGODB_URI.startswith("mongodb://localhost"):
    print("[stall-pos] WARNING: MONGODB_URI points at localhost. Set your Atlas connection string.")
