/* counter screen */
let products = [];
let cart = {}; // product_id -> qty
let lastSeenId = 0;
let firstLoad = true;

mountTopbar("/counter");
loadConfig();

function cartLines() {
  return Object.entries(cart).map(([id, qty]) => {
    const p = products.find((x) => x.id === Number(id));
    return { product_id: Number(id), qty, name: p ? p.name : "item", price: p ? p.price : 0 };
  });
}

function cartTotal() {
  return cartLines().reduce((s, l) => s + l.price * l.qty, 0);
}

function renderTiles() {
  const q = ($("#search").value || "").trim().toLowerCase();
  const list = products.filter(
    (p) => !q || p.name.toLowerCase().includes(q) || p.code.toLowerCase().includes(q)
  );
  const box = $("#tiles");
  $("#itemCount").textContent = products.length + " items";
  if (!list.length) {
    box.innerHTML = '<p class="muted small">Nothing matches. Add items on the Products page.</p>';
    return;
  }
  box.innerHTML = list
    .map(
      (p) => `<button class="tile" data-id="${p.id}">
        <div class="name">${esc(p.name)}</div>
        <div class="price">${money(p.price)}</div>
        <div class="code">${esc(p.code)}</div>
      </button>`
    )
    .join("");
  $$(".tile", box).forEach((b) => (b.onclick = () => addItem(Number(b.dataset.id), 1)));
}

function renderCart() {
  const lines = cartLines();
  const box = $("#cart");
  if (!lines.length) {
    box.innerHTML = '<span class="small muted">No items yet. Tap an item on the left.</span>';
  } else {
    box.innerHTML = lines
      .map(
        (l) => `<div class="cart-line">
          <div class="nm">
            <div class="t">${esc(l.name)}</div>
            <div class="tiny muted">${money(l.price)} each</div>
          </div>
          <div class="qty">
            <button data-dec="${l.product_id}" aria-label="minus">−</button>
            <span>${l.qty}</span>
            <button data-inc="${l.product_id}" aria-label="plus">+</button>
          </div>
          <div class="mono" style="width:74px;text-align:right;font-size:13.5px">${money(l.price * l.qty)}</div>
        </div>`
      )
      .join("");
    $$("[data-inc]", box).forEach((b) => (b.onclick = () => addItem(Number(b.dataset.inc), 1)));
    $$("[data-dec]", box).forEach((b) => (b.onclick = () => addItem(Number(b.dataset.dec), -1)));
  }
  const total = cartTotal();
  $("#cartTotal").textContent = money(total);
  $("#payBtn").disabled = total <= 0;
}

function addItem(id, delta) {
  const p = products.find((x) => x.id === id);
  if (!p) return;
  const next = (cart[id] || 0) + delta;
  if (next <= 0) delete cart[id];
  else cart[id] = Math.min(next, 200);
  renderCart();
  if (delta > 0) beep(920, 55);
}

function resetBill() {
  cart = {};
  $("#note").value = "";
  renderCart();
  $("#doneBox").classList.add("hidden");
  $("#cartBox").classList.remove("hidden");
}

$("#search").addEventListener("input", renderTiles);
$("#search").addEventListener("keydown", (e) => {
  if (e.key !== "Enter") return;
  e.preventDefault();
  const raw = $("#search").value.trim().toUpperCase().replace("STALL:", "");
  if (!raw) return;
  const hit = products.find((p) => p.code.toUpperCase() === raw);
  if (hit) {
    addItem(hit.id, 1);
    $("#search").value = "";
    renderTiles();
  } else {
    toast("No item with code " + raw, "err");
  }
});
$("#clearBtn").onclick = () => { resetBill(); toast("Bill cleared"); };
$("#newBill").onclick = () => { resetBill(); $("#search").focus(); };

