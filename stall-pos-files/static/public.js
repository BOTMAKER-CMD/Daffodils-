/* public stall page: menu + reviews */
let rating = 5;

function paintStars() {
  $$("#stars button").forEach((b) => b.classList.toggle("on", Number(b.dataset.v) <= rating));
}

$$("#stars button").forEach((b) => {
  b.onclick = () => { rating = Number(b.dataset.v); paintStars(); };
});
paintStars();

async function loadMenu() {
  try {
    const items = await api("/api/products");
    const box = $("#menu");
    if (!items.length) {
      box.innerHTML = '<p class="muted small">Menu coming up shortly.</p>';
      $("#menuCount").textContent = "";
      return;
    }
    box.innerHTML = items.map((p) => `
      <div class="menu-item">
        <div class="nm">${esc(p.name)}</div>
        <div class="pr">${money(p.price)}</div>
      </div>`).join("");
    $("#menuCount").textContent = items.length + " items";
  } catch (e) {
    $("#menu").innerHTML = '<p class="muted small">Could not load the menu.</p>';
  }
}

async function loadReviews() {
  try {
    const data = await api("/api/reviews");
    $("#avg").textContent = data.count ? data.average.toFixed(1) : "–";
    $("#avgStars").innerHTML = data.count
      ? '<span style="color:#f59e0b">' + starRow(Math.round(data.average)) + "</span>"
      : "";
    $("#revCount").textContent = data.count
      ? data.count + (data.count === 1 ? " review" : " reviews")
      : "no reviews yet";
    const box = $("#reviews");
    if (!data.items.length) {
      box.innerHTML = '<p class="muted small">Be the first to leave one.</p>';
      return;
    }
    box.innerHTML = data.items.map((r) => `
      <div class="review">
        <div class="head">
          <strong style="font-size:13.5px">${esc(r.name)}</strong>
          <span class="small" style="color:#f59e0b">${starRow(r.rating)}</span>
        </div>
        ${r.comment ? `<div class="txt">${esc(r.comment)}</div>` : ""}
        <div class="tiny muted" style="margin-top:4px">${esc(r.when)}</div>
      </div>`).join("");
  } catch (e) {
    $("#reviews").innerHTML = '<p class="muted small">Could not load reviews.</p>';
  }
}

$("#reviewForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("#submitReview");
  if (btn.disabled) return;
  btn.disabled = true;
  btn.textContent = "Sending…";
  try {
    const res = await api("/api/reviews", {
      method: "POST",
      body: { name: $("#rName").value, rating, comment: $("#rComment").value },
    });
    toast(res.message || "Thanks!", "ok");
    $("#rName").value = "";
    $("#rComment").value = "";
    rating = 5;
    paintStars();
    btn.textContent = "Thanks! It appears once the stall approves it";
    setTimeout(() => {
      btn.textContent = "Post review";
      btn.disabled = false;
    }, 4500);
    return;
  } catch (err) {
    toast(err.message, "err");
    btn.textContent = "Post review";
    btn.disabled = false;
  }
});

loadConfig();
loadMenu();
loadReviews();
setInterval(loadReviews, 20000);
