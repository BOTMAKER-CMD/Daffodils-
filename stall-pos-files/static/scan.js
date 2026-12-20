/* phone scanner: camera QR -> cart -> sale */
let products = [];
let cart = {};
let stream = null;
let scanning = false;
let lockedCode = "";   // the label currently in front of the camera
let lockedAt = 0;
let hintAt = 0;
const CART_KEY = "stall_cart_v1";

mountTopbar("/scan");
loadConfig();

const video = $("#video");
const canvas = document.createElement("canvas");
const ctx = canvas.getContext("2d", { willReadFrequently: true });

function cartLines() {
  return Object.entries(cart).map(([id, qty]) => {
    const p = products.find((x) => x.id === Number(id));
    return { product_id: Number(id), qty, name: p ? p.name : "item", price: p ? p.price : 0 };
  });
}
const cartTotal = () => cartLines().reduce((s, l) => s + l.price * l.qty, 0);

function renderTiles() {
  const box = $("#tiles");
  if (!products.length) {
    box.innerHTML = '<p class="muted small">No items yet. Add them on the Products page.</p>';
    return;
  }
  box.innerHTML = products
    .map((p) => `<button class="tile" data-id="${p.id}">
        <div class="name">${esc(p.name)}</div>
        <div class="price">${money(p.price)}</div>
        <div class="code">${esc(p.code)}</div>
      </button>`)
    .join("");
  $$(".tile", box).forEach((b) => (b.onclick = () => addItem(Number(b.dataset.id), 1)));
}

function renderCart() {
  const lines = cartLines();
  const box = $("#cart");
  if (!lines.length) {
    box.innerHTML = '<span class="small muted">Nothing scanned yet.</span>';
  } else {
    box.innerHTML = lines
      .map(
        (l) => `<div class="cart-line">
          <div class="nm"><div class="t">${esc(l.name)}</div>
          <div class="tiny muted">${money(l.price)} each</div></div>
          <div class="qty">
            <button data-dec="${l.product_id}">−</button><span>${l.qty}</span><button data-inc="${l.product_id}">+</button>
          </div>
          <div class="mono" style="width:70px;text-align:right;font-size:13.5px">${money(l.price * l.qty)}</div>
        </div>`
      )
      .join("");
    $$("[data-inc]", box).forEach((b) => (b.onclick = () => addItem(Number(b.dataset.inc), 1)));
    $$("[data-dec]", box).forEach((b) => (b.onclick = () => addItem(Number(b.dataset.dec), -1)));
  }
  $("#cartTotal").textContent = money(cartTotal());
  $("#payBtn").disabled = cartTotal() <= 0;
  $("#payBtn").textContent = cartTotal() > 0 ? "Complete sale · " + money(cartTotal()) : "Complete sale";
}

function addItem(id, delta) {
  const p = products.find((x) => x.id === id);
  if (!p) return;
  const next = (cart[id] || 0) + delta;
  if (next <= 0) delete cart[id];
  else cart[id] = Math.min(next, 200);
  saveCart();
  renderCart();
  if (delta > 0) {
    beep(920, 55);
    if (navigator.vibrate) navigator.vibrate(35);
    $("#scanMsg").textContent = "Added " + p.name + " · " + money(p.price);
  }
}

function saveCart() {
  try { localStorage.setItem(CART_KEY, JSON.stringify(cart)); } catch (e) { /* private mode */ }
}

function loadCart() {
  try {
    const saved = JSON.parse(localStorage.getItem(CART_KEY) || "{}");
    if (!saved || typeof saved !== "object") return;
    const live = new Set(products.map((p) => p.id));
    Object.entries(saved).forEach(([id, qty]) => {
      if (live.has(Number(id)) && Number(qty) > 0) cart[id] = Math.min(Number(qty), 200);
    });
  } catch (e) { /* ignore a broken value */ }
}

function codeToProduct(raw) {
  const code = String(raw || "").trim().toUpperCase().replace("STALL:", "");
  return products.find((p) => p.code.toUpperCase() === code);
}

