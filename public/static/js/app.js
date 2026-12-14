/* Smart Karhutla Indonesia — kontroler frontend utama. */
"use strict";

const TAB_TITLES = {
  overview: "Ringkasan", map: "Peta", reports: "Laporan & riwayat", regions: "Wilayah terdampak", patrol: "Jadwal patroli", iot: "Sensor IoT Virtual", lab: "Lab struktur data",
};
let presentationMode = false;
let currentTab = null;
let reportView = "queue";
const openNodes = new Set();
let treeSeeded = false;
const CAN_EDIT = USER_ROLE === "admin" || USER_ROLE === "relawan";

async function apiFetch(url, options = {}) {
  const res = await fetch(url, { cache: "no-store", headers: { "Content-Type": "application/json" }, ...options });
  let data = {};
  try { data = await res.json(); } catch (e) { /* respons bukan JSON */ }
  if (res.status === 401) { location.href = "/login"; throw new Error("Sesi berakhir, silakan masuk lagi."); }
  if (!res.ok) throw new Error(data.error || "Terjadi kesalahan pada server.");
  return data;
}

/* ---------- Mode presentasi ---------- */
function applyPresentationMode(on) {
  presentationMode = USER_ROLE === "admin" && Boolean(on);
  document.querySelectorAll(".pres-only").forEach((el) => { el.hidden = !presentationMode; });
  const sw = document.getElementById("pres-toggle");
  if (sw) sw.setAttribute("aria-checked", presentationMode);
  requestAnimationFrame(movePill);
}
function togglePresentationMode() {
  const next = !presentationMode;
  try { localStorage.setItem("karhutla_pres_mode", next ? "1" : "0"); } catch (e) {}
  applyPresentationMode(next);
  if (!next && currentTab === "lab") switchTab("overview");
  showToast(next ? "Mode presentasi aktif: label struktur data ditampilkan." : "Mode operasional: tampilan bersih untuk pengguna.", "info");
}

