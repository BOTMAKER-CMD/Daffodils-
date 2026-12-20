/* shared helpers */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

function money(p) {
  const v = (Number(p) || 0) / 100;
  return "\u20b9" + v.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

/* cut long text without slicing an HTML entity in half */
function clip(s, n) {
  const t = String(s == null ? "" : s);
  return t.length > n ? t.slice(0, n - 1) + "…" : t;
}

/* "1 bill" / "3 bills" */
function plural(n, one, many) {
  return n + " " + (Number(n) === 1 ? one : many || one + "s");
}

async function api(path, opts = {}) {
  let res;
  try {
    res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      ...opts,
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
  } catch (e) {
    throw new Error("Cannot reach the server. Check the connection and try again.");
  }
  if (res.status === 401) {
    if (!location.pathname.startsWith("/login")) {
      location.href = "/login?next=" + encodeURIComponent(location.pathname + location.search);
    }
    throw new Error("Login required");
  }
  const ct = res.headers.get("content-type") || "";
  const data = ct.includes("application/json") ? await res.json() : await res.text();
  if (!res.ok) {
    const msg = (data && data.detail) || "Request failed (" + res.status + ")";
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return data;
}

let toastTimer = null;
function toast(msg, kind = "") {
  let el = $("#toast");
  if (!el) {
    el = document.createElement("div");
    el.id = "toast";
    document.body.appendChild(el);
  }
  el.textContent = msg;
  el.className = "show " + kind;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.className = kind), 2600);
}

function beep(freq = 880, ms = 90) {
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    const ctx = new Ctx();
    const o = ctx.createOscillator();
    const g = ctx.createGain();
    o.frequency.value = freq;
    o.type = "sine";
    o.connect(g);
    g.connect(ctx.destination);
    g.gain.setValueAtTime(0.08, ctx.currentTime);
    o.start();
    o.stop(ctx.currentTime + ms / 1000);
    setTimeout(() => ctx.close(), ms + 120);
  } catch (e) { /* audio is optional */ }
}

async function loadConfig() {
  try {
    const cfg = await api("/api/config");
    $$("[data-stall-name]").forEach((el) => (el.textContent = cfg.stall_name));
    $$("[data-house-name]").forEach((el) => {
      el.textContent = cfg.house_name || "";
      if (!cfg.house_name) el.classList.add("hidden");
    });
    $$("[data-version]").forEach((el) => (el.textContent = "v" + cfg.version));
    $$("[data-review-url]").forEach((el) => (el.textContent = cfg.review_url));
    if (document.body.dataset.titleFromStall !== undefined || $("h1[data-stall-name]")) {
      document.title = cfg.stall_name;
    }
    return cfg;
  } catch (e) {
    return null;
  }
}

function starRow(n, total = 5) {
  let out = "";
  for (let i = 1; i <= total; i++) out += i <= n ? "\u2605" : "\u2606";
  return out;
}

function navHtml(active) {
  const links = [
    ["/counter", "Counter"],
    ["/scan", "Scan (phone)"],
    ["/admin", "Products"],
    ["/labels", "QR labels"],
    ["/", "Customer page"],
  ];
  return links
    .map(
      ([href, label]) =>
        `<a href="${href}"${href === active ? ' class="active" aria-current="page"' : ""}>${label}</a>`
    )
    .join("");
}

function mountTopbar(active, title) {
  const bar = $("#topbar");
  if (!bar) return;
  bar.innerHTML = `
    <div class="topbar-inner">
      <div class="brand">
        <span class="dot"></span>
        <span data-stall-name>Stall</span>
        <small data-house-name></small>
      </div>
      <nav class="nav">${navHtml(active)}<a href="#" id="logoutBtn" class="muted">Log out</a></nav>
    </div>`;
  const lb = $("#logoutBtn");
  if (lb) lb.onclick = async (e) => {
    e.preventDefault();
    await api("/api/logout", { method: "POST" });
    location.href = "/login";
  };
}