function handleCode(raw) {
  const now = Date.now();
  // One label stays in the camera for many frames. Only a label that leaves
  // the frame and comes back counts as a new scan, so the cart never runs away.
  if (raw === lockedCode) {
    const held = now - lockedAt;
    lockedAt = now;
    if (held > 700 && now - hintAt > 2500) {
      hintAt = now;
      $("#scanMsg").textContent = "Move the phone away, then scan again to add another.";
    }
    return;
  }
  lockedCode = raw;
  lockedAt = now;
  const p = codeToProduct(raw);
  if (!p) {
    $("#scanMsg").textContent = "Unknown code: " + raw;
    beep(220, 160);
    return;
  }
  addItem(p.id, 1);
}

function tick() {
  if (!scanning) return;
  if (video.readyState === video.HAVE_ENOUGH_DATA) {
    const w = video.videoWidth;
    const h = video.videoHeight;
    if (w && h) {
      const scale = Math.min(1, 640 / w);
      canvas.width = Math.round(w * scale);
      canvas.height = Math.round(h * scale);
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
      const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
      const found = window.jsQR ? jsQR(img.data, img.width, img.height, { inversionAttempts: "dontInvert" }) : null;
      if (found && found.data) handleCode(found.data);
      else if (lockedCode && Date.now() - lockedAt > 900) lockedCode = ""; // label left the frame
    }
  }
  setTimeout(tick, 180);
}

async function startCam() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    $("#camMsg").innerHTML = "This browser will not open the camera.<br>Open the site over <strong>https</strong>, or use “Tap to add instead” below.";
    return;
  }
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: "environment" } },
      audio: false,
    });
    video.srcObject = stream;
    await video.play();
    scanning = true;
    $("#camMsg").classList.add("hidden");
    $("#camState").textContent = "camera on";
    $("#camState").className = "badge ok";
    $("#startBtn").disabled = true;
    $("#stopBtn").disabled = false;
    tick();
  } catch (err) {
    $("#camMsg").innerHTML = "Camera blocked: " + esc(err.message) +
      "<br>Allow camera access in the browser, then try again.";
    toast("Camera blocked", "err");
  }
}

function stopCam() {
  scanning = false;
  lockedCode = "";
  if (stream) stream.getTracks().forEach((t) => t.stop());
  stream = null;
  $("#camState").textContent = "camera off";
  $("#camState").className = "badge";
  $("#camMsg").classList.remove("hidden");
  $("#startBtn").disabled = false;
  $("#stopBtn").disabled = true;
}

$("#startBtn").onclick = startCam;
$("#stopBtn").onclick = stopCam;

$("#manualBtn").onclick = () => {
  const v = $("#manual").value.trim();
  if (!v) return;
  const p = codeToProduct(v);
  if (!p) { toast("No item with code " + v, "err"); return; }
  addItem(p.id, 1);
  $("#manual").value = "";
  $("#manual").focus();
};
$("#manual").addEventListener("keydown", (e) => { if (e.key === "Enter") $("#manualBtn").click(); });

$("#clearBtn").onclick = () => { cart = {}; saveCart(); renderCart(); };

$("#payBtn").onclick = async () => {
  const lines = cartLines();
  if (!lines.length) return;
  const btn = $("#payBtn");
  btn.disabled = true;
  btn.textContent = "Saving…";
  try {
    const sale = await api("/api/sales", {
      method: "POST",
      body: { items: lines.map((l) => ({ product_id: l.product_id, qty: l.qty })), source: "scanner" },
    });
    cart = {};
    saveCart();
    renderCart();
    beep(1180, 120);
    if (navigator.vibrate) navigator.vibrate([40, 60, 40]);
    toast("Saved " + sale.bill_no + " · " + money(sale.total), "ok");
    $("#scanMsg").innerHTML = 'Saved <strong>' + esc(sale.bill_no) + '</strong> · ' + money(sale.total) +
      ' &middot; <a href="/receipt/' + sale.id + '?fmt=80" target="_blank" rel="noopener">receipt</a>';
  } catch (err) {
    toast(err.message, "err");
    renderCart();
  }
};

(async function boot() {
  try {
    products = await api("/api/products");
    renderTiles();
  } catch (e) {
    $("#tiles").innerHTML = '<p class="muted small">Could not load items.</p>';
  }
  loadCart();
  renderCart();
})();
