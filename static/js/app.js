// Main Frontend Controller for Smart Karhutla Kalimantan

const TAB_TITLES = {
  overview: "Ringkasan Operasional",
  graph: "Peta & Jalur Evakuasi Aman",
  queue_stack: "Laporan Kebakaran & Riwayat",
  tree: "Wilayah Terdampak Kalimantan",
  patrol: "Jadwal Patroli Lapangan",
  lab: "Lab Pengujian Interaktif Struktur Data",
};

let presentationMode = false;

function applyPresentationMode(enabled) {
  presentationMode = USER_ROLE === "admin" && Boolean(enabled);
  document.querySelectorAll(".pres-only").forEach((el) => {
    el.classList.toggle("hidden", !presentationMode);
  });
  const toggleEl = document.getElementById("pres-toggle");
  if (toggleEl) toggleEl.checked = presentationMode;
}

function togglePresentationMode(enabled) {
  localStorage.setItem("karhutla_pres_mode", enabled ? "1" : "0");
  applyPresentationMode(enabled);
  if (!enabled && !document.getElementById("tab-lab").classList.contains("hidden")) {
    switchTab("overview");
  }
  showToast(enabled ? "Mode Presentasi aktif: Struktur Data & SDGs ditampilkan." : "Mode Operasional aktif: Tampilan bersih untuk pengguna.");
}

function showToast(msg, isError = false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = `fixed bottom-5 right-5 z-50 max-w-sm px-4 py-3 rounded-lg text-xs font-medium shadow-lg border ${
    isError
      ? "bg-red-900 border-red-700 text-white"
      : "bg-slate-900 border-slate-800 text-white"
  }`;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 3500);
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.error || "Terjadi kesalahan pada server.");
  }
  return data;
}

function switchTab(tabName) {
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.add("hidden"));
  document.getElementById(`tab-${tabName}`).classList.remove("hidden");

  const titleEl = document.getElementById("page-title");
  if (titleEl && TAB_TITLES[tabName]) {
    titleEl.textContent = TAB_TITLES[tabName];
  }

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    const active = btn.dataset.tab === tabName;
    btn.classList.toggle("border-primary", active);
    btn.classList.toggle("text-primary", active);
    btn.classList.toggle("font-semibold", active);
    btn.classList.toggle("border-transparent", !active);
    btn.classList.toggle("text-slate-500", !active);
    btn.classList.toggle("hover:text-slate-900", !active);
  });

  if (tabName === "overview") loadOverview();
  if (tabName === "graph") loadGraph();
  if (tabName === "queue_stack") loadQueueAndStack();
  if (tabName === "tree") loadRegions();
  if (tabName === "patrol") loadPatrols();
  if (tabName === "lab") loadLabState();
}

// -------------------- 1. OVERVIEW --------------------
async function loadOverview() {
  try {
    const data = await apiFetch("/api/overview");
    document.getElementById("kpi-burned").textContent = `${data.total_burned_ha_recursive} ha`;
    document.getElementById("kpi-hotspots").textContent = data.total_hotspots_recursive;
    document.getElementById("kpi-queue").textContent = data.queued_reports_count;
    document.getElementById("kpi-patrol").textContent = data.patrol_units_count;

    const listEl = document.getElementById("overview-reports");
    listEl.innerHTML = data.all_reports
      .slice(0, 6)
      .map(
        (r) => `
      <div class="py-3 flex flex-wrap justify-between items-start gap-2">
        <div>
          <p class="font-semibold text-slate-900">#${r.id} ${r.location_name} <span class="font-normal text-slate-500">(${r.province})</span></p>
          <p class="text-slate-600 mt-0.5">${r.description}</p>
        </div>
        <div class="flex items-center gap-2 shrink-0">
          <span class="px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 font-medium">${r.severity}</span>
          <span class="px-2 py-0.5 rounded font-mono-tabular ${
            r.status === "queued"
              ? "bg-slate-100 text-slate-700 border border-slate-200"
              : "bg-emerald-50 text-emerald-700 border border-emerald-200"
          }">${r.status}</span>
        </div>
      </div>`
      )
      .join("");
  } catch (err) {
    showToast(err.message, true);
  }
}

