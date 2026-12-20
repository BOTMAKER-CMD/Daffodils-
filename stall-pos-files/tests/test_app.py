"""End-to-end tests for the Stall POS app, against an in-memory Mongo.

Run:  pip install -r requirements-dev.txt
      python tests/test_app.py
"""
import os
import sys

os.environ["MONGO_MOCK"] = "1"
os.environ["STAFF_PIN"] = "2468"
os.environ["STALL_NAME"] = "Test Stall"
os.environ["HOUSE_NAME"] = "Blue House"

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402
import app as A  # noqa: E402

fails = []


def check(name, cond, extra=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {extra}")
        fails.append(name)


c = TestClient(A.app)

print("\n== public ==")
r = c.get("/healthz")
check("healthz 200", r.status_code == 200, r.text[:200])
check("healthz ok body", r.json().get("ok") is True)

for p in ["/", "/login"]:
    r = c.get(p)
    check(f"GET {p}", r.status_code == 200, r.status_code)

for p in ["/counter", "/scan", "/admin", "/labels", "/receipt/1"]:
    r = c.get(p, follow_redirects=False)
    check(f"GET {p} -> redirect to login", r.status_code in (303, 307), r.status_code)

r = c.get("/api/products")
check("products public", r.status_code == 200 and len(r.json()) == 6, r.text[:200])
check("product shape", set(r.json()[0]) == {"id", "code", "name", "price", "price_text", "active"})

r = c.get("/api/config")
check("config", r.json()["stall_name"] == "Test Stall")
check("config review_url", r.json()["review_url"].endswith("/"))

print("\n== auth ==")
r = c.post("/api/login", json={"pin": "0000"})
check("bad pin 401", r.status_code == 401, r.status_code)
r = c.post("/api/login", json={"pin": "2468"})
check("good pin 200", r.status_code == 200, r.text[:120])
check("cookie set", "stall_auth" in c.cookies)

r = c.get("/api/me")
check("me staff", r.json()["staff"] is True)

for p in ["/counter", "/scan", "/admin", "/labels"]:
    r = c.get(p, follow_redirects=False)
    check(f"GET {p} 200 when logged in", r.status_code == 200, r.status_code)

print("\n== staff guards ==")
anon = TestClient(A.app)
for m, p in [("get", "/api/sales"), ("get", "/api/stats"), ("get", "/api/export.csv"),
             ("get", "/api/backup.json"), ("get", "/api/reviews/all"),
             ("post", "/api/products"), ("post", "/api/sales")]:
    r = anon.post(p, json={}) if m == "post" else anon.get(p)
    check(f"anon {m.upper()} {p} 401", r.status_code == 401, r.status_code)

print("\n== products ==")
r = c.post("/api/products", json={"name": "Samosa", "price": 25.5})
check("create product", r.status_code == 200, r.text[:200])
p = r.json()
check("price in paise", p["price"] == 2550, p["price"])
check("auto code", p["code"] == "P007", p["code"])
pid = p["id"]

r = c.post("/api/products", json={"name": "Dup", "price": 10, "code": "p007"})
check("duplicate code 400", r.status_code == 400, r.status_code)
check("duplicate code message", "already used" in r.text, r.text[:120])

r = c.post("/api/products", json={"name": "   ", "price": 10})
check("blank name rejected", r.status_code == 422, r.status_code)
r = c.post("/api/products", json={"name": "Neg", "price": -5})
check("negative price rejected", r.status_code == 422, r.status_code)

r = c.patch(f"/api/products/{pid}", json={"price": 30})
check("patch price", r.status_code == 200 and r.json()["price"] == 3000, r.text[:120])
r = c.patch(f"/api/products/{pid}", json={"price": -1})
check("patch negative price rejected", r.status_code == 422, r.status_code)
r = c.patch(f"/api/products/{pid}", json={"name": "  "})
check("patch blank name rejected", r.status_code == 422, r.status_code)
r = c.patch("/api/products/9999", json={"price": 30})
check("patch missing 404", r.status_code == 404, r.status_code)

r = c.delete(f"/api/products/{pid}")
check("archive product", r.status_code == 200)
r = c.get("/api/products")
check("archived hidden from public", all(x["id"] != pid for x in r.json()))
r = c.get("/api/products?all=1")
check("archived visible to staff", any(x["id"] == pid for x in r.json()))

print("\n== sales ==")
r = c.post("/api/sales", json={"items": [{"product_id": 1, "qty": 2}, {"code": "P005", "qty": 1}]})
check("create sale", r.status_code == 200, r.text[:200])
s = r.json()
check("sale total", s["total"] == 6000 * 2 + 2000, s["total"])
check("bill_no", s["bill_no"] == "#0001", s["bill_no"])
sid = s["id"]

r = c.post("/api/sales", json={"items": [{"code": "STALL:P002", "qty": 1}], "source": "scanner"})
check("QR prefix stripped", r.status_code == 200, r.text[:200])
check("scanner source", r.json()["source"] == "scanner")

r = c.post("/api/sales", json={"items": [{"code": "NOPE", "qty": 1}]})
check("unknown item 400", r.status_code == 400, r.status_code)
r = c.post("/api/sales", json={"items": [{"product_id": pid, "qty": 1}]})
check("archived item refused", r.status_code == 400, r.status_code)
r = c.post("/api/sales", json={"items": []})
check("empty bill 422", r.status_code == 422, r.status_code)
r = c.post("/api/sales", json={"items": [{"product_id": 1, "qty": 0}]})
check("qty 0 rejected", r.status_code == 422, r.status_code)

r = c.get("/api/sales")
check("list sales", r.status_code == 200 and len(r.json()) == 2, r.text[:120])
r = c.get("/api/sales?since=1")
check("since filter", len(r.json()) == 1, len(r.json()) if r.status_code == 200 else r.text)
r = c.get("/api/sales?today=1")
check("today filter", len(r.json()) == 2, len(r.json()) if r.status_code == 200 else r.text)
r = c.get("/api/sales?today=1&since=1")
check("today + since", len(r.json()) == 1, r.text[:120])
r = c.get("/api/sales/999")
check("missing sale 404", r.status_code == 404)

print("\n== stats ==")
st = c.get("/api/stats").json()
check("stats total", st["today"]["total"] == 14000 + 5000, st["today"])
check("stats bills", st["today"]["bills"] == 2, st["today"]["bills"])
check("stats items", st["today"]["items"] == 4, st["today"]["items"])
check("per_product", len(st["per_product"]) == 3, st["per_product"])
check("hourly", len(st["hourly"]) >= 1, st["hourly"])

r = c.post(f"/api/sales/{sid}/void")
check("void", r.status_code == 200)
st = c.get("/api/stats").json()
check("void excluded from totals", st["today"]["total"] == 5000, st["today"]["total"])
check("voided still listed", any(x["voided"] for x in c.get("/api/sales").json()))
c.post(f"/api/sales/{sid}/unvoid")
check("unvoid restores", c.get("/api/stats").json()["today"]["total"] == 19000)
r = c.post("/api/sales/999/void")
check("void missing sale 404", r.status_code == 404, r.status_code)

print("\n== receipt / pdf / qr ==")
r = c.get("/receipt/1")
check("receipt page", r.status_code == 200 and "text/html" in r.headers["content-type"])
r = c.get("/api/sales/1/pdf")
check("pdf 200", r.status_code == 200, r.text[:300])
check("pdf magic", r.content[:4] == b"%PDF", r.content[:8])
print("     pdf bytes:", len(r.content))
r = c.get("/api/sales/999/pdf")
check("missing pdf 404", r.status_code == 404)

r = c.get("/api/qr/P001.svg")
check("qr svg", r.status_code == 200 and b"<svg" in r.content[:200], r.content[:80])
r = c.get("/api/qr/home.svg?data=https://example.com/")
check("qr custom data", r.status_code == 200)
r = c.get("/api/qr/x.svg?data=" + "a" * 500)
check("qr payload capped", r.status_code == 400, r.status_code)

print("\n== reviews ==")
r = c.post("/api/reviews", json={"name": "Aarav", "rating": 5, "comment": "Great!"})
check("add review", r.status_code == 200, r.text[:120])
r = c.get("/api/reviews")
check("hidden until approved", r.json()["count"] == 0, r.json())
r = c.post("/api/reviews/1/approve")
check("approve", r.status_code == 200)
r = c.get("/api/reviews")
check("shown after approve", r.json()["count"] == 1 and r.json()["average"] == 5.0, r.json())
r = c.post("/api/reviews", json={"rating": 0})
check("rating 0 rejected", r.status_code == 422)
r = c.post("/api/reviews", json={"rating": 6})
check("rating 6 rejected", r.status_code == 422)
r = c.post("/api/reviews/999/approve")
check("approve missing 404", r.status_code == 404, r.status_code)
r = c.delete("/api/reviews/1")
check("delete review", r.status_code == 200)
check("count back to 0", c.get("/api/reviews").json()["count"] == 0)
r = c.delete("/api/reviews/1")
check("delete missing 404", r.status_code == 404, r.status_code)

print("\n== csv safety ==")
check("csv_safe prefixes a formula", A.csv_safe("=SUM(A1)") == "'=SUM(A1)", A.csv_safe("=SUM(A1)"))
check("csv_safe leaves normal text alone", A.csv_safe("Masala Chai") == "Masala Chai")
check("csv_safe handles a leading plus", A.csv_safe("+91 999") == "'+91 999")

print("\n== exports ==")
r = c.get("/api/export.csv")
check("csv 200", r.status_code == 200, r.status_code)
text = r.content.decode("utf-8-sig")
rows = text.strip().splitlines()
check("csv header", rows[0].startswith("bill,time_ist,voided"), rows[0])
check("csv rows", len(rows) == 4, len(rows))
check("csv utf-8 bom", r.content[:3] == b"\xef\xbb\xbf", r.content[:6])
r = c.get("/api/backup.json")
check("backup 200", r.status_code == 200)
b = r.json()
check("backup keys", {"products", "sales", "reviews"} <= set(b), list(b))

print("\n== logout ==")
r = c.post("/api/logout")
check("logout", r.status_code == 200)
check("staff after logout", c.get("/api/me").json()["staff"] is False)

print("\n== pages sanity ==")
anon2 = TestClient(A.app)
for p in ["/", "/login"]:
    html = anon2.get(p).text
    check(f"{p} has no template leftovers", "{{" not in html)

print("\n== login throttle (last: it blocks this IP) ==")
codes = [anon2.post("/api/login", json={"pin": "1111"}).status_code for _ in range(10)]
check("wrong PINs get 401 then 429", 401 in codes and 429 in codes, codes)
r = anon2.post("/api/login", json={"pin": "2468"})
check("correct PIN also blocked while throttled", r.status_code == 429, r.status_code)

print("\n" + ("ALL PASS" if not fails else f"{len(fails)} FAILURES: {fails}"))
sys.exit(1 if fails else 0)
