/* PlyPilot dealer console. Vanilla JS, hash routes, talks to the FastAPI backend. */
"use strict";

// ------------------------------------------------------------------ helpers
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const INR = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const INR2 = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const money = (v, exact) => (exact ? INR2 : INR).format(v || 0);
const qtyFmt = q => (q == null ? "—" : Number(q) % 1 ? Number(q).toFixed(1) : String(Number(q)));
const when = iso => {
  if (!iso) return "";
  const d = new Date(iso), now = new Date();
  const t = d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
  if (d.toDateString() === now.toDateString()) return `Today, ${t}`;
  return `${d.toLocaleDateString("en-IN", { day: "numeric", month: "short" })}, ${t}`;
};

const P = {
  home: '<path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
  orders: '<rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="M9 12h6M9 16h4"/>',
  catalogue: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5z"/><path d="M4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5"/>',
  inventory: '<path d="M21 8 12 3 3 8v8l9 5 9-5z"/><path d="m3 8 9 5 9-5M12 13v8"/>',
  settings: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
  msg: '<path d="M21 11.5a8.4 8.4 0 0 1-9 8.4 8.8 8.8 0 0 1-4-1L3 20l1.2-4.2A8.4 8.4 0 0 1 12 3a8.4 8.4 0 0 1 9 8.5z"/>',
  mic: '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 17v5"/>',
  image: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-5-5L5 21"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M9 13h6M9 17h4"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  send: '<path d="m22 2-7 20-4-9-9-4z"/><path d="M22 2 11 13"/>',
  left: '<path d="m15 18-6-6 6-6"/>',
  right: '<path d="m9 18 6-6-6-6"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
  save: '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><path d="M17 21v-8H7v8M7 3v5h8"/>',
  undo: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>',
  clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  scissors: '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.1 15.9M14.5 14.5 20 20M8.1 8.1 12 12"/>',
  sheets: '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 12 10 5 10-5"/><path d="m2 17 10 5 10-5"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
};
const icon = (n, cls = "i") => `<svg class="${cls}" viewBox="0 0 24 24">${P[n] || ""}</svg>`;

async function api(path, opts = {}) {
  const o = { ...opts };
  o.headers = { "X-PlyPilot": "1", ...(o.headers || {}) };
  if (o.json !== undefined) { o.body = JSON.stringify(o.json); o.headers["Content-Type"] = "application/json"; delete o.json; }
  let res;
  for (let attempt = 0; ; attempt++) {  // a busy database answers 503: wait a moment and try again
    res = await fetch(path, o);
    if (res.status !== 503 || attempt >= 2 || o.body instanceof FormData) break;
    await new Promise(ok => setTimeout(ok, 1500 * (attempt + 1)));
  }
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && !path.startsWith("/api/auth/")) { showAuth(); throw new Error("Signed out"); }
  if (!res.ok) throw new Error(data.detail ? (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail)) : res.statusText);
  return data;
}

function toast(text) {
  $$(".toast").forEach(t => t.remove());
  const t = document.createElement("div");
  t.className = "toast"; t.innerHTML = `${icon("check")}<span>${esc(text)}</span>`;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 3200);
}

function openModal(html, { drawer = false, wide = false } = {}) {
  const layer = $("#layer");
  layer.innerHTML = `<div class="scrim">${drawer ? "" : `<div class="modal" style="${wide ? "width:680px" : ""}">${html}</div>`}</div>${drawer ? `<aside class="drawer">${html}</aside>` : ""}`;
  const scrim = $(".scrim", layer);
  scrim.addEventListener("mousedown", e => { if (e.target === scrim) closeModal(); });
  $$("[data-close]", layer).forEach(b => b.onclick = closeModal);
  return drawer ? $(".drawer", layer) : $(".modal", layer);
}
function closeModal() { $("#layer").innerHTML = ""; }
document.addEventListener("keydown", e => { if (e.key === "Escape") closeModal(); });

const ST = { pending: ["Pending", "amber"], draft: ["Draft", "grey"], approved: ["Approved", "green"], on_hold: ["On hold", "red"],
  awaiting_customer: ["Awaiting reply", "orange"] };
const pill = s => { const [t, c] = ST[s] || [s, "grey"]; return `<span class="pill ${c}">${t}</span>`; };
const SRC = { whatsapp_text: ["WhatsApp message", "msg"], voice_note: ["Voice note", "mic"], photo: ["Image", "image"], pdf: ["PDF", "file"] };
const srcTag = s => { const [t, i] = SRC[s] || [s, "file"]; return `<span class="tag">${icon(i)}${t}</span>`; };
const LANG = { en: "English", "hi-Latn": "Hinglish", hi: "Hindi", mr: "Marathi", other: "Other" };

// ------------------------------------------------------------------ state
let META = null, CAT = [], BY = {}, ME = null;
const isOwner = () => ME && ME.role === "owner";
async function loadCatalogue() { CAT = await api("/api/catalogue"); BY = Object.fromEntries(CAT.map(p => [p.sku, p])); }
const customer = id => META.customers.find(c => c.id === id);

// ------------------------------------------------------------------ shell
const NAV = [["home", "Home"], ["orders", "Orders"], ["catalogue", "Catalogue"], ["inventory", "Inventory"], ["settings", "Settings"]];
function drawNav(active, pendingCount = 0) {
  $("#nav").innerHTML = NAV.filter(([k]) => k !== "settings" || isOwner()).map(([k, t]) => `<a href="#/${k}" class="${k === active ? "active" : ""}">${icon(k)}<span>${t}</span>${
    k === "orders" && pendingCount ? `<em class="count">${pendingCount}</em>` : ""}</a>`).join("");
}
async function refreshBadges(active) {
  let orders = [];
  try { orders = await api("/api/orders"); } catch { /* offline */ }
  const open = orders.filter(o => ["pending", "on_hold", "draft"].includes(o.status));
  drawNav(active, orders.filter(o => o.status === "pending").length);
  const n = $("#bell-n"); n.hidden = !open.length; n.textContent = open.length;
  $("#notes").innerHTML = `<h4>Needs your attention</h4>${open.length ? open.slice(0, 6).map(o => `
    <div class="dd-item" data-go="${o.id}"><div style="flex:1"><b>${esc(o.customer.name || "Unknown customer")}</b>
    <small>${o.id} · ${when(o.created_at)}</small></div>${pill(o.status)}</div>`).join("") : `<div class="empty small">You're all caught up.</div>`}`;
  $$("#notes [data-go]").forEach(el => el.onclick = () => { $("#notes").classList.remove("open"); location.hash = `#/orders/${el.dataset.go}`; });
}
$("#bell").onclick = e => { e.stopPropagation(); $("#notes").classList.toggle("open"); };
document.addEventListener("click", e => { if (!e.target.closest("#notes")) $("#notes").classList.remove("open"); });
$("#store").onclick = () => { if (isOwner()) location.hash = "#/settings"; };
$("#logo-mark").innerHTML = icon("sheets");

