/* printable receipt, 80mm or A4 */
const params = new URLSearchParams(location.search);
const saleId = Number(location.pathname.split("/").pop());
let fmt = params.get("fmt") === "a4" ? "a4" : "80";
let sale = null;
let cfg = null;

function applyPageSize() {
  document.querySelectorAll("style[data-page]").forEach((s) => s.remove());
  const st = document.createElement("style");
  st.setAttribute("data-page", "1");
  st.textContent =
    fmt === "a4"
      ? "@page { size: A4; margin: 14mm; }"
      : "@page { size: 80mm auto; margin: 3mm; }";
  document.head.appendChild(st);
}

function render() {
  const paper = $("#paper");
  paper.className = "paper " + (fmt === "a4" ? "wa4" : "w80");
  const s = sale;
  const rows = s.items
    .map(
      (i) => `<div class="r-item">
        <span>${esc(i.name)}</span>
        <span class="q">×${i.qty}</span>
        <span class="a">${i.line_text}</span>
      </div>`
    )
    .join("");

  paper.innerHTML = `
    <div class="r-head">
      <div class="nm">${esc(cfg.stall_name)}</div>
      ${cfg.house_name ? `<div>${esc(cfg.house_name)}</div>` : ""}
      <div class="tiny">${esc(cfg.event || "")}</div>
    </div>
    <div class="r-line"><span>Bill</span><span>${esc(s.bill_no)}</span></div>
    <div class="r-line"><span>Time</span><span>${esc(s.created_text)}</span></div>
    <hr>
    ${rows}
    <hr>
    <div class="r-total"><span>TOTAL</span><span>${money(s.total)}</span></div>
    ${s.note ? `<div class="tiny" style="margin-top:6px">Note: ${esc(s.note)}</div>` : ""}
    ${s.voided ? '<div class="void">VOID — not counted</div>' : ""}
    <div class="r-foot">
      Thank you!
      <img class="r-qr" src="/api/qr/x.svg?data=${encodeURIComponent(cfg.review_url)}" alt="review QR">
      <div class="tiny">Scan to rate us<br>${esc(cfg.review_url)}</div>
    </div>`;

  $("#pdfBtn").href = "/api/sales/" + s.id + "/pdf";
  $("#a4Btn").href = "/receipt/" + s.id + "?fmt=" + (fmt === "a4" ? "80" : "a4");
  $("#a4Btn").textContent = fmt === "a4" ? "80mm version" : "A4 version";
  $("#voidBtn").textContent = s.voided ? "Un-void bill" : "Void bill";
  document.title = "Receipt " + s.bill_no;
}

$("#printBtn").onclick = () => window.print();

$("#voidBtn").onclick = async () => {
  if (!sale) return;
  const verb = sale.voided ? "unvoid" : "void";
  const question = sale.voided
    ? "Put bill " + sale.bill_no + " back into the totals?"
    : "Void bill " + sale.bill_no + "? It stays on record but stops counting.";
  if (!confirm(question)) return;
  try {
    await api("/api/sales/" + sale.id + "/" + verb, { method: "POST" });
    toast(sale.voided ? "Bill restored" : "Bill voided");
    sale = await api("/api/sales/" + sale.id);
    render();
  } catch (e) { toast(e.message, "err"); }
};

(async function boot() {
  if (!saleId || !isFinite(saleId)) {
    $("#paper").innerHTML = '<p class="center">That is not a bill number. <a href="/counter">Back to the counter</a>.</p>';
    $(".receipt-actions").style.display = "none";
    return;
  }
  try {
    cfg = await api("/api/config");
    $$("[data-version]").forEach((el) => (el.textContent = "v" + cfg.version));
    sale = await api("/api/sales/" + saleId);
    applyPageSize();
    render();
    if (params.get("print") === "1") {
      await new Promise((r) => setTimeout(r, 350));
      window.print();
    }
  } catch (e) {
    $("#paper").innerHTML =
      '<p class="center">Could not load this bill. ' + esc(e.message) +
      ' <a href="/counter">Back to the counter</a>.</p>';
    $(".receipt-actions").style.display = "none";
  }
})();
