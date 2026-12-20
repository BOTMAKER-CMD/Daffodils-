# Hosting it — exact clicks

You need two accounts, both free, both yours (I cannot create accounts or enter your
passwords): **MongoDB Atlas** for the data and **Render** for the website.

Total time: about 15 minutes. Do this once, before 24th.

---

## Step 1 — Database: MongoDB Atlas (5 min)

1. <https://www.mongodb.com/cloud/atlas/register> → sign up (Google login works).
2. **Build a Database** → **M0 FREE** → Region: **Mumbai (ap-south-1)** → Create.
3. **Database Access → Add New Database User**
   - Username: `stall`   Password: **Generate** and copy it somewhere safe.
   - Role: *Read and write to any database*.
4. **Network Access → Add IP Address → Allow access from anywhere** (`0.0.0.0/0`) → Confirm.
   (Required: Render's outbound IPs change on the free plan.)
5. **Database → Connect → Drivers → Python 3** → copy the string that looks like
   `mongodb+srv://stall:<password>@cluster0.xxxxx.mongodb.net/?retryWrites=true&w=majority`
   If your password has `@ : / ?` characters, replace each with its URL code
   (`@`→`%40`, `:`→`%3A`, `/`→`%2F`, `?`→`%3F`).

That string is your `MONGODB_URI`. Keep it private — it is a password.

---

## Step 2 — Website: Render (10 min)

1. Put this folder on GitHub (new repo → upload the files, or `git push`).
2. <https://render.com> → sign up with GitHub.
3. **New → Blueprint** (Render reads `render.yaml` from the repo) — or **New → Web Service**
   and fill: Runtime **Python 3**, Build `pip install -r requirements.txt`,
   Start `uvicorn app:app --host 0.0.0.0 --port $PORT`, Plan **Free**.
4. Environment variables to add:

   | Key | Value |
   |---|---|
   | `MONGODB_URI` | the Atlas string from Step 1 |
   | `MONGODB_DB` | `stall` |
   | `STAFF_PIN` | your own PIN, e.g. `7412` — not 2468 |
   | `SECRET_KEY` | any long random text |
   | `STALL_NAME` | your stall's name |
   | `HOUSE_NAME` | your house |

5. **Create Web Service** and wait for "Live".
6. Open `https://<your-name>.onrender.com/healthz`.
   It must say `{"ok":true,"db":"mongodb",...}`. If it says 503, the URI or the Atlas
   IP allowlist is wrong — the message in that response names the problem.

---

## Step 3 — Before you sell

1. Open `/counter` on the laptop, log in with your PIN, and add your real items on `/admin`.
2. Open `/labels`, set copies, **Print sheet**, cut and stick.
3. Make one QR pointing at `https://<your-name>.onrender.com/` and stick it on the counter.
   (Or print `https://<your-name>.onrender.com/api/qr/home.svg?data=https://<your-name>.onrender.com/`)
4. Open the site once about 10 minutes before you start. **Render's free plan sleeps after
   15 minutes idle and takes ~50 seconds to wake up** — a customer should never be the one
   who wakes it. If you want no sleep at all, use Railway (Hobby, ~$5/month) with the same
   repo and the same environment variables; the `Procfile` is already there.

---

## Option B — Vercel (no GitHub needed, uses the CLI)

Vercel's dashboard cannot take a zip upload, so this path deploys from your laptop with the
Vercel CLI. `vercel.json` and `api/index.py` are already in this folder.

```bash
npm i -g vercel        # once
cd stall-pos
vercel                 # first run: log in, accept the defaults, creates a preview URL
vercel --prod          # publishes the real URL
```

Then set the environment variables in the Vercel dashboard
(**Project → Settings → Environment Variables**), and redeploy:

| Key | Value |
|---|---|
| `MONGODB_URI` | your Atlas string |
| `MONGODB_DB` | `stall` |
| `STAFF_PIN` | your PIN |
| `SECRET_KEY` | long random text |
| `STALL_NAME` | your stall's name |
| `HOUSE_NAME` | your house |

Check `https://<project>.vercel.app/healthz` — it must say `{"ok":true,"db":"mongodb"}`.

Notes for this host specifically:
- Python runs as a serverless function: ~1 s cold start (much faster than Render's free sleep),
  but a request must finish in **10 seconds** on the Hobby plan. Bills and receipts take
  well under a second, so this is fine.
- Static files are bundled through `includeFiles: ["static/**"]` in `vercel.json`. If the pages
  load but look unstyled, that pattern is the thing to check.
- Hobby is for non-commercial projects; a school stall qualifies.