// ------------------------------------------------------------------ router
async function route() {
  closeModal();
  const parts = location.hash.replace(/^#\/?/, "").split("/");
  const p = parts[0] || "home", sub = parts[1];
  refreshBadges(p);
  const view = $("#view");
  view.innerHTML = `<div class="page"><div class="empty">Loading…</div></div>`;
  window.scrollTo(0, 0);
  try {
    if (p === "orders" && sub) await renderReview(sub);
    else if (p === "orders") await renderOrders();
    else if (p === "catalogue") await renderCatalogue();
    else if (p === "inventory") await renderInventory();
    else if (p === "settings" && isOwner()) await renderSettings();
    else await renderHome();
  } catch (e) {
    view.innerHTML = `<div class="page"><div class="card empty">${icon("alert")}<div>${esc(e.message)}</div></div></div>`;
  }
}
window.addEventListener("hashchange", route);

// ================================================================== HOME
let SHARE_SENDER = "";
async function renderHome() {
  const [orders, inv] = await Promise.all([api("/api/orders"), api("/api/inventory")]);
  const low = inv.filter(p => p.stock_status === "low"), out = inv.filter(p => p.stock_status === "out");
  const reserved = inv.filter(p => p.reserved > 0).length;
  $("#view").innerHTML = `<div class="page">
    <div class="page-head hello"><div><h1>Welcome back!</h1><p>Your order assistant is ready.</p></div><div class="sp"></div>
      <a class="btn" href="#/orders">${icon("orders")}All orders</a></div>
    <div class="card share"><div class="drop" id="drop">
      <h2>Share an Order</h2>
      <p class="muted" style="margin:0">Forward what the customer sent. PlyPilot reads it, matches your catalogue and prepares a quote for you to check.</p>
      <div class="formats">
        ${[["text", "msg", "WhatsApp message", "Paste the text"], ["audio", "mic", "Voice note", "Hindi, Hinglish, English"],
           ["image", "image", "Image", "Chit, cut list, photo"], ["pdf", "file", "PDF", "Purchase order"]].map(([k, i, t, s]) =>
          `<div class="fmt" data-k="${k}"><div class="ic">${icon(i)}</div><b>${t}</b><small>${s}</small></div>`).join("")}
      </div>
      <div class="compose" id="compose">
        <textarea class="input" id="msg" rows="4" placeholder="Paste the WhatsApp message, e.g. “Bhaiya 18mm commercial 10 sheet aur 20 soft close kabza bhej do”"></textarea>
      </div>
      <div class="row" style="justify-content:center;margin-top:14px;flex-wrap:wrap">
        <label class="small muted" for="sender">From</label>
        <select class="select" id="sender" style="width:250px"><option value="">Detect from message</option>
          ${META.customers.map(c => `<option value="${c.id}" ${c.id === SHARE_SENDER ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select>
        <button class="btn primary lg" id="browse">${icon("upload")}Browse Files</button>
        <button class="btn primary lg" id="readText" hidden>${icon("right")}Read order</button>
      </div>
      <p class="tiny muted" style="margin:10px 0 0">or drop a file here · JPG, PNG, PDF, M4A, MP3, OGG, WAV, TXT</p>
      <input type="file" id="file" hidden accept=".jpg,.jpeg,.png,.webp,.pdf,.m4a,.mp3,.ogg,.opus,.wav,.aac,.txt">
      ${META.cases.length && META.storage.backend !== "postgres" ? `<div class="samples"><span class="small muted">Try a sample:</span>${META.cases.map((c, i) =>
        `<button class="chip" data-demo="${i}">${icon({ photo: "image", voice: "mic", pdf: "file", text: "msg" }[c.format] || "file")}${esc(sampleName(c))}</button>`).join("")}</div>` : ""}
    </div></div>

    <div class="home-grid">
      <div class="card"><div class="card-h"><h3>Recent orders</h3><div class="sp"></div><a class="small" href="#/orders">View all</a></div>
        ${orders.length ? `<table class="table"><thead><tr><th>Order</th><th>Customer</th><th>Received</th><th class="num">Amount</th><th>Status</th></tr></thead><tbody>
        ${orders.slice(0, 6).map(o => `<tr class="click" data-go="${o.id}"><td class="mono">${o.id}</td>
          <td class="name"><b>${esc(o.customer.name || "Unknown customer")}</b><small>${(SRC[o.source] || [o.source])[0]}</small></td>
          <td class="muted small">${when(o.created_at)}</td><td class="num">${o.total ? money(o.total) : "—"}</td><td>${pill(o.status)}</td></tr>`).join("")}
        </tbody></table>` : `<div class="empty">${icon("orders")}<div>No orders yet. Share one above to get started.</div></div>`}
      </div>
      <div class="card"><div class="card-h"><h3>Inventory overview</h3><div class="sp"></div><a class="small" href="#/inventory">Open</a></div>
        <div class="card-b">
          <div class="inv-stat"><span class="muted">Products</span><b>${inv.length}</b></div>
          <div class="inv-stat"><span class="muted">Low stock</span><b style="color:${low.length ? "var(--amber)" : ""}">${low.length}</b></div>
          <div class="inv-stat"><span class="muted">Out of stock</span><b style="color:${out.length ? "var(--red)" : ""}">${out.length}</b></div>
          <div class="inv-stat"><span class="muted">Reserved by approved quotes</span><b>${reserved}</b></div>
          ${[...out, ...low].slice(0, 3).map(p => `<div class="row small" style="margin-top:10px">${icon("alert")}<span style="flex:1">${esc(p.name)}</span>
            <span class="${p.stock_status === "out" ? "pill red" : "pill amber"}">${qtyFmt(p.available)} ${esc(p.unit)}</span></div>`).join("")}
        </div></div>
    </div></div>`;

  $$("[data-go]").forEach(el => el.onclick = () => location.hash = `#/orders/${el.dataset.go}`);
  const file = $("#file"), drop = $("#drop");
  $("#sender").onchange = e => SHARE_SENDER = e.target.value;
  const accept = { audio: ".m4a,.mp3,.ogg,.opus,.wav,.aac", image: ".jpg,.jpeg,.png,.webp", pdf: ".pdf" };
  $$(".fmt").forEach(el => el.onclick = () => {
    $$(".fmt").forEach(x => x.classList.toggle("on", x === el));
    const isText = el.dataset.k === "text";
    $("#compose").classList.toggle("open", isText);
    $("#readText").hidden = !isText; $("#browse").hidden = isText;
    if (isText) { $("#msg").focus(); return; }
    file.accept = accept[el.dataset.k]; file.click();
  });
  $("#browse").onclick = () => { file.accept = ".jpg,.jpeg,.png,.webp,.pdf,.m4a,.mp3,.ogg,.opus,.wav,.aac,.txt"; file.click(); };
  file.onchange = () => file.files[0] && startProcessing({ file: file.files[0] });
  $("#readText").onclick = () => { const t = $("#msg").value.trim(); if (t) startProcessing({ text: t }); else $("#msg").focus(); };
  ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", e => e.dataTransfer.files[0] && startProcessing({ file: e.dataTransfer.files[0] }));
  $$("[data-demo]").forEach(b => b.onclick = () => startProcessing({ demo: +b.dataset.demo }));
}
function sampleName(c) {
  const who = (customer(c.customer_id) || {}).name?.split(" (")[0] || "";
  return { photo: "Cut-list photo", voice: "Hindi voice note", pdf: "Purchase order PDF", text: "WhatsApp" }[c.format] + (who ? ` · ${who.split(" ")[0]}` : "");
}

// ------------------------------------------------------------------ processing
async function startProcessing({ file, text, demo }) {
  let kind = "text", label = "WhatsApp message";
  if (file) {
    const ext = file.name.split(".").pop().toLowerCase();
    kind = /jpe?g|png|webp/.test(ext) ? "image" : ext === "pdf" ? "pdf" : ext === "txt" ? "text" : "audio";
    label = file.name;
  } else if (demo !== undefined) {
    const c = META.cases[demo];
    kind = { photo: "image", voice: "audio", pdf: "pdf", text: "text" }[c.format]; label = c.file;
  }
  const first = { text: "Reading the message", image: "Reading the handwriting", audio: "Listening to the voice note", pdf: "Reading the PDF" }[kind];
  const steps = [first, "Understanding the order", "Matching your catalogue", "Checking stock & credit", "Preparing the quote"];
  $("#view").innerHTML = `<div class="page"><div class="card proc">
    <span class="file">${icon({ text: "msg", image: "image", audio: "mic", pdf: "file" }[kind])}${esc(label)}</span>
    <h2>Reading your order</h2><p class="muted" style="margin:0">Usually under a minute. You can leave this page; the order will be in Orders.</p>
    <div class="steps">${steps.map((s, i) => `<div class="step" data-i="${i}"><span class="b"></span>${s}</div>`).join("")}</div>
    <div class="bar"><i></i></div></div></div>`;
  let at = 0;
  const paint = () => {
    $$(".step").forEach((el, i) => { el.classList.toggle("done", i < at); el.classList.toggle("on", i === at); });
    $(".bar i").style.width = `${Math.min(100, (at / steps.length) * 100 + 8)}%`;
  };
  paint();
  const timer = setInterval(() => { if (at < steps.length - 1) { at++; paint(); } }, 1100);
  try {
    let r;
    if (demo !== undefined) r = await api(`/api/demo/${demo}`, { method: "POST" });
    else {
      const fd = new FormData();
      if (file) fd.append("file", file); else fd.append("text", text);
      if (SHARE_SENDER) fd.append("customer_id", SHARE_SENDER);
      r = await api("/api/orders", { method: "POST", body: fd });
    }
    clearInterval(timer); at = steps.length; paint(); $(".bar i").style.width = "100%";
    setTimeout(() => location.hash = `#/orders/${r.id}`, 450);
  } catch (e) {
    clearInterval(timer);
    $(".proc").innerHTML = `<div class="ic" style="color:var(--red)">${icon("alert")}</div><h2>Couldn't read this order</h2>
      <p class="muted">${esc(e.message)}</p><a class="btn" href="#/home">${icon("left")}Back to Home</a>`;
  }
}

// ================================================================== ORDER REVIEW
let CUR = null;
async function renderReview(id) {
  CUR = await api(`/api/orders/${id}`);
  drawReview();
}

function mediaUrl(inp) {
  if (!inp.path) return null;
  const base = inp.path.split("/").pop();
  if (inp.path.includes("/demo/cases/")) return `/cases/${encodeURIComponent(base)}`;
  if (inp.path.includes("/uploads/")) return `/uploads/${encodeURIComponent(base)}`;
  return null;
}

function plyThicknesses(line) {
  const p = BY[line.sku] || (line.match.candidates || []).map(c => BY[c.sku]).find(Boolean);
  if (!p || p.category !== "ply") return [];
  return [...new Set(CAT.filter(q => q.category === "ply" && q.brand === p.brand && q.grade === p.grade && q.size === p.size).map(q => q.thickness_mm))].sort((a, b) => a - b);
}

function confCell(l) {
  if (l.status === "removed") return `<span class="small muted">Removed</span>`;
  if (!l.sku) {
    const nf = l.match.status === "not_found";
    return `<div class="conf"><div class="m"><i style="width:${nf ? 8 : 30}%;background:${nf ? "var(--red)" : "var(--amber)"}"></i></div><span style="color:${nf ? "var(--red)" : "var(--amber)"}">${nf ? "None" : "Unsure"}</span></div>`;
  }
  const c = l.match.confidence ?? 0, pct = Math.round(c * 100);
  const col = c >= 0.85 ? "var(--green)" : c >= 0.6 ? "var(--amber)" : "var(--red)";
  const dealer = (l.match.reasons || []).some(r => /set by dealer|added by dealer/.test(r));
  return `<div class="conf" title="${dealer ? "Chosen by you" : "How sure PlyPilot is about this match"}"><div class="m"><i style="width:${pct}%;background:${col}"></i></div><span style="color:${col}">${pct}%</span></div>
    ${dealer ? `<div class="tiny muted" style="margin-top:3px">Chosen by you</div>` : ""}`;
}

function optionBtn(sku, extra = "") {
  const p = BY[sku]; if (!p) return "";
  return `<button class="opt" data-pick="${sku}">${esc(p.name)}<small>${money(p.rate)}/${esc(p.unit)} · ${qtyFmt(p.stock)} in stock${extra}</small></button>`;
}

function lineRow(l, i, locked) {
  const p = BY[l.sku];
  const cls = l.status === "removed" ? "off" : l.status === "not_found" ? "bad" : (l.status === "needs_clarification" || l.status === "stock_short" || l.status === "needs_qty") ? "warn" : "";
  const fromCut = /cut-list|bom|packing|hinge rule|edge band|drawer|shutter/i.test(l.source || "") && l.source !== "customer";
  const said = l.source === "dealer" ? `<small>Added by you</small>` :
    `<small>${fromCut ? `${icon("scissors", "i")} From cut list · ` : "Customer wrote: "}“${esc(l.raw_text)}”</small>`;
  let product = p ? `<b>${esc(p.name)}</b>${said}` : `<b style="color:${l.status === "not_found" ? "var(--red)" : "var(--amber)"}">${l.status === "not_found" ? "Not in catalogue" : "Needs a choice"}</b>${said}`;
  if (!locked && l.status !== "removed") product += `<div style="margin-top:4px"><button class="link small" data-change="${i}">${p ? "Change product" : "Choose product…"}</button></div>`;

  let extra = "";
  if (l.status === "needs_clarification") {
    const opts = (l.match.candidates || []).filter(c => c.sku).slice(0, 4);
    extra += `<div class="alts"><p>${icon("alert", "i")} More than one product fits. Pick the right one, or ask the customer.</p>
      <div class="opts">${opts.map(c => optionBtn(c.sku)).join("") || `<button class="opt" data-change="${i}">Browse catalogue…</button>`}</div></div>`;
  } else if (l.status === "not_found") {
    const opts = (l.match.candidates || []).filter(c => c.sku).slice(0, 3);
    extra += `<div class="alts red"><p>Not something you stock. Offer an alternative or leave it out.</p>
      <div class="opts">${opts.map(c => optionBtn(c.sku)).join("")}<button class="opt" data-remove="${i}">Leave it out</button></div></div>`;
  } else if (l.status === "stock_short") {
    const subs = l.stock.substitutes || [];
    extra += `<div class="alts"><p>${icon("alert", "i")} Low stock: ${esc(l.stock.reason)}.${subs.length ? " Same spec from another brand:" : ""}</p>
      ${subs.length ? `<div class="opts">${subs.map(s => optionBtn(s.sku)).join("")}</div>` : ""}</div>`;
  } else if (l.status === "needs_qty") {
    extra += `<div class="alts"><p>${icon("alert", "i")} Quantity not given. Enter it, or ask the customer.</p></div>`;
  }
  const why = [...(l.match.reasons || []), ...(l.match.assumptions || [])];
  if (why.length) extra += `<details class="why"><summary>Why this match ›</summary><ul>${why.map(w => `<li>${esc(w)}</li>`).join("")}</ul></details>`;

  let thick = "—";
  const isPly = l.kind === "ply";
  if (isPly) {
    const ts = plyThicknesses(l), cur = p ? p.thickness_mm : l.material?.thickness_mm;
    thick = ts.length && !locked && l.status !== "removed"
      ? `<select class="select sm" data-thk="${i}">${cur ? "" : `<option value="">—</option>`}${ts.map(t => `<option ${t === cur ? "selected" : ""} value="${t}">${t} mm</option>`).join("")}</select>`
      : cur ? `${cur} mm` : "—";
  } else if (p && p.thickness_mm) thick = `${p.thickness_mm} mm`;
  const size = p ? (isPly ? p.size.replace("x", " × ") + " ft" : p.display_dims) : (isPly ? (l.material?.size || "8x4").replace("x", " × ") + " ft" : "—");
  const qty = locked || l.status === "removed" ? `${qtyFmt(l.qty)}` :
    `<div class="qty"><button data-step="${i}" data-d="-1">−</button><input data-qty="${i}" value="${l.qty ?? ""}" inputmode="decimal"><button data-step="${i}" data-d="1">+</button></div>`;
  const unit = p ? p.unit : l.unit || "";
  const rm = locked ? "" : l.status === "removed"
    ? `<button class="btn ghost sm" data-restore="${i}" title="Put back">${icon("undo")}</button>`
    : `<button class="btn ghost sm" data-remove="${i}" title="Remove item">${icon("x")}</button>`;
  return `<tr class="${cls}${extra ? " has-sub" : ""}" data-row="${i}"><td class="prod">${product}</td><td>${thick}</td><td class="small">${esc(size)}</td>
    <td>${qty}<div class="tiny muted" style="margin-top:3px;text-align:center">${esc(unit)}</div></td><td>${confCell(l)}</td><td>${rm}</td></tr>
    ${extra ? `<tr class="${cls} sub" data-row="${i}"><td colspan="6">${extra}</td></tr>` : ""}`;
}

function sheetSvg(pk, sh) {
  const [L, W] = pk.sheet_size_mm, s = 0.11;
  const rects = sh.placements.map(p => {
    const fs = Math.min(10, Math.max(6.5, Math.min(p.length, p.width) * s / 3.2));
    const cx = (p.x + p.length / 2) * s, cy = (p.y + p.width / 2) * s, vertical = p.width > p.length * 1.3;
    return `<g><title>${esc(p.label)} ${p.length}×${p.width} mm${p.rotated ? " (rotated)" : ""}</title>
      <rect x="${p.x * s}" y="${p.y * s}" width="${p.length * s}" height="${p.width * s}" fill="#FFFDF9" stroke="#B98A5A" stroke-width=".8"/>
      <text x="${cx}" y="${cy}" font-size="${fs}" text-anchor="middle" dominant-baseline="middle" fill="#5B3A1C"${vertical ? ` transform="rotate(-90 ${cx} ${cy})"` : ""}>${esc(p.label)}</text></g>`;
  }).join("");
  return `<div class="sheet"><svg width="${L * s}" height="${W * s}" viewBox="0 0 ${L * s} ${W * s}">${rects}</svg>
    <div class="small">Sheet ${sh.index} · ${sh.utilisation_pct}% used</div></div>`;
}

function cutCard(r, locked) {
  if (!r.bom || !r.interpretation.cut_lists?.length) return "";
  const groups = r.interpretation.cut_lists.map((g, gi) => {
    const pk = r.bom.packing[gi];
    return `<div style="margin-bottom:18px">
      <div class="row" style="margin-bottom:8px"><b>${esc(pk ? pk.description : "")}</b><span class="sp" style="flex:1"></span>
        ${pk ? `<span class="small muted">${pk.pieces_total} panels → <b style="color:var(--text)">${pk.sheet_count} sheet${pk.sheet_count > 1 ? "s" : ""}</b> · ${pk.utilisation_pct}% used</span>` : ""}</div>
      <table class="table pieces"><thead><tr><th>Panel</th><th class="num">Length (mm)</th><th class="num">Width (mm)</th><th class="num">Qty</th></tr></thead><tbody>
      ${g.pieces.map((pc, pi) => `<tr><td>${esc(pc.label)}</td>${["length_mm", "width_mm", "qty"].map(k =>
        `<td class="num">${locked ? pc[k] : `<input data-piece="${gi}:${pi}:${k}" value="${pc[k]}" inputmode="numeric">`}</td>`).join("")}</tr>`).join("")}
      </tbody></table>
      ${pk ? `<div class="sheets" style="margin-top:12px">${pk.sheets.map(sh => sheetSvg(pk, sh)).join("")}</div>` : ""}</div>`;
  }).join("");
  return `<div class="card"><div class="card-h">${icon("scissors")}<h3>Cut list & sheet plan</h3><div class="sp"></div>
    <span class="small muted">Edit a size and the sheets, hardware and quote update</span></div>
    <div class="card-b">${groups}<ul class="working">${r.bom.working.map(w => `<li>${esc(w)}</li>`).join("")}</ul></div></div>`;
}

// What the Superlinked Inference Engine did for this order, from the pipeline's trace.
const SIE_STAGES = { ocr: "Read the photo", transcribe: "Transcribe voice note", pdf: "Parse PDF order", ner: "Pull out sizes & quantities",
  embed: "Search catalogue & aliases", rerank: "Score matches (confidence)", translate: "Translate reply for checking", classify: "Safety-check reply" };
function sieCard(r) {
  const steps = (r.trace || []).filter(t => SIE_STAGES[t.stage] && t.model);
  if (!steps.length) return "";
  const by = {};
  for (const t of steps) { const k = t.stage + "|" + t.model; (by[k] ||= { ...t, calls: 0, ms: 0 }).calls++; by[k].ms += t.ms || 0; }
  const live = steps.some(t => t.mode === "sie");
  const rows = Object.values(by).map(t => `<div class="check"><span class="ico ${t.mode === "sie" ? "ok" : "warn"}">${icon(t.mode === "sie" ? "check" : "alert")}</span>
    <div style="flex:1"><b>${SIE_STAGES[t.stage]}</b><span><code>${esc(t.model)}</code> · ${t.calls} call${t.calls > 1 ? "s" : ""} · ${Math.round(t.ms)} ms</span></div></div>`).join("");
  return `<div class="card"><div class="card-h">${icon("shield")}<h3>Models used</h3><div class="sp"></div>
    <span class="pill ${live ? "green" : "amber"}">${live ? "Superlinked SIE" : "Offline stand-ins"}</span></div>
    <div class="card-b" style="padding-top:6px;padding-bottom:6px">${rows}</div></div>`;
}

function checksCard(r) {
  const live = r.lines.filter(l => l.status !== "removed");
  const open = live.filter(l => !l.sku).length;
  const short = live.filter(l => l.status === "stock_short");
  const row = (state, title, text, extra = "") => `<div class="check"><span class="ico ${state}">${icon(state === "ok" ? "check" : state === "warn" ? "alert" : "x")}</span>
    <div style="flex:1"><b>${title}</b><span>${text}</span>${extra}</div></div>`;
  let html = row(open ? "warn" : "ok", "Catalogue match", open ? `${open} item${open > 1 ? "s" : ""} need${open > 1 ? "" : "s"} a choice` : `All ${live.length} items matched`);
  html += row(short.length ? "warn" : open && !live.some(l => l.stock) ? "warn" : "ok", "Stock",
    short.length ? short.map(l => esc(BY[l.sku]?.name.split(" ").slice(0, 3).join(" ") + ": " + l.stock.reason)).join("<br>") : live.some(l => l.stock) ? "Everything quoted is available" : "Checked once items are matched");
  const c = r.credit, cu = customer(r.customer.id);
  if (c && cu) {
    const lim = cu.credit_limit || 1, o = Math.min(100, cu.outstanding / lim * 100), add = Math.min(100 - o, (r.quote.grand_total || 0) / lim * 100);
    const meter = cu.credit_limit ? `<div class="meter"><i style="width:${o}%;background:#8C8D90"></i><i class="add" style="left:${o}%;width:${add}%;background:${c.status === "hold" ? "var(--red)" : "var(--accent)"}"></i></div>
      <div class="tiny muted" style="margin-top:4px;display:flex;justify-content:space-between"><span>Outstanding ${money(cu.outstanding)} + this order</span><span>Limit ${money(cu.credit_limit)}</span></div>` : "";
    html += row(c.status === "hold" ? "bad" : c.status === "advance" ? "warn" : "ok",
      c.status === "hold" ? "Credit rule: on hold" : c.status === "advance" ? "Advance payment" : "Credit", esc(c.reason) + (c.status === "hold" ? `<br><i>${esc(c.rule)}</i>` : ""), meter);
  } else html += row("warn", "Customer", "Pick the customer to check credit");
  const msgs = r.messages || [];
  const checked = msgs.filter(m => m.guard);
  if (!msgs.length) html += row("ok", "Message safety", "No reply needed");
  else if (checked.length < msgs.length) html += row("ok", "Message safety", "Checked again just before sending");
  else {
    const bad = checked.filter(m => !m.guard.passed);
    html += row(bad.length ? "bad" : "ok", "Message safety", bad.length ? "A reply failed the safety check and won't be sent" :
      `Reply passed ${checked[0].guard.checks.length} checks`,
      `<details class="why"><summary>See checks ›</summary><ul>${checked.flatMap(m => m.guard.checks).map(k => `<li>${k.passed ? "✓" : "✗"} ${esc(k.check)}${k.detail && k.detail.length < 60 ? ` · ${esc(k.detail)}` : ""}</li>`).join("")}</ul></details>`);
  }
  return `<div class="card"><div class="card-h">${icon("shield")}<h3>Checks</h3></div><div class="card-b" style="padding-top:6px;padding-bottom:6px">${html}</div></div>`;
}

function banner(r) {
  const cu = customer(r.customer.id);
  if (r.status === "approved")
    return `<div class="alert green">${icon("check")}<div><b>Quote approved and sent</b>${r.approved_by ? `Approved by ${esc(r.approved_by)} · ${when(r.approved_at)}` : ""}</div></div>`;
  if (!cu) return `<div class="alert amber">${icon("alert")}<div><b>Who sent this?</b>PlyPilot couldn't tell who the customer is. Pick them below so prices and credit are right.</div></div>`;
  if (r.decision === "hold")
    return `<div class="alert red">${icon("alert")}<div><b>Approval blocked by a credit rule</b>${esc(r.credit.reason)}. Rule: ${esc(r.credit.rule)}. You can still message the customer.</div></div>`;
  if (r.decision === "needs_clarification") {
    const n = r.lines.filter(l => ["needs_clarification", "needs_qty"].includes(l.status)).length;
    return `<div class="alert amber">${icon("alert")}<div><b>${n || "Some"} item${n === 1 ? "" : "s"} need${n === 1 ? "s" : ""} your input</b>PlyPilot wasn't sure enough to pick a product. Choose one below, or ask the customer.</div></div>`;
  }
  if (r.decision === "partial")
    return `<div class="alert amber">${icon("alert")}<div><b>Some items are short or not stocked</b><ul>${r.reasons.filter(x => !x.startsWith("credit")).map(x => `<li>${esc(x.replace(/^stock: |^not stocked: /, ""))}</li>`).join("")}</ul></div></div>`;
  if (r.decision === "unavailable")
    return `<div class="alert red">${icon("alert")}<div><b>Nothing here is in your catalogue</b>Offer alternatives below or let the customer know.</div></div>`;
  return `<div class="alert green">${icon("check")}<div><b>Ready to approve</b>All items matched, in stock and within the customer's credit.</div></div>`;
}

function drawReview() {
  const r = CUR, locked = r.status === "approved";
  const cu = customer(r.customer.id);
  const url = mediaUrl(r.input), f = r.input.filename || "";
  let media = "";
  if (url && /\.(jpe?g|png|webp)$/i.test(f)) media = `<div class="media"><img src="${url}" alt="Original image" id="zoom"></div>`;
  else if (url && /\.(m4a|mp3|ogg|opus|wav|aac)$/i.test(f)) media = `<div class="media" style="padding:14px;gap:10px">${icon("mic")}<audio controls src="${url}" style="width:100%"></audio></div>`;
  else if (url && /\.pdf$/i.test(f)) media = `<div class="media" style="gap:8px;padding:14px">${icon("file")}<a class="btn sm" href="${url}" target="_blank">Open PDF</a></div>`;
  const interp = r.interpretation || {};
  const notes = [...(interp.unit_assumptions || []), ...(interp.unclear || []).map(u => "Unclear: " + u)];
  const live = r.lines.map((l, i) => [l, i]);
  const q = r.quote;
  const firstMsg = (r.messages || [])[0];
  const scrollY = window.scrollY;

  $("#view").innerHTML = `<div class="page">
    <div class="crumbs"><a href="#/orders">Orders</a>${icon("right")}<span>${r.id}</span></div>
    <div class="page-head" style="margin-bottom:16px"><div><h1 style="display:flex;gap:10px;align-items:center">${esc(r.customer.name || "Unknown customer")} ${pill(r.status)}</h1>
      <p>${r.id} · ${srcTag(r.input.source)} · Received ${when(r.created_at)} · Reply in ${LANG[r.language] || r.language}</p></div></div>
    ${banner(r)}
    <div class="review">
      <div class="stack">
        <div class="card"><div class="card-h">${icon((SRC[r.input.source] || [0, "file"])[1])}<h3>Original order</h3><div class="sp"></div><span class="small muted">${esc(f || "Pasted text")}</span></div>
          <div class="card-b ${media ? "source" : ""}">${media}
            <div><label class="f">What PlyPilot read</label><div class="bubble">${esc(r.input.text)}</div>
            ${notes.length ? `<div class="small muted" style="margin-top:8px">${notes.map(n => `${icon("info", "i")} ${esc(n)}`).join("<br>")}</div>` : ""}</div></div></div>

        <div class="card"><div class="card-h">${icon("user")}<h3>Customer</h3><div class="sp"></div>
          <span class="small muted">${esc((r.customer.match.reasons || [])[0] || "")}</span></div>
          <div class="card-b grid2">
            <div><label class="f">Customer</label><select class="select" id="cust" ${locked ? "disabled" : ""}>
              ${cu ? "" : `<option value="">Choose customer…</option>`}${META.customers.map(c => `<option value="${c.id}" ${cu && c.id === cu.id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></div>
            ${cu ? `<dl class="kv" style="align-self:end"><dt>Phone</dt><dd>${esc(cu.phone || "—")}</dd><dt>Type</dt><dd style="text-transform:capitalize">${esc(cu.type)}</dd>
              <dt>Discount</dt><dd>Ply ${cu.discount_pct.ply}% · Hardware ${cu.discount_pct.hardware}%</dd></dl>` : `<div></div>`}
          </div></div>

        <div class="card"><div class="card-h">${icon("orders")}<h3>Items</h3><span class="small muted">${live.filter(([l]) => l.status !== "removed").length} lines</span><div class="sp"></div>
          ${locked ? "" : `<button class="btn sm" id="addItem">${icon("plus")}Add item</button>`}</div>
          <table class="table lines"><thead><tr><th>Product</th><th style="width:96px">Thickness</th><th style="width:96px">Size</th><th style="width:120px">Qty</th><th style="width:104px">Match</th><th style="width:36px"></th></tr></thead>
          <tbody>${live.map(([l, i]) => lineRow(l, i, locked)).join("")}</tbody></table></div>

        ${cutCard(r, locked)}
      </div>

      <div class="stack sticky" id="side">
        <div class="card" id="quoteCard"><div class="card-h"><h3>Quote</h3><div class="sp"></div><span class="small muted">${cu ? `${esc(cu.name.split(" (")[0])}'s rates` : ""}</span></div>
          <div class="card-b" style="padding-top:4px">
            ${q.lines.length ? q.lines.map(l => `<div class="sum-line"><span>${esc(l.name)}</span><span class="num">${money(l.taxable, true)}</span>
              <small>${qtyFmt(l.qty)} ${esc(l.unit)} × ${money(l.unit_rate, true)}${l.discount_pct ? ` <span title="List ${money(l.list_rate, true)}">(−${l.discount_pct}%)</span>` : ""}</small></div>`).join("")
              : `<div class="empty small" style="padding:20px 0">Prices appear here once items are matched.</div>`}
            <div class="totals">
              <div class="r"><span class="muted">Subtotal</span><span class="num">${money(q.taxable, true)}</span></div>
              <div class="r"><span class="muted">GST${q.lines[0] ? ` (${[...new Set(q.lines.map(l => l.gst_pct))].join("/")}%)` : ""}</span><span class="num">${money(q.gst, true)}</span></div>
              <div class="r grand"><span>Total</span><span class="num">${money(q.grand_total, true)}</span></div>
            </div></div></div>
        ${checksCard(r)}
        ${firstMsg ? `<div class="card"><div class="card-h">${icon("msg")}<h3>Reply to customer</h3><div class="sp"></div><span class="tag">${LANG[r.language] || r.language}</span></div>
          <div class="card-b"><div class="msg-prev">${esc(firstMsg.text)}</div>
          <div class="tiny muted" style="margin-top:8px">${firstMsg.commits_money ? "Quotes go out only after you approve." : "Questions go out after a safety check. No prices are promised."}</div></div></div>` : ""}
        ${sieCard(r)}
        ${(r.outbox || []).length ? `<div class="card"><div class="card-h">${icon("send")}<h3>Sent</h3></div><div class="card-b" style="padding-top:6px">
          ${r.outbox.map(m => `<div class="check"><span class="ico ok">${icon("check")}</span><div><b>${{ quote: "Quote", clarify: "Question", hold: "Credit hold message", not_found: "Not-stocked note" }[m.type] || m.type}</b>
            <span>${when(m.sent_at)}${m.approved_by ? ` · approved by ${esc(m.approved_by)}` : ""}</span></div></div>`).join("")}</div></div>` : ""}
      </div>
    </div></div>
    ${actionBar(r)}`;
  window.scrollTo(0, scrollY);
  wireReview();
}

function canApprove(r) { return r.status !== "approved" && customer(r.customer.id) && ["ready_for_approval", "partial"].includes(r.decision) && r.quote.lines.length; }

function actionBar(r) {
  let hint;
  if (r.status === "approved") hint = `<span class="hint green">${icon("check")}Approved${r.approved_by ? ` by ${esc(r.approved_by)}` : ""} · ${money(r.quote.grand_total)} sent to customer</span>`;
  else if (r.decision === "hold") hint = `<span class="hint red">${icon("alert")}Can't approve: ${esc(r.credit.rule)}</span>`;
  else if (!canApprove(r)) {
    const n = r.lines.filter(l => ["needs_clarification", "needs_qty", "not_found"].includes(l.status)).length;
    hint = `<span class="hint">${icon("info")}${n ? `Resolve ${n} item${n > 1 ? "s" : ""} or ask the customer before approving` : "Nothing to quote yet"}</span>`;
  } else if (!ME.can_approve) hint = `<span class="hint">${icon("info")}Ready for an owner or approver to send · ${money(r.quote.grand_total)}</span>`;
  else hint = `<span class="hint">${r.quote.lines.length} items · <b style="color:var(--text);margin-left:4px">${money(r.quote.grand_total)}</b>&nbsp;incl. GST</span>`;
  const done = r.status === "approved";
  return `<div class="actions">${hint}<div class="sp"></div>
    <button class="btn" id="aClar" ${done ? "disabled" : ""}>${icon("msg")}Request Clarification</button>
    <button class="btn ghost" id="aDraft" ${done ? "disabled" : ""}>${icon("save")}Save Draft</button>
    <button class="btn primary" id="aApprove" ${canApprove(r) && ME.can_approve ? "" : "disabled"} ${ME.can_approve ? "" : `title="You can't approve quotes. The owner can allow it in Settings › Team."`}>${icon("check")}Approve Quote</button></div>`;
}

let busy = false;
async function patch(body, msg) {
  if (busy) return;
  busy = true;
  $("#quoteCard")?.style.setProperty("opacity", ".5");
  try {
    CUR = await api(`/api/orders/${CUR.id}`, { method: "PATCH", json: body });
    drawReview();
    if (msg) toast(msg);
    refreshBadges("orders");
  } catch (e) { toast(e.message); drawReview(); }
  finally { busy = false; }
}

function wireReview() {
  const r = CUR, v = $("#view");
  const pickSku = (i, sku) => {
    const who = r.customer.name ? r.customer.name.split(" (")[0] : "this customer";
    patch({ lines: [{ index: i, sku }] }, `Matched to ${BY[sku].name}. PlyPilot will remember this for ${who}.`);
  };
  // each row's index lives on its controls
  $$("tr[data-row]", v).forEach(tr => $$("[data-pick]", tr).forEach(b => b.onclick = () => pickSku(+tr.dataset.row, b.dataset.pick)));
  $$("[data-change]", v).forEach(b => b.onclick = async () => {
    const i = +b.dataset.change, l = r.lines[i];
    const sku = await pickProduct({ title: "Choose product", hint: `Customer wrote: “${l.raw_text}”`, kind: l.kind, query: "" });
    if (sku) pickSku(i, sku);
  });
  $$("[data-remove]", v).forEach(b => b.onclick = () => patch({ lines: [{ index: +b.dataset.remove, removed: true }] }, "Item removed from the quote"));
  $$("[data-restore]", v).forEach(b => b.onclick = () => patch({ lines: [{ index: +b.dataset.restore, removed: false }] }));
  $$("[data-step]", v).forEach(b => b.onclick = () => {
    const i = +b.dataset.step, l = r.lines[i];
    const next = Math.max(0, (Number(l.qty) || 0) + Number(b.dataset.d));
    patch({ lines: [{ index: i, qty: next }] });
  });
  $$("[data-qty]", v).forEach(inp => {
    inp.onchange = () => { const n = parseFloat(inp.value); if (!isNaN(n) && n >= 0) patch({ lines: [{ index: +inp.dataset.qty, qty: n }] }); };
    inp.onkeydown = e => { if (e.key === "Enter") inp.blur(); };
  });
  $$("[data-thk]", v).forEach(sel => sel.onchange = () => {
    const i = +sel.dataset.thk, l = r.lines[i], t = +sel.value;
    const base = BY[l.sku] || (l.match.candidates || []).map(c => BY[c.sku]).find(Boolean);
    const same = base && CAT.find(q => q.category === "ply" && q.brand === base.brand && q.grade === base.grade && q.size === base.size && q.thickness_mm === t);
    if (l.sku && same) patch({ lines: [{ index: i, sku: same.sku }] }, `Changed to ${t} mm`);
    else patch({ lines: [{ index: i, thickness_mm: t }] }, `Thickness set to ${t} mm`);
  });
  $$("[data-piece]", v).forEach(inp => {
    inp.onchange = () => {
      const [g, p, k] = inp.dataset.piece.split(":"), n = parseInt(inp.value, 10);
      if (n > 0) patch({ pieces: [{ group: +g, index: +p, [k]: n }] }, "Sheet plan and hardware recalculated");
    };
    inp.onkeydown = e => { if (e.key === "Enter") inp.blur(); };
  });
  $("#cust") && ($("#cust").onchange = e => e.target.value && patch({ customer_id: e.target.value }, "Customer updated. Rates and credit rechecked."));
  $("#addItem") && ($("#addItem").onclick = async () => {
    const sku = await pickProduct({ title: "Add item", hint: "Add something the customer didn't ask for, e.g. adhesive." });
    if (sku) patch({ add: [{ sku, qty: 1 }] }, `${BY[sku].name} added`);
  });
  $("#zoom") && ($("#zoom").onclick = () => openModal(`<img class="lightbox" src="${$("#zoom").src}">`) && ($(".modal").style.cssText = "width:auto;background:none;box-shadow:none"));
  $("#aDraft").onclick = async () => { CUR = await api(`/api/orders/${r.id}/draft`, { method: "POST" }); drawReview(); toast("Saved as draft"); refreshBadges("orders"); };
  $("#aClar").onclick = clarifyModal;
  $("#aApprove").onclick = approveModal;
}

// ------------------------------------------------------------------ modals
function pickProduct({ title, hint = "", kind = null, query = "" }) {
  return new Promise(resolve => {
    const m = openModal(`<div class="modal-h"><div><h3>${esc(title)}</h3><p>${esc(hint)}</p></div><div class="sp"></div><button class="btn ghost sm" data-close>${icon("x")}</button></div>
      <div class="modal-b"><div class="search">${icon("search")}<input class="input" id="pq" placeholder="Search by name, size, brand or SKU" value="${esc(query)}"></div>
      <div class="picker-list" id="pl"></div></div>`);
    const draw = () => {
      const t = $("#pq").value.toLowerCase().split(/\s+/).filter(Boolean);
      let list = CAT.filter(p => t.every(w => (p.name + " " + p.sku + " " + (p.aliases || []).join(" ")).toLowerCase().includes(w)));
      if (kind) list.sort((a, b) => (b.category === kind) - (a.category === kind));
      $("#pl").innerHTML = list.slice(0, 60).map(p => `<div class="p" data-s="${p.sku}"><div><b>${esc(p.name)}</b><small>${p.sku}</small></div>
        <div class="num small"><b>${money(p.rate)}</b><small>${qtyFmt(p.stock)} ${esc(p.unit)} in stock</small></div></div>`).join("") || `<div class="empty small">No products match.</div>`;
      $$("#pl [data-s]").forEach(el => el.onclick = () => { closeModal(); resolve(el.dataset.s); });
    };
    $("#pq").oninput = draw; draw(); $("#pq").focus();
    $$("[data-close]", m).forEach(b => b.addEventListener("click", () => resolve(null)));
  });
}

function approveModal() {
  const r = CUR, cu = customer(r.customer.id), quote = r.messages.find(m => m.type === "quote");
  const m = openModal(`<div class="modal-h"><div><h3>Approve and send this quote?</h3><p>It goes to ${esc(cu.name)} on WhatsApp${cu.phone ? ` (${esc(cu.phone)})` : ""}. Prices are fixed once sent.</p></div></div>
    <div class="modal-b">
      <div class="confirm-total"><span class="muted">${r.quote.lines.length} items · incl. GST ${money(r.quote.gst)}</span><b>${money(r.quote.grand_total, true)}</b></div>
      ${r.decision === "partial" ? `<div class="alert amber" style="margin-bottom:14px">${icon("alert")}<div>Items that are short are quoted at the quantity in stock, and the customer is told.</div></div>` : ""}
      <label class="f">Message the customer will get (${LANG[r.language] || r.language})</label>
      <div class="msg-prev" style="max-height:200px;overflow:auto">${esc(quote ? quote.text : "")}</div>
      <div class="row small" style="margin-top:14px;gap:8px">${avatar(ME.name)}<span>Approving as <b>${esc(ME.name)}</b>. Your name goes on the quote's record.</span></div>
      <div id="aerr"></div>
    </div>
    <div class="modal-f"><span class="tiny muted" style="display:flex;gap:6px;align-items:center">${icon("shield")}A final safety check runs before it's sent</span><div class="sp"></div>
      <button class="btn" data-close>Cancel</button><button class="btn primary" id="doApprove">${icon("send")}Approve & Send</button></div>`);
  $$("[data-close]", m).forEach(b => b.onclick = closeModal);
  $("#doApprove").onclick = async () => {
    const b = $("#doApprove"); b.disabled = true; b.innerHTML = "Checking & sending…";
    try {
      CUR = await api(`/api/orders/${r.id}/approve`, { method: "POST", json: {} });
      closeModal(); drawReview(); toast(`Quote sent to ${cu.name.split(" (")[0]}`); refreshBadges("orders");
    } catch (e) {
      $("#aerr").innerHTML = `<div class="err">${esc(e.message)}</div>`; b.disabled = false; b.innerHTML = `${icon("send")}Approve & Send`;
    }
  };
}

function clarifyModal() {
  const r = CUR, cu = customer(r.customer.id);
  const drafts = (r.messages || []).filter(m => !m.commits_money).map(m => m.text);
  const name = cu ? cu.name.split(" (")[0] : "";
  const fallback = { en: `Hello ${name}, a quick question about your order ${r.id}: `, "hi-Latn": `Namaste ${name}, aapke order ${r.id} ke baare mein ek sawaal: `,
    hi: `नमस्ते ${name}, आपके ऑर्डर ${r.id} के बारे में एक सवाल: ` }[r.language] || "";
  const m = openModal(`<div class="modal-h"><div><h3>Request clarification</h3><p>${cu ? `Sent to ${esc(cu.name)} on WhatsApp` : "Sent to the customer on WhatsApp"} in ${LANG[r.language] || r.language}.
    Questions don't commit any money, so they go out after a safety check.</p></div><div class="sp"></div><button class="btn ghost sm" data-close>${icon("x")}</button></div>
    <div class="modal-b">
      ${(r.questions || []).length ? `<div class="small muted" style="margin-bottom:8px">Open questions: ${r.questions.map(q => `<span class="tag">${esc(q.item)}</span>`).join(" ")}</div>` : ""}
      <textarea class="input" id="ctext" rows="7">${esc(drafts.join("\n\n") || fallback)}</textarea>
      <div class="tiny muted" style="margin-top:6px">Edit freely. Don't include prices here: quotes go through Approve.</div>
      <div id="cerr"></div></div>
    <div class="modal-f"><div class="sp"></div><button class="btn" data-close>Cancel</button><button class="btn primary" id="doSend">${icon("send")}Send message</button></div>`);
  $$("[data-close]", m).forEach(b => b.onclick = closeModal);
  $("#ctext").focus();
  $("#doSend").onclick = async () => {
    const b = $("#doSend"); b.disabled = true; b.textContent = "Checking & sending…";
    try {
      CUR = await api(`/api/orders/${r.id}/clarify`, { method: "POST", json: { text: $("#ctext").value } });
      closeModal(); drawReview(); toast("Message sent. We'll mark the order when they reply."); refreshBadges("orders");
    } catch (e) { $("#cerr").innerHTML = `<div class="err">${esc(e.message)}</div>`; b.disabled = false; b.innerHTML = `${icon("send")}Send message`; }
  };
}

// ================================================================== ORDERS
let OF = { q: "", tab: "all" };
async function renderOrders() {
  const orders = await api("/api/orders");
  const tabs = [["all", "All", () => true], ["pending", "Pending", o => ["pending", "awaiting_customer"].includes(o.status)], ["draft", "Draft", o => o.status === "draft"],
    ["approved", "Approved", o => o.status === "approved"], ["on_hold", "On Hold", o => o.status === "on_hold"]];
  $("#view").innerHTML = `<div class="page">
    <div class="page-head"><div><h1>Orders</h1><p>Every order PlyPilot has read, newest first.</p></div><div class="sp"></div>
      <a class="btn primary" href="#/home">${icon("plus")}New order</a></div>
    <div class="card"><div class="toolbar"><div class="search">${icon("search")}<input class="input" id="oq" placeholder="Search order number or customer" value="${esc(OF.q)}"></div>
      <div class="sp" style="flex:1"></div><div class="tabs" id="otabs"></div></div><div id="otable"></div></div></div>`;
  const draw = () => {
    const q = OF.q.toLowerCase().trim();
    const base = orders.filter(o => !q || o.id.toLowerCase().includes(q) || (o.customer.name || "").toLowerCase().includes(q));
    $("#otabs").innerHTML = tabs.map(([k, t, f]) => `<button class="${OF.tab === k ? "on" : ""}" data-t="${k}">${t} <span>${base.filter(f).length}</span></button>`).join("");
    $$("#otabs button").forEach(b => b.onclick = () => { OF.tab = b.dataset.t; draw(); });
    const list = base.filter(tabs.find(t => t[0] === OF.tab)[2]);
    $("#otable").innerHTML = list.length ? `<table class="table"><thead><tr><th>Order #</th><th>Customer</th><th>Source</th><th>Date</th><th class="num">Items</th><th class="num">Amount</th><th>Status</th></tr></thead><tbody>
      ${list.map(o => `<tr class="click" data-go="${o.id}"><td class="mono">${o.id}</td><td class="name"><b>${esc(o.customer.name || "Unknown customer")}</b>
        <small>${LANG[o.language] || ""}</small></td><td>${srcTag(o.source)}</td><td class="muted small">${when(o.created_at)}</td>
        <td class="num">${o.items}</td><td class="num">${o.total ? money(o.total) : "—"}</td><td>${pill(o.status)}</td></tr>`).join("")}</tbody></table>`
      : `<div class="empty">${icon("search")}<div>${orders.length ? "No orders match this search." : "No orders yet."}</div></div>`;
    $$("#otable [data-go]").forEach(el => el.onclick = () => location.hash = `#/orders/${el.dataset.go}`);
  };
  $("#oq").oninput = e => { OF.q = e.target.value; draw(); };
  draw();
}

// ================================================================== CATALOGUE
let CF = { q: "", tab: "All" };
async function renderCatalogue() {
  await loadCatalogue();
  const groups = ["All", "Plywood", "Laminates", "Hardware", "Others"];
  $("#view").innerHTML = `<div class="page">
    <div class="page-head"><div><h1>Catalogue</h1><p>${CAT.length} products. PlyPilot matches what customers say against these names and the words in “also called”.</p></div>
      <div class="sp"></div><button class="btn primary owner-only" id="addP">${icon("plus")}Add Product</button></div>
    <div class="card"><div class="toolbar"><div class="search">${icon("search")}<input class="input" id="cq" placeholder="Search name, SKU, size…" value="${esc(CF.q)}"></div>
      <div class="sp" style="flex:1"></div><div class="tabs" id="ctabs"></div></div><div id="ctable"></div></div></div>`;
  const draw = () => {
    const t = CF.q.toLowerCase().split(/\s+/).filter(Boolean);
    const base = CAT.filter(p => t.every(w => (p.name + " " + p.sku + " " + (p.aliases || []).join(" ")).toLowerCase().includes(w)));
    $("#ctabs").innerHTML = groups.map(g => `<button class="${CF.tab === g ? "on" : ""}" data-g="${g}">${g} <span>${g === "All" ? base.length : base.filter(p => p.display_group === g).length}</span></button>`).join("");
    $$("#ctabs button").forEach(b => b.onclick = () => { CF.tab = b.dataset.g; draw(); });
    const list = base.filter(p => CF.tab === "All" || p.display_group === CF.tab);
    $("#ctable").innerHTML = list.length ? `<table class="table"><thead><tr><th>Product</th><th>SKU</th><th>Thickness</th><th>Dimensions</th><th>Unit</th><th class="num">Price</th><th></th></tr></thead><tbody>
      ${list.map(p => `<tr><td class="name"><b>${esc(p.name)}</b><small>${p.aliases?.length ? "Also called: " + esc(p.aliases.slice(0, 4).join(", ")) : esc(p.display_group)}</small></td>
        <td class="mono muted">${p.sku}</td><td>${p.thickness_mm ? p.thickness_mm + " mm" : "—"}</td><td class="small">${esc(p.display_dims)}</td><td>${esc(p.unit)}</td>
        <td class="num"><b style="font-weight:550">${money(p.rate, p.rate % 1 !== 0)}</b>${p.rate_per_sqft ? `<div class="tiny muted">${money(p.rate_per_sqft)}/sq ft</div>` : ""}</td>
        <td class="num"><button class="btn sm owner-only" data-edit="${p.sku}">${icon("edit")}Edit</button></td></tr>`).join("")}</tbody></table>`
      : `<div class="empty">${icon("search")}<div>No products match. Try a different word or <button class="link" id="addP2">add a product</button>.</div></div>`;
    $$("[data-edit]").forEach(b => b.onclick = () => productModal(BY[b.dataset.edit]));
    $("#addP2") && ($("#addP2").onclick = () => productModal(null));
  };
  $("#cq").oninput = e => { CF.q = e.target.value; draw(); };
  $("#addP").onclick = () => productModal(null);
  draw();
}

function productModal(p) {
  const edit = !!p, isPly = p ? p.category === "ply" : false;
  const g0 = p ? p.display_group : "Plywood";
  const m = openModal(`<div class="modal-h"><div><h3>${edit ? "Edit product" : "Add product"}</h3><p>${edit ? esc(p.sku) : "New products can be matched in the very next order."}</p></div>
      <div class="sp"></div><button class="btn ghost sm" data-close>${icon("x")}</button></div>
    <div class="modal-b">
      <div class="field"><label class="f">Category</label><select class="select" id="pg" ${edit ? "disabled" : ""}>${["Plywood", "Laminates", "Hardware", "Others"].map(g => `<option ${g === g0 ? "selected" : ""}>${g}</option>`).join("")}</select></div>
      <div id="pf"></div><div id="perr"></div></div>
    <div class="modal-f"><div class="sp"></div><button class="btn" data-close>Cancel</button><button class="btn primary" id="psave">${icon("save")}${edit ? "Save changes" : "Add product"}</button></div>`);
  $$("[data-close]", m).forEach(b => b.onclick = closeModal);
  const fields = () => {
    const g = $("#pg").value;
    if (g === "Plywood") {
      $("#pf").innerHTML = edit ? `<div class="grid2"><div class="field"><label class="f">Product</label><div style="padding-top:8px"><b>${esc(p.name)}</b></div></div>
        <div class="field"><label class="f">Grade</label><select class="select" id="pgr2"><option value="">Not recorded</option>
          ${Object.entries(META.grades).map(([k, gr]) => `<option value="${k}" ${p.grade === k ? "selected" : ""}>${esc(gr.name)}</option>`).join("")}</select></div></div>
        <div class="grid2"><div class="field"><label class="f">Rate per sq ft (₹)</label><input class="input" id="prs" type="number" step="0.5" value="${p.rate_per_sqft}"></div>
        <div class="field"><label class="f">Sheet price</label><div id="psheet" style="padding-top:8px;font-weight:600"></div></div></div>
        <div class="grid2"><div class="field"><label class="f">Stock (sheets)</label><input class="input" id="pst" type="number" value="${p.stock}"></div>
        <div class="field"><label class="f">Low-stock level</label><input class="input" id="prl" type="number" value="${p.reorder_level ?? ""}" placeholder="Default"></div></div>`
        : `<div class="grid2"><div class="field"><label class="f">Brand</label><select class="select" id="pb">${Object.entries(META.brands).map(([k, b]) => `<option value="${k}">${esc(b.name)}</option>`).join("")}</select></div>
        <div class="field"><label class="f">Grade</label><select class="select" id="pgr">${Object.entries(META.grades).map(([k, gr]) => `<option value="${k}">${esc(gr.name)}</option>`).join("")}</select></div></div>
        <div class="grid3"><div class="field"><label class="f">Thickness (mm)</label><input class="input" id="pt" type="number" placeholder="18"></div>
        <div class="field"><label class="f">Size</label><select class="select" id="psz">${META.sheet_sizes.map(s => `<option>${s}</option>`).join("")}</select></div>
        <div class="field"><label class="f">Rate / sq ft (₹)</label><input class="input" id="prs" type="number" step="0.5" placeholder="96"></div></div>
        <div class="grid2"><div class="field"><label class="f">Opening stock (sheets)</label><input class="input" id="pst" type="number" value="0"></div>
        <div class="field"><label class="f">Sheet price</label><div id="psheet" style="padding-top:8px;font-weight:600">—</div></div></div>`;
      const calc = () => {
        const sz = edit ? p.size : $("#psz").value, [a, b] = sz.split("x").map(Number), r = parseFloat($("#prs").value);
        $("#psheet").textContent = r ? `${money(r * a * b, true)} per ${sz} sheet` : "—";
      };
      $("#prs").oninput = calc; $("#psz") && ($("#psz").onchange = calc); calc();
    } else {
      const v = k => p && p[k] != null ? esc(p[k]) : "";
      $("#pf").innerHTML = `<div class="field"><label class="f">Product name</label><input class="input" id="pn" value="${v("name")}" placeholder="e.g. Hinge Soft-Close 35mm Half Overlay"></div>
        <div class="grid3"><div class="field"><label class="f">Unit</label><select class="select" id="pu">${["pc", "pair", "sheet", "m", "can", "kg", "box", "set"].map(u => `<option ${p && p.unit === u ? "selected" : ""}>${u}</option>`).join("")}</select></div>
        <div class="field"><label class="f">Price (₹)</label><input class="input" id="pr" type="number" step="0.5" value="${v("rate")}"></div>
        <div class="field"><label class="f">${edit ? "Stock" : "Opening stock"}</label><input class="input" id="pst" type="number" value="${p ? p.stock : 0}"></div></div>
        <div class="grid2"><div class="field"><label class="f">Thickness (mm, optional)</label><input class="input" id="pt" type="number" step="0.1" value="${v("thickness_mm")}"></div>
        <div class="field"><label class="f">Dimensions (optional)</label><input class="input" id="pd" value="${v("dimensions")}" placeholder="e.g. 8 × 4 ft, 22 mm wide"></div></div>
        <div class="field"><label class="f">What customers call it</label><input class="input" id="pa" value="${p ? esc((p.aliases || []).join(", ")) : ""}" placeholder="e.g. kabza, auto hinge, soft close">
        <div class="tiny muted" style="margin-top:5px">Comma separated. Helps PlyPilot match WhatsApp words like “kabza” to this product.</div></div>
        ${edit ? "" : `<div class="field"><label class="f">SKU (optional)</label><input class="input mono" id="psku" placeholder="Auto-generated"></div>`}`;
    }
  };
  $("#pg").onchange = fields; fields();
  $("#psave").onclick = async () => {
    const g = $("#pg").value, num = id => { const el = $(id); return el && el.value !== "" ? Number(el.value) : null; };
    let body = { group: g, stock: num("#pst") };
    if (g === "Plywood") body = { ...body, rate_per_sqft: num("#prs"), reorder_level: num("#prl"), ...(edit ? { grade: $("#pgr2").value } : { brand: $("#pb").value, grade: $("#pgr").value, thickness_mm: num("#pt"), size: $("#psz").value }) };
    else body = { ...body, name: $("#pn").value, unit: $("#pu").value, rate: num("#pr"), thickness_mm: num("#pt"), dimensions: $("#pd").value || null,
      aliases: $("#pa").value.split(","), ...(edit ? {} : { sku: $("#psku").value || null }) };
    try {
      const saved = await api(edit ? `/api/catalogue/${p.sku}` : "/api/catalogue", { method: edit ? "PUT" : "POST", json: body });
      closeModal(); toast(edit ? "Product updated" : `${saved.name} added`); renderCatalogue();
    } catch (e) { $("#perr").innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  };
}

// ================================================================== INVENTORY
let IF = { q: "", tab: "all", group: "" };
async function renderInventory() {
  const inv = await api("/api/inventory");
  await loadCatalogue();
  const low = inv.filter(p => p.stock_status === "low").length, out = inv.filter(p => p.stock_status === "out").length;
  $("#view").innerHTML = `<div class="page">
    <div class="page-head"><div><h1>Inventory</h1><p>Stock in the godown, what approved quotes have reserved, and what is free to sell.</p></div></div>
    ${low + out ? `<div class="alert amber">${icon("alert")}<div><b>${low + out} product${low + out > 1 ? "s" : ""} below the low-stock level</b>${out ? `${out} out of stock. ` : ""}PlyPilot offers same-spec substitutes when a quote runs short.</div></div>` : ""}
    <div class="card"><div class="toolbar"><div class="search">${icon("search")}<input class="input" id="iq" placeholder="Search product or SKU" value="${esc(IF.q)}"></div>
      <select class="select" id="ig" style="width:160px"><option value="">All categories</option>${["Plywood", "Laminates", "Hardware", "Others"].map(g => `<option ${IF.group === g ? "selected" : ""}>${g}</option>`).join("")}</select>
      <div class="sp" style="flex:1"></div><div class="tabs" id="itabs"></div></div><div id="itable"></div></div></div>`;
  const tabs = [["all", "All"], ["low", "Low stock"], ["out", "Out of stock"]];
  const draw = () => {
    const t = IF.q.toLowerCase().split(/\s+/).filter(Boolean);
    const base = inv.filter(p => t.every(w => (p.name + " " + p.sku).toLowerCase().includes(w)) && (!IF.group || p.display_group === IF.group));
    $("#itabs").innerHTML = tabs.map(([k, l]) => `<button class="${IF.tab === k ? "on" : ""}" data-t="${k}">${l} <span>${k === "all" ? base.length : base.filter(p => p.stock_status === k).length}</span></button>`).join("");
    $$("#itabs button").forEach(b => b.onclick = () => { IF.tab = b.dataset.t; draw(); });
    const list = base.filter(p => IF.tab === "all" || p.stock_status === IF.tab);
    const st = { ok: `<span class="pill green">In stock</span>`, low: `<span class="pill amber">Low stock</span>`, out: `<span class="pill red">Out of stock</span>` };
    $("#itable").innerHTML = list.length ? `<table class="table"><thead><tr><th>Product</th><th>SKU</th><th class="num">In godown</th><th class="num">Reserved</th><th class="num">Available</th><th>Status</th><th></th></tr></thead><tbody>
      ${list.map(p => `<tr class="click" data-d="${p.sku}"><td class="name"><b>${esc(p.name)}</b><small>${esc(p.display_group)}</small></td><td class="mono muted">${p.sku}</td>
        <td class="num">${qtyFmt(p.stock)} <span class="muted small">${esc(p.unit)}</span></td><td class="num ${p.reserved ? "" : "muted"}">${qtyFmt(p.reserved)}</td>
        <td class="num"><b style="font-weight:600">${qtyFmt(p.available)}</b></td><td>${st[p.stock_status]}</td>
        <td class="num"><button class="btn sm" data-u="${p.sku}">Update Stock</button></td></tr>`).join("")}</tbody></table>`
      : `<div class="empty">${icon("inventory")}<div>Nothing here. ${IF.tab !== "all" ? "Every product is above its low-stock level." : "Try another search."}</div></div>`;
    $$("#itable [data-d]").forEach(tr => tr.onclick = e => { if (!e.target.closest("[data-u]")) stockDrawer(inv.find(p => p.sku === tr.dataset.d)); });
    $$("#itable [data-u]").forEach(b => b.onclick = () => stockDrawer(inv.find(p => p.sku === b.dataset.u), true));
  };
  $("#iq").oninput = e => { IF.q = e.target.value; draw(); };
  $("#ig").onchange = e => { IF.group = e.target.value; draw(); };
  draw();
}

function stockDrawer(p, focus) {
  let mode = "add";
  const d = openModal(`<div class="modal-h" style="padding-bottom:14px;border-bottom:1px solid var(--line)"><div><h3>${esc(p.name)}</h3><p class="mono">${p.sku}</p></div><div class="sp"></div>
      <button class="btn ghost sm" data-close>${icon("x")}</button></div>
    <div class="modal-b">
      <div class="grid2" style="margin-bottom:18px">
        ${[["In godown", p.stock], ["Reserved", p.reserved], ["Available", p.available], ["Low-stock level", p.reorder_level]].map(([k, v]) =>
          `<div class="card" style="padding:12px 14px;box-shadow:none"><div class="small muted">${k}</div><div style="font-size:20px;font-weight:650">${qtyFmt(v)} <span class="small muted" style="font-weight:400">${esc(p.unit)}</span></div></div>`).join("")}
      </div>
      <div class="kv" style="margin-bottom:18px"><dt>Category</dt><dd>${esc(p.display_group)}</dd><dt>Price</dt><dd>${money(p.rate, true)} / ${esc(p.unit)}</dd>
        ${p.thickness_mm ? `<dt>Thickness</dt><dd>${p.thickness_mm} mm</dd>` : ""}<dt>Size</dt><dd>${esc(p.display_dims)}</dd></div>
      <label class="f">Reserved for approved quotes</label>
      ${p.reservations.length ? p.reservations.map(r => `<div class="check"><span class="ico warn">${icon("clock")}</span><div style="flex:1"><b><a href="#/orders/${r.order}">${r.order}</a></b><span>${esc(r.customer)}</span></div><b>${qtyFmt(r.qty)} ${esc(p.unit)}</b></div>`).join("")
        : `<div class="small muted" style="margin-bottom:8px">None right now.</div>`}
      <div class="hr" style="margin:18px 0"></div>
      <h4 style="margin:0 0 10px">Update stock</h4>
      <div class="tabs" id="smode" style="display:inline-flex;margin-bottom:12px"><button class="on" data-m="add">Received (+)</button><button data-m="set">Set count</button></div>
      <div class="grid2"><div class="field"><label class="f" id="slab">Quantity received</label><input class="input" id="sval" type="number" min="0" placeholder="0"></div>
        <div class="field"><label class="f">Low-stock level</label><input class="input" id="srl" type="number" value="${p.reorder_level}"></div></div>
      <div class="small muted" id="sprev"></div>
    </div>
    <div class="modal-f"><div class="sp"></div><button class="btn" data-close>Close</button><button class="btn primary" id="ssave">${icon("save")}Save stock</button></div>`, { drawer: true });
  $$("[data-close]", d).forEach(b => b.onclick = closeModal);
  const prev = () => {
    const v = Number($("#sval").value || 0), next = mode === "add" ? p.stock + v : v;
    $("#sprev").textContent = $("#sval").value === "" ? "" : `New count: ${qtyFmt(next)} ${p.unit} in godown · ${qtyFmt(next - p.reserved)} available`;
  };
  $$("#smode button").forEach(b => b.onclick = () => { mode = b.dataset.m; $$("#smode button").forEach(x => x.classList.toggle("on", x === b));
    $("#slab").textContent = mode === "add" ? "Quantity received" : "Counted in godown"; prev(); });
  $("#sval").oninput = prev;
  if (focus) $("#sval").focus();
  $("#ssave").onclick = async () => {
    const v = $("#sval").value === "" ? null : Number($("#sval").value);
    const body = { reorder_level: Number($("#srl").value) };
    if (v != null) body[mode === "add" ? "adjust" : "stock"] = v;
    await api(`/api/inventory/${p.sku}`, { method: "PUT", json: body });
    closeModal(); toast("Stock updated"); renderInventory();
  };
}

// ================================================================== SETTINGS
let SSEC = "business";
async function renderSettings() {
  const [s, customers] = await Promise.all([api("/api/settings"), api("/api/customers")]);
  META.settings = s; META.customers = customers;
  const secs = [["business", "Business details"], ["pricing", "Pricing & tax"], ["credit", "Customer credit"], ["language", "Language"], ["team", "Team & sign-in"], ["stock", "Inventory alerts"]];
  $("#view").innerHTML = `<div class="page"><div class="page-head"><div><h1>Settings</h1><p>The rules PlyPilot follows. Changes apply to the next quote.</p></div></div>
    <div class="settings"><nav class="subnav">${secs.map(([k, t]) => `<button class="${SSEC === k ? "on" : ""}" data-s="${k}">${t}</button>`).join("")}</nav><div id="spane"></div></div></div>`;
  $$(".subnav button").forEach(b => b.onclick = () => { SSEC = b.dataset.s; renderSettings(); });
  const sw = (id, on) => `<label class="switch"><input type="checkbox" id="${id}" ${on ? "checked" : ""}><i></i></label>`;
  const card = (title, sub, body, save = true) => `<div class="card"><div class="card-h"><div><h3>${title}</h3><div class="small muted">${sub}</div></div></div>
    <div class="card-b">${body}</div>${save ? `<div class="modal-f" style="border-radius:0 0 12px 12px"><div class="sp"></div><button class="btn primary" id="ssave">${icon("save")}Save changes</button></div>` : ""}</div>`;
  const pane = $("#spane");
  const save = async (patchBody, after) => { META.settings = await api("/api/settings", { method: "PUT", json: patchBody }); after && after(); toast("Settings saved"); };
  const custTable = cols => `<table class="table"><thead><tr><th>Customer</th>${cols.map(c => `<th class="num">${c[1]}</th>`).join("")}</tr></thead><tbody>
    ${customers.map(c => `<tr><td class="name"><b>${esc(c.name)}</b><small style="text-transform:capitalize">${esc(c.type)}</small></td>${cols.map(([k, , get]) =>
      `<td class="num"><input class="cell-input" data-c="${c.id}" data-k="${k}" type="number" value="${get(c)}"></td>`).join("")}</tr>`).join("")}</tbody></table>`;
  const saveCustomers = async build => {
    for (const c of customers) {
      const vals = Object.fromEntries($$(`[data-c="${c.id}"]`).map(i => [i.dataset.k, Number(i.value)]));
      await api(`/api/customers/${c.id}`, { method: "PUT", json: build(c, vals) });
    }
    META.customers = await api("/api/customers");
  };

  if (SSEC === "business") {
    const b = s.business;
    pane.innerHTML = card("Business details", "Shown on quotes and in messages to customers.", `
      <div class="grid2"><div class="field"><label class="f">Business name</label><input class="input" id="bn" value="${esc(b.name)}"></div>
      <div class="field"><label class="f">GSTIN</label><input class="input mono" id="bg" value="${esc(b.gstin)}"></div></div>
      <div class="grid2"><div class="field"><label class="f">WhatsApp business number</label><input class="input" id="bp" value="${esc(b.phone)}"></div><div></div></div>
      <div class="field"><label class="f">Address</label><textarea class="input" id="ba" rows="2">${esc(b.address)}</textarea></div>`);
    $("#ssave").onclick = () => save({ business: { name: $("#bn").value, gstin: $("#bg").value, phone: $("#bp").value, address: $("#ba").value } }, applyBusiness);
  } else if (SSEC === "pricing") {
    pane.innerHTML = card("Pricing & tax", "Prices come from your catalogue. PlyPilot never invents a price or a discount.", `
      <div class="grid3"><div class="field"><label class="f">GST on plywood (%)</label><input class="input" id="gp" type="number" value="${s.tax.gst_ply_pct}"></div>
      <div class="field"><label class="f">GST on hardware & laminates (%)</label><input class="input" id="gh" type="number" value="${s.tax.gst_hardware_pct}"></div><div></div></div>
      <div class="setting-row" style="padding-top:4px"><div class="t"><b>Catalogue prices include GST</b><span>Off: GST is added on top of catalogue prices in every quote.</span></div>${sw("gin", s.tax.prices_include_gst)}</div>
      <div class="hr"></div><h4 style="margin:14px 0 4px">Customer discounts</h4><p class="small muted" style="margin:0 0 10px">Applied to the catalogue price for each customer's quotes.</p>
      ${custTable([["ply", "Plywood %", c => c.discount_pct.ply], ["hardware", "Hardware %", c => c.discount_pct.hardware]])}`);
    $("#ssave").onclick = async () => {
      await saveCustomers((c, v) => ({ discount_pct: { ply: v.ply, hardware: v.hardware } }));
      save({ tax: { gst_ply_pct: Number($("#gp").value), gst_hardware_pct: Number($("#gh").value), prices_include_gst: $("#gin").checked } });
    };
  } else if (SSEC === "credit") {
    pane.innerHTML = card("Customer credit rules", "Orders that break these rules are put on hold and can't be approved until settled.", `
      <div class="setting-row"><div class="t"><b>Hold orders when a bill is overdue by more than</b><span>Days since the oldest unpaid bill.</span></div>
        <div class="row"><input class="cell-input" id="cod" type="number" value="${s.credit.max_overdue_days}"><span class="small muted">days</span></div></div>
      <div class="setting-row"><div class="t"><b>Hold orders that cross the credit limit</b><span>Outstanding + this order must stay within the customer's limit.</span></div>${sw("col", s.credit.block_over_limit)}</div>
      <div class="hr"></div><h4 style="margin:14px 0 10px">Customer accounts</h4>
      ${custTable([["credit_limit", "Credit limit ₹", c => c.credit_limit], ["outstanding", "Outstanding ₹", c => c.outstanding], ["overdue_days", "Oldest bill (days)", c => c.overdue_days]])}`);
    $("#ssave").onclick = async () => {
      await saveCustomers((c, v) => v);
      save({ credit: { max_overdue_days: Number($("#cod").value), block_over_limit: $("#col").checked } });
    };
  } else if (SSEC === "language") {
    pane.innerHTML = card("Language", "PlyPilot reads Hindi, Hinglish, English and Marathi. Replies are written in one of these.", `
      <div class="field" style="max-width:380px"><label class="f">Reply to customers in</label><select class="select" id="lr">
        ${[["auto", "The customer's language (recommended)"], ["hi-Latn", "Always Hinglish"], ["hi", "Always Hindi (Devanagari)"], ["en", "Always English"]].map(([k, t]) => `<option value="${k}" ${s.language.reply === k ? "selected" : ""}>${t}</option>`).join("")}</select></div>
      <p class="small muted" style="margin:0">With the recommended option, a Hindi voice note gets a Hindi reply and an English PO gets an English one. Short chits with no language of their own use the customer's usual language.</p>`);
    $("#ssave").onclick = () => save({ language: { reply: $("#lr").value } });
  } else if (SSEC === "team") {
    const team = await api("/api/team");
    pane.innerHTML = card("Team & sign-in", "Everyone signs in with their own username and password. Approvals are recorded under the person who approved.", `
      <div class="setting-row"><div class="t"><b>Every quote needs a person's approval</b><span>Anything with a price or amount waits for an owner or someone allowed to approve. This can't be turned off.</span></div>
        <label class="switch" title="Always on"><input type="checkbox" checked disabled><i style="opacity:.6"></i></label></div>
      <div class="setting-row"><div class="t"><b>Questions to customers go out after a safety check</b><span>They contain no prices, so they don't need approval.</span></div>
        <label class="switch"><input type="checkbox" checked disabled><i style="opacity:.6"></i></label></div>
      <div class="hr"></div><h4 style="margin:14px 0 4px">Team</h4>
      <p class="small muted" style="margin:0 0 10px">Owners manage the team, prices, customers and settings. Staff handle orders and stock, and approve quotes only if you allow it.</p>
      <table class="table team-t"><thead><tr><th>Name</th><th>Username</th><th>Role</th><th>Can approve</th><th>Can sign in</th><th></th></tr></thead><tbody>
      ${team.map(u => `<tr data-u="${esc(u.username)}"><td class="name"><b>${esc(u.name)}${u.username === ME.username ? ` <span class="small muted" style="font-weight:400">(you)</span>` : ""}</b>${u.title ? `<small>${esc(u.title)}</small>` : ""}</td>
        <td class="mono small">${esc(u.username)}</td>
        <td><select class="select" data-f="role" style="width:110px;height:32px" ${u.username === ME.username ? "disabled" : ""}><option value="owner" ${u.role === "owner" ? "selected" : ""}>Owner</option><option value="staff" ${u.role === "staff" ? "selected" : ""}>Staff</option></select></td>
        <td>${u.role === "owner" ? `<span class="small muted">Always</span>` : sw("ap-" + u.username, u.can_approve).replace('type="checkbox"', 'type="checkbox" data-f="can_approve"')}</td>
        <td>${u.username === ME.username ? `<span class="small muted">Yes</span>` : sw("ac-" + u.username, u.active).replace('type="checkbox"', 'type="checkbox" data-f="active"')}</td>
        <td class="num" style="white-space:nowrap"><button class="btn sm" data-pw>Reset password</button>${u.username === ME.username ? "" : `<button class="btn ghost sm danger" data-del title="Remove">${icon("x")}</button>`}</td></tr>`).join("")}</tbody></table>
      <div class="hr"></div><h4 style="margin:14px 0 10px">Add a team member</h4>
      <div class="grid3"><div class="field"><label class="f">Name</label><input class="input" id="nn" placeholder="e.g. Vikas Kumar"></div>
        <div class="field"><label class="f">Username</label><input class="input" id="nu" placeholder="e.g. vikas" autocomplete="off"></div>
        <div class="field"><label class="f">Job title (optional)</label><input class="input" id="nt" placeholder="e.g. Counter staff"></div></div>
      <div class="grid3"><div class="field"><label class="f">Role</label><select class="select" id="nr"><option value="staff">Staff</option><option value="owner">Owner</option></select></div>
        <div class="field"><label class="f">First password (they can change it)</label><input class="input" id="np" type="password" autocomplete="new-password" placeholder="At least 8 characters"></div>
        <div class="field"><label class="f">Can approve quotes</label><div style="padding-top:6px">${sw("na", false)}</div></div></div>
      <div id="terr"></div>
      <button class="btn primary" id="tadd">${icon("plus")}Add member</button>`, false);
    const rowUser = el => el.closest("tr").dataset.u;
    const putMember = async (u, body, msg) => {
      try { await api(`/api/team/${encodeURIComponent(u)}`, { method: "PUT", json: body }); toast(msg || "Saved"); }
      catch (e) { toast(e.message); }
      renderSettings();
    };
    $$("#spane [data-f]").forEach(el => el.onchange = () => putMember(rowUser(el), { [el.dataset.f]: el.type === "checkbox" ? el.checked : el.value }));
    $$("#spane [data-pw]").forEach(b => b.onclick = () => passwordModal(rowUser(b)));
    $$("#spane [data-del]").forEach(b => b.onclick = async () => {
      const u = rowUser(b);
      if (!confirm(`Remove ${u}? They won't be able to sign in. Their name stays on orders they handled.`)) return;
      try { await api(`/api/team/${encodeURIComponent(u)}`, { method: "DELETE" }); toast("Removed"); } catch (e) { toast(e.message); }
      renderSettings();
    });
    $("#tadd").onclick = async () => {
      try {
        await api("/api/team", { method: "POST", json: { name: $("#nn").value, username: $("#nu").value, title: $("#nt").value,
          role: $("#nr").value, password: $("#np").value, can_approve: $("#na").checked } });
        toast("Team member added. Give them their username and password."); renderSettings();
      } catch (e) { $("#terr").innerHTML = `<div class="err" style="margin:0 0 12px">${esc(e.message)}</div>`; }
    };
  } else if (SSEC === "stock") {
    pane.innerHTML = card("Inventory alerts", "When free stock falls below these levels, the product is flagged as low. You can set a level per product in Inventory.", `
      <div class="grid3"><div class="field"><label class="f">Plywood & laminate sheets</label><input class="input" id="ls" type="number" value="${s.inventory.low_stock_sheets}"></div>
      <div class="field"><label class="f">Everything else (pcs, metres…)</label><input class="input" id="lo" type="number" value="${s.inventory.low_stock_other}"></div></div>`);
    $("#ssave").onclick = () => save({ inventory: { low_stock_sheets: Number($("#ls").value), low_stock_other: Number($("#lo").value) } });
  }
}

function applyBusiness() {
  const s = META.settings;
  $("#store-name").textContent = s.business.name;
  $(".store .dot").textContent = s.business.name.split(/\s+/).slice(0, 2).map(w => w[0]).join("").toUpperCase();
}
const initials = n => (n || "?").split(/\s+/).filter(Boolean).map(w => w[0]).slice(0, 2).join("").toUpperCase();
const avatar = n => `<div class="avatar" style="width:26px;height:26px;font-size:11px">${esc(initials(n))}</div>`;
function applyMe() {
  $("#me-name").textContent = ME.name; $("#me-role").textContent = ME.title || (ME.role === "owner" ? "Owner" : "Staff");
  $("#me-av").textContent = initials(ME.name); $("#top-av").textContent = initials(ME.name);
  document.body.classList.toggle("staff", !isOwner());
}

// ------------------------------------------------------------------ sign-in, profile
function showAuth(state = {}) {
  document.body.classList.remove("booting");
  document.body.classList.add("signed-out");
  closeModal();
  const setup = state.setup_needed;
  const shop = esc(state.business || "your shop");
  $("#auth").innerHTML = `<form class="auth-card" id="authf" autocomplete="on">
    <div class="logo" style="padding:0 0 18px"><div class="logo-mark">${icon("sheets")}</div><span>PlyPilot</span></div>
    ${setup ? `<h2>Set up your owner login</h2><p class="muted small">First time here. Create the owner account for ${shop}. You can add your team after this.</p>
      <div class="field"><label class="f">Your name</label><input class="input" id="an" autocomplete="name" required></div>`
      : `<h2>Sign in</h2><p class="muted small">${shop}</p>`}
    <div class="field"><label class="f">Username</label><input class="input" id="au" autocomplete="username" autocapitalize="none" required></div>
    <div class="field"><label class="f">Password</label><input class="input" id="ap" type="password" autocomplete="${setup ? "new-password" : "current-password"}" required></div>
    ${setup ? `<div class="field"><label class="f">Confirm password</label><input class="input" id="ap2" type="password" autocomplete="new-password" required></div>` : ""}
    <div id="aerr2"></div>
    <button class="btn primary lg" style="width:100%;margin-top:6px" type="submit">${setup ? "Create owner login" : "Sign in"}</button>
    ${setup ? "" : `<p class="tiny muted" style="margin:14px 0 0;text-align:center">Forgot your password? Ask the shop owner to reset it in Settings › Team.</p>`}
  </form>`;
  $(setup ? "#an" : "#au").focus();
  $("#authf").onsubmit = async e => {
    e.preventDefault();
    const err = m => $("#aerr2").innerHTML = `<div class="err" style="margin:0 0 12px">${esc(m)}</div>`;
    try {
      let res;
      if (setup) {
        if ($("#ap").value !== $("#ap2").value) return err("The two passwords don't match");
        res = await api("/api/auth/setup", { method: "POST", json: { name: $("#an").value, username: $("#au").value, password: $("#ap").value } });
      } else res = await api("/api/auth/login", { method: "POST", json: { username: $("#au").value, password: $("#ap").value } });
      ME = res.user; $("#auth").innerHTML = ""; document.body.classList.remove("signed-out");
      start();
    } catch (ex) { err(ex.message); }
  };
}

async function signOut() {
  await api("/api/auth/logout", { method: "POST" }).catch(() => {});
  location.hash = "#/home"; location.reload();
}

function profileModal() {
  const m = openModal(`<div class="modal-h"><div><h3>Your profile</h3><p>Signed in as <span class="mono">${esc(ME.username)}</span> · ${ME.role === "owner" ? "Owner" : "Staff"}${ME.can_approve ? " · can approve quotes" : ""}</p></div><div class="sp"></div><button class="btn ghost sm" data-close>${icon("x")}</button></div>
    <div class="modal-b">
      <div class="field"><label class="f">Name shown on orders and approvals</label><input class="input" id="pn" value="${esc(ME.name)}"></div>
      <div class="hr"></div><h4 style="margin:14px 0 10px">Change password</h4>
      <div class="field"><label class="f">Current password</label><input class="input" id="pc" type="password" autocomplete="current-password"></div>
      <div class="grid2"><div class="field"><label class="f">New password</label><input class="input" id="pn1" type="password" autocomplete="new-password" placeholder="At least 8 characters"></div>
        <div class="field"><label class="f">Confirm new password</label><input class="input" id="pn2" type="password" autocomplete="new-password"></div></div>
      <p class="tiny muted" style="margin:0">Changing your password signs you out everywhere else.</p>
      <div id="perr"></div>
    </div>
    <div class="modal-f"><button class="btn ghost danger" id="pout">${icon("x")}Sign out</button><div class="sp"></div><button class="btn" data-close>Cancel</button><button class="btn primary" id="psv">${icon("save")}Save</button></div>`);
  $$("[data-close]", m).forEach(b => b.onclick = closeModal);
  $("#pout").onclick = signOut;
  $("#psv").onclick = async () => {
    const body = { name: $("#pn").value };
    if ($("#pn1").value || $("#pc").value) {
      if ($("#pn1").value !== $("#pn2").value) { $("#perr").innerHTML = `<div class="err">The new passwords don't match</div>`; return; }
      Object.assign(body, { current_password: $("#pc").value, new_password: $("#pn1").value });
    }
    try { ME = (await api("/api/auth/me", { method: "PUT", json: body })).user; applyMe(); closeModal(); toast("Profile saved"); }
    catch (e) { $("#perr").innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  };
}

function passwordModal(username) {
  const m = openModal(`<div class="modal-h"><div><h3>Reset password for ${esc(username)}</h3><p>They'll be signed out and must use the new password. Tell it to them in person.</p></div></div>
    <div class="modal-b"><div class="field" style="margin:0"><label class="f">New password</label><input class="input" id="rp" type="password" autocomplete="new-password" placeholder="At least 8 characters"></div><div id="rerr"></div></div>
    <div class="modal-f"><div class="sp"></div><button class="btn" data-close>Cancel</button><button class="btn primary" id="rsv">Set password</button></div>`);
  $$("[data-close]", m).forEach(b => b.onclick = closeModal);
  $("#rp").focus();
  $("#rsv").onclick = async () => {
    try { await api(`/api/team/${encodeURIComponent(username)}`, { method: "PUT", json: { password: $("#rp").value } }); closeModal(); toast("Password reset"); }
    catch (e) { $("#rerr").innerHTML = `<div class="err">${esc(e.message)}</div>`; }
  };
}
$(".me").onclick = profileModal;
$("#top-av").onclick = profileModal;

// ------------------------------------------------------------------ boot
async function start() {
  document.body.classList.remove("booting");
  applyMe();
  META = await api("/api/meta");
  await loadCatalogue();
  applyBusiness();
  const live = META.sie_mode === "sie";
  $("#sie-dot").classList.toggle("off", !live);
  $("#sie-label").textContent = live ? "Powered by SIE" : "Powered by SIE · offline";
  const st = META.storage || {};
  $("#data-label").textContent = st.backend === "postgres" ? "Live shop data" : st.configured ? "Database offline · local files" : "Demo data";
  $("#data-dot").classList.toggle("off", st.backend !== "postgres");
  $("#data-row").title = st.backend === "postgres" ? "Products and stock come from your billing database; orders are saved there too"
    : st.error ? `Couldn't reach the database (${st.error}). Using local files.` : "Set DATABASE_URL in .env to use your shop's database";
  if (!location.hash) location.hash = "#/home"; else route();
}

(async function init() {
  let st;
  try { st = await api("/api/auth/state"); }
  catch (e) {
    document.body.classList.remove("booting"); document.body.classList.add("signed-out");
    $("#auth").innerHTML = `<div class="auth-card"><div class="logo" style="padding:0 0 18px"><div class="logo-mark">${icon("sheets")}</div><span>PlyPilot</span></div>
      <h2>Can't reach the shop database</h2><p class="muted small">${esc(e.message)}</p>
      <button class="btn primary lg" style="width:100%" onclick="location.reload()">Try again</button></div>`;
    return;
  }
  if (!st.user) return showAuth(st);
  ME = st.user;
  start();
})();
