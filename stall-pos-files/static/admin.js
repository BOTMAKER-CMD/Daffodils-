/* admin: products + review moderation */
let items = [];

mountTopbar("/admin");
loadConfig();

async function loadProducts() {
  items = await api("/api/products?all=1");
  $("#prodCount").textContent = items.filter((p) => p.active).length + " live";
  const body = $("#prodBody");
  if (!items.length) {
    body.innerHTML = '<tr><td colspan="5" class="muted small">No items yet.</td></tr>';
    return;
  }
  body.innerHTML = items
    .map(
      (p) => `<tr>
        <td class="mono small">${esc(p.code)}</td>
        <td>${esc(p.name)}</td>
        <td class="right"><input data-price="${p.id}" value="${(p.price / 100).toFixed(2)}" inputmode="decimal"
              style="width:88px;padding:4px 7px;text-align:right;font-size:13px" ${p.active ? "" : "disabled"}></td>
        <td><span class="badge ${p.active ? "ok" : ""}">${p.active ? "live" : "archived"}</span></td>
        <td class="right nowrap">
          <button class="btn sm" data-toggle="${p.id}" data-active="${p.active ? 1 : 0}">${p.active ? "Archive" : "Restore"}</button>
        </td>
      </tr>`
    )
    .join("");

  $$("[data-price]").forEach((inp) => {
    inp.onchange = async () => {
      const val = Number(inp.value);
      if (!isFinite(val) || val < 0) {
        toast("Enter a price of 0 or more", "err");
        inp.value = ((items.find((p) => p.id === Number(inp.dataset.price)) || {}).price / 100 || 0).toFixed(2);
        return;
      }
      try {
        const p = await api("/api/products/" + inp.dataset.price, { method: "PATCH", body: { price: val } });
        const row = items.find((x) => x.id === p.id);
        if (row) row.price = p.price;   // keep the list in step without a full re-render
        inp.value = (p.price / 100).toFixed(2);
        toast("Price updated to " + money(p.price), "ok");
      } catch (e) {
        toast(e.message, "err");
        loadProducts().catch(() => {});
      }
    };
  });

  $$("[data-toggle]").forEach((btn) => {
    btn.onclick = async () => {
      const active = btn.dataset.active === "1";
      btn.disabled = true;
      try {
        if (active) await api("/api/products/" + btn.dataset.toggle, { method: "DELETE" });
        else await api("/api/products/" + btn.dataset.toggle, { method: "PATCH", body: { active: true } });
        toast(active ? "Archived — it stays in old bills" : "Back on sale", "ok");
        await loadProducts();
      } catch (e) {
        toast(e.message, "err");
        btn.disabled = false;
      }
    };
  });
}

$("#addForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = $("#pName").value.trim();
  const price = Number($("#pPrice").value);
  const code = $("#pCode").value.trim();
  if (!name) return;
  if (!isFinite(price) || price < 0) { toast("Enter a valid price", "err"); return; }
  try {
    const p = await api("/api/products", {
      method: "POST",
      body: { name, price, code: code || null },
    });
    toast("Added " + p.name + " (" + p.code + ")", "ok");
    $("#addForm").reset();
    await loadProducts();
    $("#pName").focus();
  } catch (err) { toast(err.message, "err"); }
});

async function loadReviews() {
  let rows;
  try {
    rows = await api("/api/reviews/all");
  } catch (e) {
    $("#revList").innerHTML =
      '<p class="muted small">Could not load reviews. ' + esc(e.message) + "</p>";
    return;
  }
  const pending = rows.filter((r) => !r.approved).length;
  $("#revPending").textContent = pending ? pending + " waiting" : "all clear";
  const box = $("#revList");
  if (!rows.length) {
    box.innerHTML = '<p class="muted small">No reviews yet.</p>';
    return;
  }
  box.innerHTML = rows
    .slice(0, 40)
    .map(
      (r) => `<div class="review">
        <div class="head">
          <strong style="font-size:13px">${esc(r.name)}</strong>
          <span class="small" style="color:#f59e0b">${starRow(r.rating)}</span>
        </div>
        ${r.comment ? `<div class="txt" style="font-size:13.5px">${esc(r.comment)}</div>` : ""}
        <div class="row" style="margin-top:6px;gap:6px">
          <span class="tiny muted">${esc(r.when)}</span>
          <span class="badge ${r.approved ? "ok" : "warn"}" style="margin-left:auto">${r.approved ? "shown" : "hidden"}</span>
          ${r.approved ? "" : `<button class="btn sm" data-approve="${r.id}">Approve</button>`}
          <button class="btn sm danger" data-del="${r.id}">Delete</button>
        </div>
      </div>`
    )
    .join("");

  $$("[data-approve]").forEach((b) => {
    b.onclick = async () => {
      b.disabled = true;
      try {
        await api("/api/reviews/" + b.dataset.approve + "/approve", { method: "POST" });
        toast("Review published", "ok");
      } catch (e) {
        toast(e.message, "err");
      }
      await loadReviews();
    };
  });
  $$("[data-del]").forEach((b) => {
    b.onclick = async () => {
      if (!confirm("Delete this review for good?")) return;
      b.disabled = true;
      try {
        await api("/api/reviews/" + b.dataset.del, { method: "DELETE" });
        toast("Review deleted");
      } catch (e) {
        toast(e.message, "err");
      }
      await loadReviews();
    };
  });
}

loadProducts().catch((e) => {
  $("#prodBody").innerHTML = '<tr><td colspan="5" class="muted small">Could not load items. ' + esc(e.message) + "</td></tr>";
});
loadReviews();
/* a customer can post while you are looking at this page */
setInterval(() => loadReviews(), 30000);