$("#payBtn").onclick = async () => {
  const lines = cartLines();
  if (!lines.length) return;
  const btn = $("#payBtn");
  btn.disabled = true;
  btn.textContent = "Saving…";
  try {
    const sale = await api("/api/sales", {
      method: "POST",
      body: {
        items: lines.map((l) => ({ product_id: l.product_id, qty: l.qty })),
        note: $("#note").value,
        source: "counter",
      },
    });
    lastSeenId = Math.max(lastSeenId, sale.id);
    $("#doneTotal").textContent = money(sale.total);
    $("#doneBill").textContent = "Bill " + sale.bill_no;
    $("#print80").href = "/receipt/" + sale.id + "?fmt=80&print=1";
    $("#printA4").href = "/receipt/" + sale.id + "?fmt=a4&print=1";
    $("#pdfLink").href = "/api/sales/" + sale.id + "/pdf";
    $("#cartBox").classList.add("hidden");
    $("#doneBox").classList.remove("hidden");
    cart = {};
    renderCart();
    toast("Bill " + sale.bill_no + " saved", "ok");
    refreshStats();
    refreshSales();
  } catch (err) {
    toast(err.message, "err");
  } finally {
    btn.textContent = "Complete sale";
    btn.disabled = cartTotal() <= 0;
  }
};

async function refreshStats() {
  try {
    const s = await api("/api/stats");
    $("#statTotal").textContent = money(s.today.total);
    $("#statBills").textContent = plural(s.today.bills, "bill");
    $("#statItems").textContent = s.today.items;
    $("#statAvg").textContent = money(s.today.bills ? s.today.total / s.today.bills : 0);
    $("#statAll").textContent = money(s.alltime.total);
    $("#statAllBills").textContent = plural(s.alltime.bills, "bill");
  } catch (e) { /* keep old numbers */ }
}

function rowHtml(s) {
  const items = s.items.map((i) => i.qty + "× " + i.name).join(", ");
  const short = clip(items, 46);
  const when = s.created_text.split(", ")[1] || s.created_text;
  return `<tr>
    <td class="mono c-bill">${esc(s.bill_no)}</td>
    <td class="small nowrap c-time">${esc(when)}</td>
    <td class="small c-items">${esc(short) || "—"}</td>
    <td class="right mono c-total">${money(s.total)}</td>
    <td class="c-src"><span class="badge ${s.source === "scanner" ? "warn" : ""}">${s.source === "scanner" ? "phone" : "counter"}</span>${s.voided ? ' <span class="badge bad">void</span>' : ""}</td>
    <td class="right c-act"><a class="btn sm" href="/receipt/${s.id}?fmt=80" target="_blank" rel="noopener">Receipt</a></td>
  </tr>`;
}

async function refreshSales() {
  try {
    const rows = await api("/api/sales?limit=25&today=1");
    $("#salesBody").innerHTML = rows.length
      ? rows.map(rowHtml).join("")
      : '<tr class="empty-row"><td colspan="6">No bills yet today.</td></tr>';
  } catch (e) { /* keep the old list */ }
}

async function pollNew() {
  try {
    const rows = await api("/api/sales?limit=10&since=" + lastSeenId);
    if (!rows.length) return;
    lastSeenId = Math.max(...rows.map((r) => r.id));
    if (firstLoad) { firstLoad = false; return; }
    const fromPhone = rows.filter((r) => r.source === "scanner");
    if (fromPhone.length) {
      beep(660, 140);
      toast("New sale from phone: " + fromPhone[0].bill_no + " · " + money(fromPhone[0].total), "ok");
    }
    refreshSales();
    refreshStats();
  } catch (e) { /* ignore */ }
}

/* items edited on /admin should show up here without a manual reload */
async function refreshProducts() {
  try {
    const fresh = await api("/api/products");
    if (JSON.stringify(fresh) === JSON.stringify(products)) return;
    products = fresh;
    const live = new Set(products.map((p) => p.id));
    Object.keys(cart).forEach((id) => { if (!live.has(Number(id))) delete cart[id]; });
    renderTiles();
    renderCart();
  } catch (e) { /* keep the old list */ }
}

(async function boot() {
  try {
    products = await api("/api/products");
    renderTiles();
  } catch (e) {
    $("#tiles").innerHTML = '<p class="muted small">Could not load items.</p>';
  }
  renderCart();
  refreshStats();
  await refreshSales();
  try {
    const latest = await api("/api/sales?limit=1");
    lastSeenId = latest.length ? latest[0].id : 0;
  } catch (e) { /* ignore */ }
  firstLoad = false;
  setInterval(pollNew, 4000);
  setInterval(refreshStats, 15000);
  setInterval(refreshProducts, 30000);
  $("#search").focus();
})();
