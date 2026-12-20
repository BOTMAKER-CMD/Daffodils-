# Stall POS — sales, receipts, QR scanning and reviews for one stall

A small, real web app for a single school-stall: bill items on a laptop, scan product
QR codes from a phone, print/download receipts instantly, and collect customer reviews
from a public page that people reach by scanning one QR code at your stall.

**Stack:** FastAPI (Python) + **MongoDB** (Atlas free tier) + plain HTML/CSS/JS.
No build step. Deploys to Render in about 15 minutes.

---

## What it does

| Screen | Who | What it is for |
|---|---|---|
| `/` | Customers | Public page: menu with prices, star-rating review form, reviews wall. This is what the stall QR code opens. |
| `/counter` | You, on the laptop | Tap items to build a bill, complete it, then print an 80mm or A4 receipt, download a PDF, or start the next bill. Live revenue, item count, average bill, and every bill from the phones appears here automatically. |
| `/scan` | You, on a phone | Camera opens, you scan a product QR label, it is added to the phone's bill. Tap "Complete sale" and it lands on the laptop counter in about 4 seconds. Manual code entry and tap-to-add are there as fallbacks. |
| `/admin` | You | Add items and prices, archive items, change prices, approve or delete reviews, export CSV and a full JSON backup. |
| `/labels` | You, before the event | Printable sheet of QR labels, one per product, with name and price. Choose how many copies of each. Cut, stick, done. |
| `/receipt/<id>` | You | Receipt for any bill: 80mm thermal layout, A4 layout, PDF download, and a Void button. |

Money is stored in paise (integers), so there is no rounding drift. All times are IST.

## Hosting

Repo: <https://github.com/BOTMAKER-CMD/Daffodils->

One-click deploy to Render (it reads `render.yaml` and asks for `STAFF_PIN` and
`MONGODB_URI` on the way in):

<https://render.com/deploy?repo=https://github.com/BOTMAKER-CMD/Daffodils->

You still need a free MongoDB Atlas cluster first — see **Database: MongoDB** below,
or `DEPLOY.md` for the click-by-click version.

---

## What changed in 2.1

An audit pass fixed the things that would have bitten you on the day:

| Fixed | Why it mattered |
|---|---|
| A scanned label no longer re-adds itself | Holding the phone at one QR added the item every 1.5 s. Now a label has to leave the frame before it counts again. |
| The phone cart survives a reload | Locked screen or a refresh mid-bill used to empty the cart; it is saved on the phone. |
| `Live sales` means today, and reads as cards on a phone | The list was all-time but said "today", and the table squeezed into unreadable columns on Android. |
| `1 bill`, not `1 bills` | Pluralisation on the counter stats. |
| Prices can no longer be saved negative or blank | `PATCH /api/products` accepted a negative price and a whitespace-only name. |
| Editing a price keeps your place | The whole table used to re-render on every keystroke commit. |
| The PIN is throttled | 8 wrong PINs from one IP blocks logins for 5 minutes. |
| The review wall is throttled | 8 reviews per IP per 30 minutes, so nobody can spam it. |
| `?next=` cannot leave the site | `/login?next=https://evil…` used to redirect off-site after login. |
| CSV opens cleanly in Excel | UTF-8 BOM, and item names starting with `=`/`+`/`-`/`@` are neutralised. |
| Duplicate item codes return a clear 400 | A race used to surface as a 500. |
| Long item lists are cut, not broken | Truncation used to slice HTML entities in half. |
| Print and mobile details | Labels never split across a page, 3-up print grid, 40 px touch targets, visible focus rings, `prefers-reduced-motion`. |
| Item edits reach the counter | The counter re-reads the menu every 30 s, so a new item appears without a reload. |

---

## Database: MongoDB

One database (`MONGODB_DB`, default `stall`) with four collections:

| Collection | Shape |
|---|---|
| `products` | `{_id: int, code: "P001", name, price_p: int, active: bool, created_at}` |
| `sales` | `{_id: int, bill_no, total_p, note, source, voided, created_at, day, hour, items: [{product_id, code, name, price_p, qty}]}` — the bill lines are embedded, so one bill is one document |
| `reviews` | `{_id: int, name, rating, comment, approved, created_at}` |
| `counters` | `{_id: "products" \| "sales" \| "reviews", seq: int}` — gives the readable `#0001`, `#0002` bill numbers |

Indexes: unique `products.code`, `sales (day, voided)`, `reviews (approved, _id)`.
Every bill line keeps a snapshot of the item name and price, so editing a price later
never rewrites an old receipt. Totals are always recomputed on the server from the
database — the browser's numbers are never trusted.

### Create the free Atlas cluster (5 minutes, no card)