// -------------------- 2. GRAPH & MAP --------------------
async function loadGraph() {
  try {
    const graphData = await apiFetch("/api/graph");
    renderGraphVisuals(graphData, currentHighlightedPath);

    const populateByType = (elId, nodeType, defaultId) => {
      const sel = document.getElementById(elId);
      if (!sel) return;
      const prev = sel.value || defaultId;
      const filtered = graphData.nodes.filter((n) => n.node_type === nodeType);
      sel.innerHTML = filtered.map((n) => `<option value="${n.id}">${n.name}</option>`).join("");
      if (filtered.some((n) => n.id === prev)) sel.value = prev;
    };

    populateByType("route-posko", "posko", "POSKO_PLK");
    populateByType("route-water", "water", "AIR_KAH");
    populateByType("route-hotspot", "hotspot", "API_SEB");
    populateByType("route-evacuation", "evacuation", "EVAK_PLK");

    const edgeEl = document.getElementById("edge-list");
    const canEdit = USER_ROLE === "admin" || USER_ROLE === "relawan";
    edgeEl.innerHTML = graphData.edges
      .map((e) => {
        const nextStatus = e.status === "open" ? "blocked" : "open";
        return `
        <div class="py-2 flex items-center justify-between gap-2">
          <span class="font-mono-tabular text-slate-700">${e.src} ↔ ${e.dst} <span class="text-slate-400">(${e.distance_km} km)</span></span>
          ${
            canEdit
              ? `<button type="button" onclick="toggleEdge('${e.src}', '${e.dst}', '${nextStatus}')" class="px-2 py-0.5 rounded text-[11px] font-mono-tabular font-medium ${
                  e.status === "open"
                    ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                    : "bg-red-50 text-red-700 border border-red-200"
                }">${e.status}</button>`
              : `<span class="text-slate-500 font-mono-tabular">${e.status}</span>`
          }
        </div>`;
      })
      .join("");

    if (leafletMap && mapMode === "leaflet") {
      setTimeout(() => leafletMap.invalidateSize(), 120);
    }
  } catch (err) {
    showToast(err.message, true);
  }
}

async function findRoute() {
  try {
    const posko = document.getElementById("route-posko").value;
    const water = document.getElementById("route-water").value;
    const hotspot = document.getElementById("route-hotspot").value;
    const evacuation = document.getElementById("route-evacuation").value;
    const waypoints = [posko, water, hotspot, evacuation].filter(Boolean).join(",");

    const res = await apiFetch(`/api/graph/route?waypoints=${encodeURIComponent(waypoints)}`);
    const d = res.dijkstra;
    const resultEl = document.getElementById("route-result");

    if (d.found) {
      renderGraphVisuals(currentGraphData, d.path);
      const legsHtml = (d.legs || [])
        .map(
          (leg, i) =>
            `<div class="flex justify-between text-[11px] text-slate-600"><span>Tahap ${i + 1}: ${leg.from} → ${leg.to}</span><span class="font-mono-tabular">${leg.distance_km} km</span></div>`
        )
        .join("");

      resultEl.innerHTML = `
        <div class="flex items-baseline justify-between">
          <span class="text-xl font-semibold font-mono-tabular text-slate-900">${d.total_distance_km} km</span>
          <span class="pres-only ${presentationMode ? "" : "hidden"} text-[11px] font-mono-tabular text-primary">Dijkstra 4-Tahap</span>
        </div>
        <div class="p-2 rounded bg-primary/5 border border-primary/20 text-primary font-mono-tabular text-[11px]">
          ${d.path.join(" → ")}
        </div>
        <div class="space-y-1 pt-1">${legsHtml}</div>
        <div class="pres-only ${presentationMode ? "" : "hidden"} text-[11px] text-slate-400 font-mono-tabular pt-1">BFS: ${res.bfs.join(" → ")}</div>
        <div class="pres-only ${presentationMode ? "" : "hidden"} text-[11px] text-slate-400 font-mono-tabular">DFS Rekursif: ${res.dfs_recursive.join(" → ")}</div>
      `;
    } else {
      renderGraphVisuals(currentGraphData, []);
      resultEl.innerHTML = `<span class="text-red-700 font-semibold">Tidak ada jalur terbuka${
        d.failed_segment ? ` pada segmen ${d.failed_segment}` : ""
      } (terblokir asap/api).</span>`;
    }
  } catch (err) {
    showToast(err.message, true);
  }
}

async function toggleEdge(src, dst, status) {
  try {
    const res = await apiFetch("/api/graph/edge/toggle", {
      method: "POST",
      body: JSON.stringify({ src, dst, status }),
    });
    showToast(res.message);
    await loadGraph();
    await findRoute();
  } catch (err) {
    showToast(err.message, true);
  }
}

// -------------------- 3. QUEUE & STACK --------------------
async function loadQueueAndStack() {
  try {
    const qKw = encodeURIComponent(document.getElementById("queue-search")?.value || "");
    const sKw = encodeURIComponent(document.getElementById("stack-search")?.value || "");
    const [qData, sData] = await Promise.all([
      apiFetch(`/api/reports?q=${qKw}`),
      apiFetch(`/api/stack?q=${sKw}`),
    ]);

    document.getElementById("queue-list").innerHTML = qData.queue.length
      ? qData.queue
          .map(
            (r, idx) => `
          <div class="py-3 flex justify-between items-start gap-2">
            <div>
              <div class="font-semibold text-slate-900">${idx === 0 ? '<span class="text-primary font-mono-tabular">[FRONT] </span>' : ""}#${r.id} ${r.location_name} <span class="font-normal text-slate-500">(${r.province})</span></div>
              <div class="text-slate-600 mt-0.5">${r.description}</div>
              <div class="text-[11px] text-slate-400 mt-1">Pelapor: ${r.reporter_name}</div>
            </div>
            <span class="h-fit px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 font-medium">${r.severity}</span>
          </div>`
          )
          .join("")
      : `<p class="py-3 text-slate-500">Antrean (Queue) kosong.</p>`;

    document.getElementById("stack-list").innerHTML = sData.items.length
      ? sData.items
          .map(
            (item, idx) => `
          <div class="py-3">
            <div class="flex justify-between items-center">
              <span class="font-semibold font-mono-tabular text-slate-900">${idx === 0 ? '<span class="text-primary">[TOP] </span>' : ""}${item.action_type}</span>
              <span class="text-slate-400 font-mono-tabular text-[11px]">${item.actor}</span>
            </div>
            <div class="text-slate-600 mt-0.5">${item.summary}</div>
          </div>`
          )
          .join("")
      : `<p class="py-3 text-slate-500">Stack riwayat kosong.</p>`;
  } catch (err) {
    showToast(err.message, true);
  }
}

async function submitReport() {
  try {
    const payload = {
      location_name: document.getElementById("rep-loc").value,
      province: document.getElementById("rep-prov").value,
      severity: document.getElementById("rep-sev").value,
      description: document.getElementById("rep-desc").value,
    };
    const res = await apiFetch("/api/reports", { method: "POST", body: JSON.stringify(payload) });
    showToast(res.message);
    document.getElementById("rep-loc").value = "";
    document.getElementById("rep-desc").value = "";
    loadQueueAndStack();
  } catch (err) {
    showToast(err.message, true);
  }
}

async function processNextReport() {
  try {
    const res = await apiFetch("/api/reports/process", { method: "POST" });
    showToast(res.message);
    loadQueueAndStack();
  } catch (err) {
    showToast(err.message, true);
  }
}

async function undoLastAction() {
  try {
    const res = await apiFetch("/api/undo", { method: "POST" });
    showToast(res.message);
    loadQueueAndStack();
  } catch (err) {
    showToast(err.message, true);
  }
}

// -------------------- 4. TREE & REKURSIF --------------------
function renderTreeNodeHtml(node, depth = 0) {
  const canDelete = USER_ROLE === "admin" && node.id !== 1;
  const childrenHtml = (node.children || []).map((c) => renderTreeNodeHtml(c, depth + 1)).join("");
  return `
    <div style="margin-left: ${depth * 14}px" class="p-3 rounded-lg bg-slate-50 border border-slate-200 my-1.5">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span class="px-1.5 py-0.5 rounded bg-white border border-slate-200 text-slate-600 font-mono-tabular text-[10px] mr-1">${node.level}</span>
          <strong class="text-slate-900">${node.name}</strong>
          <span class="text-slate-500 ml-2 font-mono-tabular text-[11px]">Subtree: <strong class="text-primary">${node.subtree_burned_ha} ha</strong> • ${node.subtree_hotspots} titik</span>
        </div>
        <div class="flex items-center gap-2">
          <span class="px-2 py-0.5 rounded bg-white border border-slate-200 text-slate-700 text-[11px]">${node.status}</span>
          ${
            canDelete
              ? `<button type="button" onclick="deleteRegion(${node.id})" class="px-2 py-0.5 rounded bg-red-50 border border-red-200 text-red-700 text-[11px]">Hapus</button>`
              : ""
          }
        </div>
      </div>
      ${childrenHtml}
    </div>
  `;
}

async function loadRegions() {
  try {
    const kw = document.getElementById("tree-search")?.value || "";
    const data = await apiFetch(`/api/regions?q=${encodeURIComponent(kw)}`);
    document.getElementById("tree-container").innerHTML = data.tree
      ? renderTreeNodeHtml(data.tree)
      : "<p>Tree kosong.</p>";

    const searchBox = document.getElementById("tree-search-results");
    if (kw.trim()) {
      searchBox.classList.remove("hidden");
      searchBox.innerHTML = `<strong>Hasil Pencarian Rekursif (${data.search_results.length}):</strong> ${
        data.search_results.map((r) => `${r.name} (${r.level})`).join(", ") || "Tidak ditemukan"
      }`;
    } else {
      searchBox.classList.add("hidden");
    }

    const parentSel = document.getElementById("reg-parent");
    if (parentSel) {
      parentSel.innerHTML = data.preorder
        .map((n) => `<option value="${n.id}">${"— ".repeat(n.depth)}${n.name} (${n.level})</option>`)
        .join("");
    }

    document.getElementById("tree-preorder").innerHTML = data.preorder
      .map(
        (n) => `<div>${"· ".repeat(n.depth * 2)}<span class="text-slate-900 font-medium">${n.name}</span> (${n.subtree_burned_ha} ha)</div>`
      )
      .join("");
  } catch (err) {
    showToast(err.message, true);
  }
}

async function addRegion() {
  try {
    const payload = {
      parent_id: document.getElementById("reg-parent").value,
      name: document.getElementById("reg-name").value,
      level: document.getElementById("reg-level").value,
      status: document.getElementById("reg-status").value,
      burned_area_ha: document.getElementById("reg-area").value,
      hotspot_count: document.getElementById("reg-hotspots").value,
    };
    const res = await apiFetch("/api/regions", { method: "POST", body: JSON.stringify(payload) });
    showToast(res.message);
    document.getElementById("reg-name").value = "";
    loadRegions();
  } catch (err) {
    showToast(err.message, true);
  }
}

async function deleteRegion(id) {
  try {
    const res = await apiFetch(`/api/regions/${id}`, { method: "DELETE" });
    showToast(res.message);
    loadRegions();
  } catch (err) {
    showToast(err.message, true);
  }
}

// -------------------- 5. LINKED LIST (PATROLS) --------------------
async function loadPatrols() {
  try {
    const kw = encodeURIComponent(document.getElementById("patrol-search")?.value || "");
    const data = await apiFetch(`/api/patrols?q=${kw}`);
    const canEdit = USER_ROLE === "admin" || USER_ROLE === "relawan";

    document.getElementById("patrol-list").innerHTML = data.items.length
      ? data.items
          .map(
            (p) => `
          <div class="py-3 flex flex-wrap justify-between items-start gap-2 ${
            p.is_current ? "bg-primary/5 -mx-3 px-3 rounded-lg border border-primary/20" : ""
          }">
            <div>
              <div class="font-semibold text-slate-900">
                ${p.is_current ? '<span class="text-primary font-mono-tabular">[AKTIF REPEAT] </span>' : ""}
                ${p.unit_name}
              </div>
              <div class="text-slate-600 mt-0.5">Area: ${p.area_target} • Jadwal: <span class="font-mono-tabular">${p.schedule_time}</span></div>
              <div class="text-slate-400 text-[11px] mt-0.5">Alat: ${p.equipment}</div>
            </div>
            <div class="flex items-center gap-2">
              <span class="px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 font-medium">${p.status}</span>
              ${
                canEdit
                  ? `<button type="button" onclick="deletePatrol(${p.id})" class="px-2 py-0.5 rounded bg-red-50 border border-red-200 text-red-700">Hapus</button>`
                  : ""
              }
            </div>
          </div>`
          )
          .join("")
      : `<p class="py-3 text-slate-500">Daftar patroli kosong.</p>`;
  } catch (err) {
    showToast(err.message, true);
  }
}

async function addPatrol() {
  try {
    const payload = {
      unit_name: document.getElementById("pat-unit").value,
      area_target: document.getElementById("pat-area").value,
      schedule_time: document.getElementById("pat-time").value,
      equipment: document.getElementById("pat-equip").value,
      position: document.getElementById("pat-pos").value,
    };
    const res = await apiFetch("/api/patrols", { method: "POST", body: JSON.stringify(payload) });
    showToast(res.message);
    document.getElementById("pat-unit").value = "";
    document.getElementById("pat-area").value = "";
    loadPatrols();
  } catch (err) {
    showToast(err.message, true);
  }
}

async function nextPatrolRepeat() {
  try {
    const res = await apiFetch("/api/patrols/next", { method: "POST" });
    showToast(res.message);
    loadPatrols();
  } catch (err) {
    showToast(err.message, true);
  }
}

async function deletePatrol(id) {
  try {
    const res = await apiFetch(`/api/patrols/${id}`, { method: "DELETE" });
    showToast(res.message);
    loadPatrols();
  } catch (err) {
    showToast(err.message, true);
  }
}

// -------------------- 6. LAB STRUKTUR DATA --------------------
async function loadLabState() {
  try {
    const data = await apiFetch("/api/lab/state");
    document.getElementById("lab-stack-view").innerHTML =
      data.stack.map((x, i) => `<div class="p-1.5 rounded bg-slate-50 border border-slate-200">${i === 0 ? "TOP → " : ""}${x.label}</div>`).join("") || "Kosong";
    document.getElementById("lab-queue-view").innerHTML =
      data.queue.map((x, i) => `<div class="p-1.5 rounded bg-slate-50 border border-slate-200">${i === 0 ? "FRONT → " : ""}${x.label}</div>`).join("") || "Kosong";
    document.getElementById("lab-ll-view").innerHTML =
      data.linked_list.map((x) => `<div class="p-1.5 rounded bg-slate-50 border ${x.is_current ? "border-primary bg-primary/5" : "border-slate-200"}">[#${x.id}] ${x.label} ${x.is_current ? "← CUR" : ""}</div>`).join("") || "Kosong";
    document.getElementById("lab-tree-view").innerHTML = `
      <div>Total Luas Rekursif: <strong class="text-slate-900">${data.tree_total_area} ha</strong></div>
      <div>Preorder: ${data.tree_preorder.map((n) => n.name).join(" → ")}</div>
    `;
    document.getElementById("lab-graph-view").innerHTML = `
      <div>Simpul: ${data.graph.nodes.map((n) => `${n.id} (${n.name})`).join(", ")}</div>
      <div>Sisi: ${data.graph.edges.map((e) => `${e.src}↔${e.dst} (${e.distance_km}km)`).join(", ")}</div>
    `;
  } catch (err) {
    showToast(err.message, true);
  }
}

async function labAction(structure, op, inputId = null) {
  try {
    const value = inputId ? document.getElementById(inputId).value : "";
    const res = await apiFetch("/api/lab/action", {
      method: "POST",
      body: JSON.stringify({ structure, op, value }),
    });
    document.getElementById("lab-output").textContent = res.result;
    if (inputId) document.getElementById(inputId).value = "";
    loadLabState();
  } catch (err) {
    showToast(err.message, true);
  }
}

async function labGraphOp(op) {
  try {
    const res = await apiFetch("/api/lab/action", {
      method: "POST",
      body: JSON.stringify({ structure: "graph", op, start: "A", end: "C" }),
    });
    document.getElementById("lab-output").textContent = res.result;
  } catch (err) {
    showToast(err.message, true);
  }
}

async function resetLab() {
  try {
    const res = await apiFetch("/api/lab/reset", { method: "POST" });
    document.getElementById("lab-output").textContent = res.message;
    loadLabState();
  } catch (err) {
    showToast(err.message, true);
  }
}

// Initial load
applyPresentationMode(localStorage.getItem("karhutla_pres_mode") === "1");
loadOverview();