/* ---------- Navigasi ---------- */
function movePill() {
  const pill = document.getElementById("nav-pill"), a = document.querySelector('.nav-item[aria-current="page"]');
  if (!pill || !a || !a.offsetWidth) { if (pill) pill.style.opacity = 0; return; }
  pill.style.opacity = 1;
  pill.style.width = a.offsetWidth + "px"; pill.style.height = a.offsetHeight + "px";
  pill.style.transform = `translate(${a.offsetLeft}px, ${a.offsetTop}px)`;
}
function switchTab(name) {
  if (!document.getElementById("tab-" + name)) name = "overview";
  if (name !== "map" && typeof reportMode !== "undefined" && reportMode) exitReportMode(true);
  document.querySelectorAll(".tab-panel").forEach((p) => {
    const on = p.id === "tab-" + name;
    p.hidden = !on;
    if (on) { p.style.animation = "none"; void p.offsetWidth; p.style.animation = ""; replay(p); }
  });
  document.querySelectorAll(".nav-item").forEach((b) => { if (b.dataset.tab === name) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
  document.getElementById("page-title").textContent = TAB_TITLES[name] || "";
  currentTab = name;
  try { history.replaceState(null, "", "#" + name); } catch (e) {}
  window.scrollTo({ top: 0 });
  movePill();
  if (name === "overview") loadOverview();
  if (name === "map") onMapShown();
  if (name === "reports") loadReports();
  if (name === "regions") loadRegions();
  if (name === "patrol") loadPatrols();
  if (name === "iot") loadIotNodes();
  if (name === "lab") loadLabState();
}

/* ---------- Badge antrean di navigasi ---------- */
async function refreshBadges() {
  try {
    const ov = await apiFetch("/api/overview");
    const c = document.getElementById("nav-count");
    c.textContent = ov.queued_reports_count; c.hidden = !ov.queued_reports_count;
    return ov;
  } catch (e) { return null; }
}

/* ---------- 1. Ringkasan ---------- */
const sevIcon = { Rendah: "i-flag", Sedang: "i-flag", Tinggi: "i-flame", Kritis: "i-flame" };
function flattenTree(n, out = []) { out.push(n); (n.children || []).forEach((c) => flattenTree(c, out)); return out; }

async function loadOverview() {
  try {
    const [ov, rg] = await Promise.all([apiFetch("/api/overview"), apiFetch("/api/regions")]);
    animateNumber(document.getElementById("kpi-burned"), ov.total_burned_ha_recursive, { decimals: 1 });
    animateNumber(document.getElementById("kpi-hotspots"), ov.total_hotspots_recursive);
    animateNumber(document.getElementById("kpi-queue"), ov.queued_reports_count);
    animateNumber(document.getElementById("kpi-patrol"), ov.patrol_units_count);
    const c = document.getElementById("nav-count"); c.textContent = ov.queued_reports_count; c.hidden = !ov.queued_reports_count;

    const provs = rg.tree ? flattenTree(rg.tree).filter((n) => n.level === "Provinsi" && n.subtree_burned_ha > 0).sort((a, b) => b.subtree_burned_ha - a.subtree_burned_ha) : [];
    animateNumber(document.getElementById("kpi-prov"), provs.length);
    const max = provs.length ? provs[0].subtree_burned_ha : 1;
    const rank = document.getElementById("rank-list");
    rank.innerHTML = provs.slice(0, 5).map((p, i) => `
      <div class="rank-row"><span class="name" title="${esc(p.name)}">${esc(p.name)}</span><div class="bar"><i data-w="${(p.subtree_burned_ha / max) * 100}" style="--i:${i}"></i></div><span class="val">${p.subtree_burned_ha.toLocaleString("id-ID", { maximumFractionDigits: 1 })} ha</span></div>`).join("")
      || '<div class="empty"><span>Belum ada data wilayah terdampak.</span></div>';
    requestAnimationFrame(() => requestAnimationFrame(() => rank.querySelectorAll(".bar i").forEach((b) => { b.style.width = b.dataset.w + "%"; })));

    const list = document.getElementById("overview-reports");
    list.innerHTML = ov.all_reports.slice(0, 5).map((r) => `
      <div class="row-item">
        <div class="sev-ic" data-sev="${esc(r.severity)}"><svg class="ic"><use href="#${sevIcon[r.severity] || "i-flag"}"/></svg></div>
        <div class="row-main"><div class="row-title">${esc(r.location_name)}</div>
          <div class="row-sub"><span>${esc(r.province)}</span><span class="faint">${esc(timeAgo(r.created_at))}</span></div></div>
        <span class="badge" data-sev="${esc(r.severity)}">${esc(r.severity)}</span>
      </div>`).join("") || '<div class="empty"><span>Belum ada laporan.</span></div>';
  } catch (err) { showToast(err.message, true); }
}

/* ---------- 3. Laporan & riwayat ---------- */
function setReportView(v) { reportView = v; Seg.select(document.getElementById("report-seg"), v); loadReports(); }

function statusBadge(s) {
  const map = { queued: ["Menunggu", "line"], verified: ["Terverifikasi", "ok"], resolved: ["Selesai", "pine"] };
  const [t, c] = map[s] || [s, "line"];
  return `<span class="badge ${c}">${esc(t)}</span>`;
}
function formatReportDesc(desc) {
  return esc(desc).replace(/[ \t]*(?:\r?\n)?[ \t]*(?=Terlihat:)/i, "\n").trim();
}
function reportCard(r, front, i) {
  return `<article id="report-card-${Number(r.id)}" class="card report ${front ? "front" : ""} reveal" data-sev="${esc(r.severity)}" style="--i:${i}">
    <div class="report-top"><div style="min-width:0"><h4>${esc(r.location_name)}</h4><div class="muted" style="font-size:13px">${esc(r.province)}</div></div>
      <span class="badge" data-sev="${esc(r.severity)}" style="flex:none"><span class="sdot"></span>${esc(r.severity)}</span></div>
    <p>${formatReportDesc(r.description)}</p>
    <div class="report-meta"><span><svg class="ic"><use href="#i-user"/></svg>${esc(r.reporter_name)}</span><span><svg class="ic"><use href="#i-clock"/></svg>${esc(timeAgo(r.created_at))}</span>
      ${statusBadge(r.status)}${front ? '<span class="badge pine">Diproses berikutnya</span>' : ""}${r.recommended_posko ? `<span class="badge line">Rekomendasi: ${esc(r.recommended_posko.name.split(",")[0])}${r.recommended_posko.distance_km != null ? ` (${r.recommended_posko.distance_km} km)` : ""}</span>` : ""}</div>
    <div class="report-actions">
      ${CAN_EDIT && r.status === "queued" ? `<button type="button" class="btn btn-primary sm" onclick="verifyReportById(${Number(r.id)}, this)"><span class="btn-label"><svg class="ic sm"><use href="#i-check"/></svg>Verifikasi</span><span class="btn-state"><span class="spinner st-spin"></span><span class="st-done"><svg class="ic"><use href="#i-check"/></svg></span></span></button>` : ""}
      ${CAN_EDIT && r.recommended_posko && r.lat != null ? `<button type="button" class="btn btn-pine-tonal sm" onclick="dispatchUnitToReport(${Number(r.id)}, '${esc(r.recommended_posko.id)}')"><span class="btn-label"><svg class="ic sm"><use href="#i-route"/></svg>Kirim Unit</span></button>` : ""}
      ${r.lat != null ? `<button type="button" class="btn btn-tonal sm" onclick="focusReportOnMap(${Number(r.id)})"><span class="btn-label"><svg class="ic sm"><use href="#i-pin"/></svg>Lihat di peta</span></button>` : ""}
    </div>
  </article>`;
}
const actionIcon = { ENQUEUE_REPORT: "i-flag", DEQUEUE_VERIFY: "i-check", TOGGLE_EDGE: "i-route", ADD_REGION: "i-tree", INIT: "i-info" };

async function loadReports(btn) {
  try {
    if (btn) btnState(btn, "loading");
    const qv = document.getElementById("queue-search").value || "", sv = document.getElementById("stack-search").value || "";
    const [q, s] = await Promise.all([apiFetch(`/api/reports?q=${encodeURIComponent(reportView === "queue" ? qv : "")}`), apiFetch(`/api/stack?q=${encodeURIComponent(sv)}`)]);
    let list;
    if (reportView === "queue") list = q.queue;
    else { const k = qv.trim().toLowerCase(); list = q.all_reports.filter((r) => !k || (r.location_name + r.description + r.province + r.reporter_name).toLowerCase().includes(k)); }
    document.getElementById("queue-sub").textContent = reportView === "queue" ? `${q.queue_size} laporan menunggu verifikasi` : `${q.all_reports.length} laporan, semua status`;
    document.getElementById("queue-list").innerHTML = list.length
      ? list.map((r, i) => reportCard(r, reportView === "queue" && i === 0 && !qv, i)).join("")
      : `<div class="empty"><svg class="ic"><use href="#i-flag"/></svg><b>${reportView === "queue" ? "Antrean kosong" : "Tidak ada laporan"}</b><span>${reportView === "queue" ? "Semua laporan sudah diverifikasi." : "Coba kata kunci lain."}</span></div>`;
    document.getElementById("stack-list").innerHTML = s.items.length
      ? s.items.map((it, i) => `<div class="tl-item ${i === 0 ? "top" : ""} reveal" style="--i:${i}"><div class="tl-ic"><svg class="ic sm"><use href="#${actionIcon[it.action_type] || "i-info"}"/></svg></div>
          <div class="tl-body"><b>${esc(it.summary)}</b><p class="mono" style="font-size:11.5px">${esc(it.action_type)}${presentationMode && i === 0 ? " · TOP" : ""}</p><small>${esc(String(it.actor || "").split("@")[0])} · ${esc(timeAgo(it.created_at))}</small></div></div>`).join("")
      : `<div class="empty"><svg class="ic"><use href="#i-clock"/></svg><span>Belum ada aktivitas.</span></div>`;
    const c = document.getElementById("nav-count"); c.textContent = q.queue_size; c.hidden = !q.queue_size;
    const verifyBtn = document.getElementById("btn-verify"); if (verifyBtn) verifyBtn.disabled = (q.queue_size === 0);
    const redoBtn = document.getElementById("btn-redo"); if (redoBtn) redoBtn.disabled = !(s.redo_size > 0);
    if (btn) btnState(btn, "done");
  } catch (err) { if (btn) btnState(btn, null); showToast(err.message, true); }
}
async function openReportById(id) {
  reportView = "all";
  const seg = document.getElementById("report-seg");
  if (seg) Seg.select(seg, "all");
  const qs = document.getElementById("queue-search");
  if (qs) qs.value = "";
  switchTab("reports");
  await loadReports();
  const card = document.getElementById(`report-card-${Number(id)}`);
  if (card) {
    card.scrollIntoView({ behavior: "smooth", block: "center" });
    card.classList.add("highlight");
    setTimeout(() => card.classList.remove("highlight"), 2400);
  } else {
    showToast("Laporan tidak ditemukan.", "info");
  }
}
async function processNextReport() {
  const btn = document.getElementById("btn-verify");
  try { btnState(btn, "loading"); const res = await apiFetch("/api/reports/process", { method: "POST" }); btnState(btn, "done"); showToast(res.message); loadReports(); }
  catch (err) { btnState(btn, null); showToast(err.message, true); }
}
async function verifyReportById(id, btn) {
  try { btnState(btn, "loading"); const res = await apiFetch(`/api/reports/${id}/verify`, { method: "POST" }); btnState(btn, "done"); showToast(res.message); loadReports(); }
  catch (err) { btnState(btn, null); showToast(err.message, true); }
}
async function undoLastAction() {
  const btn = document.getElementById("btn-undo");
  try { btnState(btn, "loading"); const res = await apiFetch("/api/undo", { method: "POST" }); btnState(btn, "done"); showToast(res.message); loadReports(); }
  catch (err) { btnState(btn, null); showToast(err.message, true); }
}
async function redoLastAction() {
  const btn = document.getElementById("btn-redo");
  try { btnState(btn, "loading"); const res = await apiFetch("/api/redo", { method: "POST" }); btnState(btn, "done"); showToast(res.message); loadReports(); }
  catch (err) { btnState(btn, null); showToast(err.message, true); }
}

/* ---------- 4. Wilayah (pohon yang bisa dilipat) ---------- */
function regionBadge(s) {
  const k = { Kritis: "Kritis", Tinggi: "Tinggi", Waspada: "Sedang", Sedang: "Sedang", Rendah: "Rendah", Normal: "Rendah" }[s];
  if (k) return `<span class="badge" data-sev="${k}">${esc(s)}</span>`;
  return `<span class="badge ember">${esc(s)}</span>`;
}
function treeHTML(node, parentTotal, hits, searching, depth = 0) {
  const kids = node.children || [], open = openNodes.has(node.id) || searching;
  const pct = parentTotal > 0 ? Math.max(node.subtree_burned_ha > 0 ? 3 : 0, (node.subtree_burned_ha / parentTotal) * 100) : 0;
  const canDelete = USER_ROLE === "admin" && node.id !== 1;
  return `<div class="tnode ${hits.has(node.id) ? "hit" : ""}" data-id="${node.id}" data-open="${open && kids.length ? "true" : "false"}">
    <div class="trow">
      <button type="button" class="disc ${kids.length ? "" : "leaf"}" onclick="toggleNode(${node.id}, this)" aria-label="Buka atau tutup ${esc(node.name)}" aria-expanded="${open}"><svg class="ic"><use href="#i-chev-r"/></svg></button>
      <div class="tmain">
        <div class="tname"><span class="name">${esc(node.name)}</span><span class="level-chip">${esc(node.level)}</span></div>
        <div class="tsub"><div class="bar"><i style="width:${pct}%"></i></div><span class="num">${node.subtree_burned_ha.toLocaleString("id-ID", { maximumFractionDigits: 1 })} ha · ${node.subtree_hotspots} titik</span></div>
      </div>
      ${regionBadge(node.status)}
      ${canDelete ? `<button type="button" class="icon-btn" style="width:32px;height:32px" onclick="deleteRegion(${node.id}, '${esc(node.name).replace(/'/g, "&#39;")}')" aria-label="Hapus ${esc(node.name)}"><svg class="ic sm"><use href="#i-trash"/></svg></button>` : ""}
    </div>
    ${kids.length ? `<div class="tkids"><div class="tkids-in">${kids.map((c) => treeHTML(c, node.subtree_burned_ha, hits, searching, depth + 1)).join("")}</div></div>` : ""}
  </div>`;
}
function toggleNode(id, btn) {
  const el = btn.closest(".tnode"), open = el.dataset.open !== "true";
  el.dataset.open = open; btn.setAttribute("aria-expanded", open);
  open ? openNodes.add(id) : openNodes.delete(id);
}
async function loadRegions() {
  try {
    const kw = (document.getElementById("tree-search").value || "").trim();
    const data = await apiFetch(`/api/regions?q=${encodeURIComponent(kw)}`);
    if (!treeSeeded && data.tree) { flattenTree(data.tree).forEach((n) => { if (n.level === "Negara" || n.level === "Pulau") openNodes.add(n.id); }); treeSeeded = true; }
    const hits = new Set((data.search_results || []).map((r) => r.id));
    document.getElementById("tree-container").innerHTML = data.tree ? treeHTML(data.tree, data.tree.subtree_burned_ha, hits, Boolean(kw)) : '<div class="empty"><span>Pohon wilayah kosong.</span></div>';
    const box = document.getElementById("tree-search-results");
    if (kw) { box.hidden = false; box.innerHTML = `<span><b>${data.search_results.length} hasil</b> ${data.search_results.length ? "· " + esc(data.search_results.map((r) => r.name).join(", ")) : "· tidak ditemukan"}</span>`; } else box.hidden = true;
    const ps = document.getElementById("reg-parent");
    if (ps) { const prev = ps.value; ps.innerHTML = data.preorder.map((n) => `<option value="${n.id}">${"– ".repeat(n.depth)}${esc(n.name)}</option>`).join(""); if (prev) ps.value = prev; }
    document.getElementById("tree-preorder").innerHTML = data.preorder.map((n, i) => `<div class="cell" style="padding-left:${11 + n.depth * 14}px;animation-delay:${i * 18}ms">${esc(n.name)} <span class="faint">(${n.subtree_burned_ha} ha)</span></div>`).join("");
  } catch (err) { showToast(err.message, true); }
}
async function addRegion() {
  const btn = document.getElementById("btn-addreg");
  try {
    btnState(btn, "loading");
    const payload = { parent_id: document.getElementById("reg-parent").value, name: document.getElementById("reg-name").value, level: document.getElementById("reg-level").value,
      status: document.getElementById("reg-status").value, burned_area_ha: document.getElementById("reg-area").value, hotspot_count: document.getElementById("reg-hotspots").value };
    const res = await apiFetch("/api/regions", { method: "POST", body: JSON.stringify(payload) });
    btnState(btn, "done"); showToast(res.message);
    openNodes.add(Number(payload.parent_id));
    document.getElementById("reg-name").value = ""; loadRegions();
  } catch (err) { btnState(btn, null); showToast(err.message, true); }
}
async function deleteRegion(id, name) {
  if (!confirm(`Hapus "${name}" beserta seluruh sub-wilayahnya?`)) return;
  try { const res = await apiFetch(`/api/regions/${id}`, { method: "DELETE" }); showToast(res.message); loadRegions(); }
  catch (err) { showToast(err.message, true); }
}
function goToMapReport() {
  switchTab("map");
  setTimeout(() => { if (typeof startReport === "function") startReport(); }, 180);
}

/* ---------- 5. Patroli ---------- */
async function loadPatrols(btn) {
  try {
    if (btn) btnState(btn, "loading");
    const kw = encodeURIComponent(document.getElementById("patrol-search").value || "");
    const data = await apiFetch(`/api/patrols?q=${kw}`);
    const clk = document.getElementById("patrol-clock");
    if (clk && data.server_time_wib) clk.textContent = `Real-time · ${data.server_time_wib}`;
    if (!data.items.length) {
      const hasKw = Boolean((document.getElementById("patrol-search").value || "").trim());
      document.getElementById("patrol-list").innerHTML = hasKw
        ? '<div class="empty" style="grid-column:1/-1"><svg class="ic"><use href="#i-search"/></svg><b>Tidak ada jadwal yang cocok</b><span>Coba kata kunci unit, wilayah, atau provinsi lain.</span></div>'
        : '<div class="empty" style="grid-column:1/-1"><svg class="ic"><use href="#i-shield"/></svg><b>Belum ada jadwal</b><span>Tambahkan unit patroli pertama.</span></div>';
      if (btn) btnState(btn, "done");
      return;
    }
    const groups = new Map();
    data.items.forEach((p) => {
      const prov = p.province || "Lainnya";
      if (!groups.has(prov)) groups.set(prov, []);
      groups.get(prov).push(p);
    });
    let html = "", idx = 0;
    for (const [prov, items] of groups.entries()) {
      const activeCount = items.filter((x) => x.is_realtime_active).length;
      html += `<div style="grid-column:1/-1;display:flex;align-items:center;justify-content:space-between;gap:8px;padding-top:6px;border-bottom:1px solid var(--border);padding-bottom:6px">
        <strong style="font-size:14px">${esc(prov)}</strong>
        <span class="badge ${activeCount ? "ok" : "line"}">${activeCount ? `${activeCount} sedang bertugas` : `${items.length} unit siaga`}</span>
      </div>`;
      html += items.map((p) => {
        const i = idx++;
        const active = !!p.is_realtime_active;
        const badge = active
          ? '<span class="now-badge"><span class="dot live"></span>Bertugas</span>'
          : (p.is_current ? '<span class="badge pine">Giliran</span>' : `<span class="badge ok">${esc(p.status)}</span>`);
        return `<article class="card patrol ${active || p.is_current ? "active" : ""} reveal" style="--i:${i}">
          <div class="patrol-top"><h4>${esc(p.unit_name)}</h4>${badge}</div>
          <dl>
            <div><dt><svg class="ic"><use href="#i-pin"/></svg></dt><dd>${esc(p.area_target)}</dd></div>
            <div><dt><svg class="ic"><use href="#i-clock"/></svg></dt><dd class="mono" style="font-size:12.5px">${esc(p.schedule_time)}</dd></div>
            <div><dt><svg class="ic"><use href="#i-user"/></svg></dt><dd>${esc(p.personnel_count)} personel</dd></div>
            <div><dt><svg class="ic"><use href="#i-shield"/></svg></dt><dd>${esc(p.equipment)}</dd></div>
          </dl>
          ${CAN_EDIT ? `<div><button type="button" class="btn btn-danger sm" onclick="deletePatrol(${Number(p.id)})"><span class="btn-label"><svg class="ic sm"><use href="#i-trash"/></svg>Hapus</span></button></div>` : ""}
        </article>`;
      }).join("");
    }
    document.getElementById("patrol-list").innerHTML = html;
    if (btn) btnState(btn, "done");
  } catch (err) { if (btn) btnState(btn, null); showToast(err.message, true); }
}
async function addPatrol() {
  const btn = document.getElementById("btn-addpat");
  try {
    btnState(btn, "loading");
    const tStart = document.getElementById("pat-time-start")?.value || "08:00";
    const tEnd = document.getElementById("pat-time-end")?.value || "14:00";
    const payload = { unit_name: document.getElementById("pat-unit").value, area_target: document.getElementById("pat-area").value, schedule_time: `${tStart} - ${tEnd} WIB`,
      equipment: document.getElementById("pat-equip").value, position: document.getElementById("pat-pos").value };
    const res = await apiFetch("/api/patrols", { method: "POST", body: JSON.stringify(payload) });
    btnState(btn, "done"); showToast(res.message);
    document.getElementById("pat-unit").value = ""; document.getElementById("pat-area").value = ""; loadPatrols();
  } catch (err) { btnState(btn, null); showToast(err.message, true); }
}
async function nextPatrolRepeat() {
  const btn = document.getElementById("btn-next");
  try { btnState(btn, "loading"); const res = await apiFetch("/api/patrols/next", { method: "POST" }); btnState(btn, "done"); showToast(res.message, "info"); loadPatrols(); }
  catch (err) { btnState(btn, null); showToast(err.message, true); }
}
async function deletePatrol(id) {
  try { const res = await apiFetch(`/api/patrols/${id}`, { method: "DELETE" }); showToast(res.message); loadPatrols(); }
  catch (err) { showToast(err.message, true); }
}

/* ---------- 6. Lab struktur data ---------- */
const cell = (t, cur) => `<div class="cell ${cur ? "cur" : ""}">${t}</div>`;
let labBaseTreeHtml = "";
let labBaseGraphHtml = "";
async function loadLabState() {
  try {
    const d = await apiFetch("/api/lab/state");
    document.getElementById("lab-stack-view").innerHTML = d.stack.map((x, i) => cell((i === 0 ? "TOP → " : "") + esc(x.label))).join("") || cell("Kosong");
    document.getElementById("lab-queue-view").innerHTML = d.queue.map((x, i) => cell((i === 0 ? "FRONT → " : "") + esc(x.label))).join("") || cell("Kosong");
    document.getElementById("lab-ll-view").innerHTML = d.linked_list.map((x) => cell(`[#${esc(x.id)}] ${esc(x.label)} ${x.is_current ? "← CUR" : ""}`, x.is_current)).join("") || cell("Kosong");
    labBaseTreeHtml = cell(`Total luas rekursif: <b>${esc(d.tree_total_area)} ha</b>`) + cell(`Preorder: ${esc(d.tree_preorder.map((n) => n.name).join(" → "))}`);
    labBaseGraphHtml = cell(`Simpul: ${esc(d.graph.nodes.map((n) => `${n.id} (${n.name})`).join(", "))}`) + cell(`Sisi: ${esc(d.graph.edges.map((e) => `${e.src}↔${e.dst} (${e.distance_km}km)`).join(", "))}`);
    document.getElementById("lab-tree-view").innerHTML = labBaseTreeHtml;
    document.getElementById("lab-graph-view").innerHTML = labBaseGraphHtml;
  } catch (err) { showToast(err.message, true); }
}
async function labAction(structure, op, inputId = null) {
  try {
    const value = inputId ? document.getElementById(inputId).value : "";
    const res = await apiFetch("/api/lab/action", { method: "POST", body: JSON.stringify({ structure, op, value }) });
    document.getElementById("lab-output").textContent = res.result;
    if (inputId) document.getElementById(inputId).value = "";
    if (structure === "stack" && Array.isArray(res.items)) {
      document.getElementById("lab-stack-view").innerHTML = res.items.map((x, i) => cell((i === 0 ? "TOP → " : "") + esc(x.label))).join("") || cell("Kosong");
    } else if (structure === "queue" && Array.isArray(res.items)) {
      document.getElementById("lab-queue-view").innerHTML = res.items.map((x, i) => cell((i === 0 ? "FRONT → " : "") + esc(x.label))).join("") || cell("Kosong");
    } else if (structure === "linked_list" && Array.isArray(res.items)) {
      document.getElementById("lab-ll-view").innerHTML = res.items.map((x) => cell(`[#${esc(x.id)}] ${esc(x.label)} ${x.is_current ? "← CUR" : ""}`, x.is_current)).join("") || cell("Kosong");
    } else if (structure === "tree") {
      let extra = "";
      if (op === "search" && Array.isArray(res.matches)) {
        extra = res.matches.length
          ? res.matches.map((m) => cell(`Hasil: <b>${esc(m.name)}</b> (${esc(m.level)} · ${esc(m.burned_area_ha)} ha)`, true)).join("")
          : cell("Hasil: Tidak ditemukan simpul yang cocok", true);
      } else if (Array.isArray(res.order)) {
        const label = op === "level_order" ? "Level-order" : "Preorder";
        extra = cell(`${label}: <b>${esc(res.order.map((n) => n.name).join(" → "))}</b>`, true);
      }
      document.getElementById("lab-tree-view").innerHTML = extra + labBaseTreeHtml;
    } else {
      loadLabState();
    }
  } catch (err) { showToast(err.message, true); }
}
async function labGraphOp(op) {
  try {
    const res = await apiFetch("/api/lab/action", { method: "POST", body: JSON.stringify({ structure: "graph", op, start: "A", end: "C" }) });
    document.getElementById("lab-output").textContent = res.result;
    document.getElementById("lab-graph-view").innerHTML = cell(`<b>${esc(res.result)}</b>`, true) + labBaseGraphHtml;
    showToast(res.result, "info");
  }
  catch (err) { showToast(err.message, true); }
}
async function resetLab() {
  try { const res = await apiFetch("/api/lab/reset", { method: "POST" }); document.getElementById("lab-output").textContent = res.message; loadLabState(); }
  catch (err) { showToast(err.message, true); }
}

/* ---------- 7. Sensor Virtual IoT (ESP32 + Diorama) ---------- */
let iotPreset = "Normal";
let iotShowPower = true;
const IOT_COMPONENTS = {
  esp32: {
    title: "ESP32 DevKit V1 (30-Pin ESP-WROOM-32)", tag: "Kontroler Utama",
    desc: "Mikrokontroler utama yang membaca seluruh sensor secara periodik, mengemas payload JSON telemetri, mengirimkannya melalui modul LoRa SX1278 ke Gateway Posko, serta mengendalikan OLED dan Buzzer lokal.",
    pins: "3.3V Logic · ADC1 (G34, G35) · VSPI (G5, G18, G19, G23) · I2C (G21, G22)",
  },
  mq: {
    title: "Sensor Gas & Asap MQ-2 / MQ-7", tag: "Deteksi Asap CO",
    desc: "Mendeteksi konsentrasi gas mudah terbakar dan karbon monoksida (CO) akibat kebakaran gambut dalam satuan ppm.",
    pins: "VCC → 5V · GND → GND · A0 → GPIO 34 (ADC1 Analog)",
  },
  soil: {
    title: "Capacitive Soil Moisture Sensor v1.2", tag: "Kelembapan Tanah",
    desc: "Mengukur kadar air lapisan tanah gambut (%). Tanah yang sangat kering (< 25%) menandakan kerentanan tinggi terhadap kebakaran bawah permukaan.",
    pins: "VCC → 3.3V · GND → GND · AOUT → GPIO 35 (ADC1 Analog)",
  },
  buzzer: {
    title: "Piezo Buzzer Lokal (Alarm Peringatan)", tag: "Aktuator Audio",
    desc: "Berbunyi otomatis saat suhu >= 45°C atau kadar asap CO >= 150 ppm sebagai peringatan dini di pos pantau.",
    pins: "VCC (+) → GPIO 25 (PWM) · GND (-) → GND",
  },
  solar: {
    title: "Panel Surya 5V + TP4056 + Baterai 18650", tag: "Catu Daya Off-Grid",
    desc: "Menyuplai daya mandiri di area hutan tanpa jaringan listrik PLN melalui pengisian baterai lithium 18650.",
    pins: "Solar IN → TP4056 (5V) → Battery 18650 (3.7V) → Regulator 3.3V/5V",
  },
  lora: {
    title: "Modul Transceiver LoRa SX1278 (Ra-02 433 MHz)", tag: "Komunikasi Jarak Jauh",
    desc: "Mengirimkan paket telemetri JSON ke Gateway Posko hingga jarak beberapa kilometer tanpa sinyal seluler.",
    pins: "NSS → G5 · SCK → G18 · MISO → G19 · MOSI → G23 (VSPI) · RST → G14",
  },
  oled: {
    title: "Layar OLED SSD1306 0.96\"", tag: "Display Lokal",
    desc: "Menampilkan pembacaan suhu, asap CO, dan status siaga langsung pada kotak node sensor di lapangan.",
    pins: "VCC → 3.3V · GND → GND · SDA → GPIO 21 · SCL → GPIO 22 (I2C)",
  },
  dht22: {
    title: "Sensor Suhu & Kelembapan Udara DHT22", tag: "Mikroklimat",
    desc: "Mengukur suhu permukaan (°C) dan kelembapan relatif udara (%) dengan akurasi tinggi pada rentang -40°C hingga 80°C.",
    pins: "VCC → 3.3V · DATA → GPIO 14 (1-Wire Digital) · GND → GND",
  },
};
function iotCompKey(e, key) {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    selectIotComponent(key);
  }
}
function selectIotComponent(key) {
  const c = IOT_COMPONENTS[key]; if (!c) return;
  document.querySelectorAll(".iot-comp").forEach((el) => {
    const active = el.dataset.comp === key;
    el.classList.toggle("is-selected", active);
    el.setAttribute("aria-pressed", String(active));
  });
  document.getElementById("iot-comp-title").textContent = c.title;
  document.getElementById("iot-comp-tag").textContent = c.tag;
  document.getElementById("iot-comp-desc").textContent = c.desc;
  document.getElementById("iot-comp-pins").textContent = c.pins;
}
function toggleIotPowerLines() {
  iotShowPower = !iotShowPower;
  const g = document.getElementById("iot-power-wires");
  const b = document.getElementById("btn-iot-power");
  if (g) g.style.opacity = iotShowPower ? "0.9" : "0.08";
  if (b) {
    b.textContent = `Jalur Daya: ${iotShowPower ? "Tampil" : "Sembunyi"}`;
    b.setAttribute("aria-pressed", String(iotShowPower));
  }
}
async function loadIotNodes() {
  try {
    const sel = document.getElementById("iot-node");
    if (sel && !sel.options.length) {
      const g = await apiFetch("/api/graph");
      sel.innerHTML = (g.nodes || []).map((n) => `<option value="${esc(n.id)}">${esc(n.name)} (${esc(n.id)})</option>`).join("");
    }
    updateIotPreview();
  } catch (err) { showToast(err.message, true); }
}
function applyIotPreset(name, temp, co, hum, soil) {
  iotPreset = name;
  document.querySelectorAll(".iot-presets [data-preset]").forEach((b) => b.classList.toggle("is-active", b.dataset.preset === name));
  document.getElementById("iot-temp").value = temp;
  document.getElementById("iot-co").value = co;
  document.getElementById("iot-hum").value = hum;
  document.getElementById("iot-soil").value = soil;
  updateIotPreview();
}
function updateIotPreview() {
  const sel = document.getElementById("iot-node");
  const node = sel?.value || "API_SEB";
  const nodeLabel = sel?.selectedOptions?.[0]?.textContent || node;
  const temp = Number(document.getElementById("iot-temp")?.value || 29);
  const co = Number(document.getElementById("iot-co")?.value || 35);
  const hum = Number(document.getElementById("iot-hum")?.value || 68);
  const soil = Number(document.getElementById("iot-soil")?.value || 54);
  ["temp", "co", "hum", "soil"].forEach((k, idx) => {
    const el = document.getElementById(`iot-${k}-v`);
    if (el) el.textContent = [temp, co, hum, soil][idx];
  });

  const isFire = temp >= 55 || co >= 300;
  const isSmoke = !isFire && (temp >= 45 || co >= 150);
  const isWarn = !isFire && !isSmoke && (temp >= 36 || co >= 80);
  const statLabel = isFire ? "KEBAKARAN AKTIF" : isSmoke ? "ASAP TEBAL" : isWarn ? "SIAGA" : "NORMAL / AMAN";

  const badge = document.getElementById("iot-status-badge");
  if (badge) {
    badge.textContent = statLabel;
    badge.className = `badge ${isFire ? "ember" : isSmoke || isWarn ? "" : "ok"}`;
    if (isSmoke || isWarn) badge.setAttribute("data-sev", isSmoke ? "Tinggi" : "Sedang");
    else badge.removeAttribute("data-sev");
  }

  // Update Skematik SVG labels
  const setTxt = (id, t) => { const el = document.getElementById(id); if (el) el.textContent = t; };
  setTxt("sch-mq-val", `${co} ppm CO`);
  setTxt("sch-soil-val", `${soil}% tanah`);
  setTxt("sch-buz-val", isFire || isSmoke ? "ALARM AKTIF!" : isWarn ? "SIAGA" : "STANDBY");
  setTxt("sch-dht-val", `${temp}°C · RH ${hum}%`);
  setTxt("sch-oled-l1", `TEMP: ${temp.toFixed(1)} C`);
  setTxt("sch-oled-l2", `STAT: ${isFire ? "BAHAYA!" : isSmoke ? "ASAP!" : isWarn ? "SIAGA" : "AMAN"}`);
  const buzDot = document.getElementById("sch-buz-dot");
  if (buzDot) buzDot.setAttribute("fill", isFire || isSmoke ? "#ef4444" : "#1e293b");

  // Update Diorama SVG visuals
  const skyTop = document.getElementById("dio-sky-top"), skyBot = document.getElementById("dio-sky-bot");
  if (skyTop && skyBot) {
    skyTop.setAttribute("stop-color", isFire ? "#450a0a" : isSmoke ? "#334155" : isWarn ? "#1e293b" : "#0f172a");
    skyBot.setAttribute("stop-color", isFire ? "#9a3412" : isSmoke ? "#64748b" : isWarn ? "#475569" : "#1e3a5f");
  }
  const smokeEl = document.getElementById("dio-smoke");
  if (smokeEl) smokeEl.setAttribute("opacity", Math.min(0.85, Math.max(0.05, co / 450)).toFixed(2));
  const fireEl = document.getElementById("dio-fire");
  if (fireEl) fireEl.setAttribute("opacity", isFire ? "0.95" : isSmoke ? "0.38" : "0");
  const soilEl = document.getElementById("dio-soil");
  if (soilEl) soilEl.setAttribute("fill", soil < 25 ? "#5c2d16" : soil < 45 ? "#4a3728" : "#293524");
  const beacon = document.getElementById("dio-beacon");
  if (beacon) beacon.setAttribute("fill", isFire ? "#ef4444" : isSmoke || isWarn ? "#f59e0b" : "#22c55e");
  setTxt("dio-hud-loc", `Visualisasi Lahan: ${nodeLabel.split("(")[0].trim()}`);
  setTxt("dio-hud-stat", `KONDISI: ${statLabel}`);
  const hudStat = document.getElementById("dio-hud-stat");
  if (hudStat) hudStat.setAttribute("fill", isFire ? "#fca5a5" : isSmoke || isWarn ? "#fde047" : "#6ee7b7");
  setTxt("dio-hud-metrics", `Tanah: ${soil}% · Udara: ${hum}% · Asap: ${co} ppm · Suhu: ${temp}°C`);

  const pre = document.getElementById("iot-json-preview");
  if (pre) {
    pre.textContent = JSON.stringify({ device: "ESP32-WROOM-32", radio: "LoRa-SX1278 (433MHz)", node_id: node, preset: iotPreset, temp_c: temp, co_ppm: co, humidity_pct: hum, soil_moisture_pct: soil }, null, 2);
  }
}
async function submitIotSimulation(forceAlert) {
  const btn = document.getElementById(forceAlert ? "btn-iot-alert" : "btn-iot-send");
  try {
    btnState(btn, "loading");
    const payload = {
      node_id: document.getElementById("iot-node")?.value || "API_SEB",
      preset: iotPreset,
      temp_c: Number(document.getElementById("iot-temp")?.value || 29),
      co_ppm: Number(document.getElementById("iot-co")?.value || 35),
      humidity_pct: Number(document.getElementById("iot-hum")?.value || 68),
      soil_moisture_pct: Number(document.getElementById("iot-soil")?.value || 54),
      trigger_report: forceAlert,
    };
    const res = await apiFetch("/api/iot/simulate", { method: "POST", body: JSON.stringify(payload) });
    btnState(btn, "done");
    showToast(res.message);
    refreshBadges();
  } catch (err) { btnState(btn, null); showToast(err.message, true); }
}

/* ---------- Mulai ---------- */
(function init() {
  const h = new Date().getHours(), first = String(USER_NAME).split(/[\s(]/)[0];
  const hello = h < 11 ? "Selamat pagi" : h < 15 ? "Selamat siang" : h < 18 ? "Selamat sore" : "Selamat malam";
  document.getElementById("greet").textContent = `${hello}, ${first}`;
  document.getElementById("today-line").textContent = new Date().toLocaleDateString("id-ID", { weekday: "long", day: "numeric", month: "long", year: "numeric" }) + " · kondisi karhutla di seluruh Indonesia";
  let pres = false; try { pres = localStorage.getItem("karhutla_pres_mode") === "1"; } catch (e) {}
  applyPresentationMode(pres);
  switchTab((location.hash || "").replace("#", "") || "overview");
  window.addEventListener("resize", movePill);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(movePill);
  window.addEventListener("hashchange", () => { const t = location.hash.replace("#", ""); if (t && t !== currentTab) switchTab(t); });
  if (CAN_EDIT) {
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) {
        if (e.key.toLowerCase() === "z" && !e.shiftKey) { e.preventDefault(); undoLastAction(); }
        if (e.key.toLowerCase() === "y" || (e.key.toLowerCase() === "z" && e.shiftKey)) { e.preventDefault(); redoLastAction(); }
      }
    });
  }
  setInterval(() => {
    if (document.hidden) return;
    const activeId = document.activeElement?.id || "";
    if (["queue-search", "stack-search", "patrol-search"].includes(activeId)) return;
    refreshBadges();
  }, 15000);
})();