1. Sign up at <https://www.mongodb.com/cloud/atlas/register>.
2. **Build a Database → M0 Free** → pick any region close to you (Mumbai / Singapore).
3. **Database Access → Add New Database User** → username + password. Save them.
4. **Network Access → Add IP Address → Allow access from anywhere** (`0.0.0.0/0`).
   Required: Render's outbound IPs are not fixed on the free plan.
5. **Connect → Drivers → Python** → copy the string:
   `mongodb+srv://USER:PASSWORD@cluster0.xxxxx.mongodb.net/?retryWrites=true&w=majority`
   That whole string is your `MONGODB_URI` (the app appends the database name itself,
   via `MONGODB_DB`).

The free M0 tier is 512 MB and stays free — a stall's whole day of bills is a few
hundred kilobytes.

---

## Run it locally

You need a MongoDB to point at. Easiest: use the same Atlas cluster from above.

```bash
cd stall-pos
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export MONGODB_URI='mongodb+srv://...'   # your Atlas string
export STAFF_PIN=2468
uvicorn app:app --reload --port 8000
```

Open <http://127.0.0.1:8000/counter>, log in with the PIN, and the six sample items are
there to edit on `/admin`. No local MongoDB installed? Then run a throwaway in-memory
database for a UI check:

```bash
pip install -r requirements-dev.txt      # adds mongomock + httpx
MONGO_MOCK=1 uvicorn app:app --port 8000
```

(Data vanishes on restart — never use that at the stall.)

### Tests

```bash
python tests/test_app.py     # 80+ checks against an in-memory database
```

It covers the login guard, product CRUD, bills, void/unvoid, stats, PDF, QR, reviews,
exports and the throttles. All green before you ship.

The phone camera needs HTTPS, so locally it says the camera is blocked; use "Tap to add
instead" on the laptop. On the deployed HTTPS site the camera works.

---

## Put it online on Render (needed for the stall QR + phone camera)

1. Push this folder to a GitHub repo.
2. On <https://render.com> → **New → Web Service** → pick the repo.
3. Runtime **Python 3**, build command `pip install -r requirements.txt`,
   start command `uvicorn app:app --host 0.0.0.0 --port $PORT`.
4. Plan **Free** is fine — your data is in Atlas, not on Render's disk, so a sleeping
   or restarted web service loses nothing.
5. Environment variables:

   | Key | Value |
   |---|---|
   | `STALL_NAME` | your stall's name |
   | `HOUSE_NAME` | your house, e.g. `Blue House` |
   | `EVENT_NAME` | e.g. `Christmas Candle Fest` |
   | `STAFF_PIN` | your own PIN, not 2468 |
   | `SECRET_KEY` | any long random string |
   | `MONGODB_URI` | the Atlas string |
   | `MONGODB_DB` | `stall` |

6. Deploy. Your URL is `https://<name>.onrender.com`. Check `https://<name>.onrender.com/healthz`
   — it must say `{"ok": true, "db": "mongodb"}`. If it says 503, the Mongo URI or the
   Atlas IP allowlist is wrong; the error text is in the response and in Render's log.

`render.yaml` in this folder describes all of the above if you prefer a Blueprint.
Railway or Fly work the same way: set the same variables, `Procfile` is included.

---

## The stall QR code (the one customers scan)

After deploying, make a QR that points at your public URL (e.g. `https://stall.onrender.com/`).
Any QR generator works, or use the app itself: open
`https://<your-url>/api/qr/home.svg?data=https://<your-url>/` and print that image.
Stick it on the counter. Customers scan → menu, review form, reviews.

Every receipt also prints a QR to the same page, so people can rate you right after paying.

---

## Day-of checklist

1. **Night before:** add every item and its price on `/admin`; open `/labels`, set copies
   per item, print, cut, stick the labels on the products (or on the tray/price card).
2. Log in on the laptop → `/counter`. Log in on each phone → `/scan` (once; the cookie lasts 14 hours).
3. Sell. Laptop: tap items → **Complete sale** → **Print 80mm**. Phone: **Start camera** →
   scan → **Complete sale**; it shows up on the laptop with a beep and a "phone" badge.
4. Watch **Revenue today** on the counter. It only counts non-voided bills.
5. Every hour or two, `/admin` → **Sales as CSV** and **Full backup (JSON)**. Keep them in
   a shared drive. Atlas also keeps its own copy, but a file in your hand is a file in your hand.
6. At the end: download both files again and screenshot the counter totals.

---

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `STALL_NAME` | `Christmas Candle Fest Stall` | Shown on every page and receipt |
| `HOUSE_NAME` | empty | Your house, shown under the stall name |
| `EVENT_NAME` | `Christmas Candle Fest` | Small line on the receipt |
| `STAFF_PIN` | `2468` | PIN for counter / scanner / admin. **Change it.** |
| `SECRET_KEY` | dev value | Signs the login cookie. Any long random string. |
| `MONGODB_URI` | `mongodb://127.0.0.1:27017` | Atlas connection string |
| `MONGODB_DB` | `stall` | Database name inside the cluster |
| `MONGO_MOCK` | unset | `1` = in-memory fake database for UI testing only |

The two throttles live at the top of `app.py` (`LOGIN_MAX_FAILS`, `LOGIN_WINDOW`,
`LOGIN_BLOCK`, `REVIEW_MAX`, `REVIEW_WINDOW`) if you want different numbers. They are
in-process, which is right for one instance; on several workers each keeps its own count.

Copy `.env.example` if you like, but most hosts want the values typed into their dashboard.

---

## How it fits together

```
phone (/scan)  --QR-->  POST /api/sales  --+--> MongoDB Atlas
laptop (/counter) ------>  GET /api/sales?since=<id>  (every 4 s, so phone sales appear live)
customer (/ )  --QR-->  POST /api/reviews  -> approved by staff on /admin -> shown on /
receipt      ->  /receipt/<id>?fmt=80|a4  (browser print)   +  /api/sales/<id>/pdf (fpdf2)
labels       ->  /api/qr/<CODE>.svg  (server-side QR, SVG so it prints crisp)
```

Files:

```
app.py                 all routes, Mongo data layer, auth, PDF + QR generation
static/app.css         the whole look (desktop + mobile + print styles)
static/common.js       fetch helper, money format, toasts, top bar
static/counter.js      laptop billing screen
static/scan.js         camera QR scanner (jsQR) + phone cart
static/admin.js        items and review moderation
static/public.js       customer menu + reviews
static/receipt.js      80mm / A4 receipt rendering
static/pages/*.html    one HTML file per screen
static/jsqr.js         vendored QR decoder (MIT), so nothing loads from a CDN
```

### API (all JSON, staff routes need the login cookie)

```
POST /api/login {pin}                  GET  /api/me            GET  /api/config
GET  /api/products?all=1               POST /api/products {name, price, code?}
PATCH/api/products/{id} {name?,price?,active?}   DELETE /api/products/{id}   (archive)
POST /api/sales {items:[{product_id|code, qty}], note?, source?}
GET  /api/sales?limit=&since=&today=1  GET  /api/sales/{id}    POST /api/sales/{id}/void|unvoid
GET  /api/sales/{id}/pdf               GET  /api/stats         GET /api/export.csv
GET  /api/backup.json                  GET  /api/qr/{code}.svg?data=
POST /api/reviews {name?,rating,comment?}    GET /api/reviews   GET /api/reviews/all
POST /api/reviews/{id}/approve         DELETE /api/reviews/{id}
GET  /healthz
```

---

## Small things worth knowing

- **Receipts on a thermal printer:** the 80mm page prints to a standard 80mm thermal
  printer through the browser's print dialog (choose the printer, no margins). If you only
  have A4, use the A4 version and cut it.
- **PDF receipts:** `/api/sales/<id>/pdf` is a real PDF (80mm wide, single page) you can
  send on WhatsApp. It prints `Rs 120.00`; the browser receipts print `₹120.00` because the
  built-in PDF font has no rupee glyph. Ask me if you want ₹ in the PDF too.
- **Reviews start hidden.** A customer's review appears on `/` only after you approve it on
  `/admin`. Approve quickly during the event so the wall looks alive; delete anything rude.
- **Void, don't delete.** A wrong bill is voided (struck off, excluded from totals, still
  visible in the list and the CSV) so the record stays honest.
- **Codes:** every item gets a code like `P001`, and its QR contains `STALL:P001`. A stray
  QR code from packaging will not match anything and is ignored with a low beep.
- **Money never floats:** prices are integers in paise end to end.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `/healthz` returns 503 | Mongo URI wrong, password has special characters (URL-encode them), or Atlas network access is not open to `0.0.0.0/0`. |
| App loads but items/bills are empty after a redeploy | You are pointing at a different database. Check `MONGODB_URI` / `MONGODB_DB` did not change. Data lives in Atlas, not on Render. |
| "Camera blocked" on the phone | The site must be HTTPS. Open the `https://` URL, allow camera permission in the browser, then Start camera again. |
| Phone sale does not appear on the laptop | Both must be logged in and the laptop must have the counter page open (it polls every 4 s). Check the network, then refresh. |
| Everyone gets logged out | The web service restarted, or the cookie expired after 14 h. Log in again with the PIN. |
| First request of the day is slow | Free Render instances sleep. Open the site once a few minutes before you start selling. |
| QR label does not scan | Print at 100% scale (not "fit to page"), keep the label flat, and hold the phone ~15 cm away in good light. |
| "Too many wrong PINs" | Eight wrong PINs from one IP block logins for 5 minutes. Wait, or restart the web service. |
| Wrong PIN / forgot it | Change `STAFF_PIN` in the environment variables and redeploy. |
