/* Smart Karhutla Indonesia — mesin peta.
   Leaflet (peta) + tampilan skematik SVG. Pelapor menandai titik api dengan pin langsung di peta. */
"use strict";

const NODE_META = {
  posko: { glyph: "home", label: "Posko" },
  water: { glyph: "drop", label: "Sumber air" },
  hotspot: { glyph: "flame", label: "Titik api" },
  evacuation: { glyph: "cross", label: "Lokasi evakuasi" },
};
const REGION_VIEWS = [
  { id: "all", label: "Indonesia", b: [[-11.2, 94.8], [6.2, 141.2]] },
  { id: "sumatera", label: "Sumatera", b: [[-6.1, 94.9], [5.9, 106.2]] },
  { id: "jawa", label: "Jawa", b: [[-8.9, 105.1], [-5.8, 114.7]] },
  { id: "kalimantan", label: "Kalimantan", b: [[-4.3, 108.8], [4.4, 119.1]] },
  { id: "sulawesi", label: "Sulawesi", b: [[-6.0, 118.7], [2.0, 125.3]] },
  { id: "nusa", label: "Nusa Tenggara", b: [[-11.0, 114.4], [-8.0, 125.3]] },
  { id: "papua", label: "Maluku & Papua", b: [[-9.2, 124.0], [2.8, 141.2]] },
];
// Tile tanpa API key. Utama: Esri Gray Canvas (terang/gelap). Cadangan otomatis: OpenStreetMap (mode gelap lewat filter CSS).
const TILES = {
  light: { url: "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}", nativeZoom: 16, attr: "Tiles &copy; Esri" },
  dark: { url: "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}", nativeZoom: 16, attr: "Tiles &copy; Esri" },
  osm: { url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png", nativeZoom: 19, attr: "&copy; OpenStreetMap contributors" },
};
let tileFallback = false, tileErrors = 0;
const PIN_PATH = "M20 1.5c-9.1 0-16.5 7.2-16.5 16.2 0 11.7 14.5 27.6 15.8 29a1 1 0 0 0 1.4 0c1.3-1.4 15.8-17.3 15.8-29C36.5 8.7 29.1 1.5 20 1.5z";
const QUICK_TAGS = ["Asap tebal", "Api terlihat", "Dekat permukiman", "Lahan gambut", "Angin kencang", "Jalan tertutup"];
const SEVERITIES = ["Rendah", "Sedang", "Tinggi", "Kritis"];
const STATUS_LABEL = { queued: "Menunggu", verified: "Terverifikasi", resolved: "Selesai" };

let map = null, tileLayer = null, clusterLayer = null, nodeLayer = null, edgeLayer = null, routeLayer = null, meLayer = null, thermalLayer = null, smokeLayer = null, unitLayer = null;
let META = { provinces: [], bounds: { south: -11.5, north: 6.5, west: 94.5, east: 141.5 } };
let graphData = { nodes: [], edges: [] };
let reportsData = [];
let highlightedPath = [];
let mapMode = "leaflet";
let mapFirstFit = true;
let filters = { reports: true, hotspot: true, posko: true, water: true, evacuation: true, thermal: false, smoke: false, edges: false };
let reportMode = false, draft = null, draftMarker = null, selectedMarker = null, currentCard = "route";
let reportMarkers = new Map();
let routeUserOpened = false;
let geoToken = 0;
let unitAnimTimer = null;
const geoCache = new Map();
const osrmCache = new Map();

const $m = (s) => document.querySelector(s);
const isMobile = () => matchMedia("(max-width: 860px)").matches;
const inBounds = (lat, lng) => lat >= META.bounds.south && lat <= META.bounds.north && lng >= META.bounds.west && lng <= META.bounds.east;
const fmtCoord = (lat, lng) => `${lat.toFixed(5)}, ${lng.toFixed(5)}`;
const prefersReduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/* ------------------------------------------------------------------ */
/* Inisialisasi peta                                                    */
/* ------------------------------------------------------------------ */
function ensureMap() {
  if (map || typeof L === "undefined") return map;
  map = L.map("leaflet-map", {
    zoomControl: false, zoomSnap: 0.5, minZoom: 4, maxZoom: 18, worldCopyJump: false,
    maxBounds: [[-17, 89], [11, 147]], maxBoundsViscosity: 0.7, zoomAnimation: !prefersReduced(), fadeAnimation: !prefersReduced(),
  });
  applyTiles();
  clusterLayer = typeof L.markerClusterGroup === "function"
    ? L.markerClusterGroup({
        showCoverageOnHover: false, maxClusterRadius: 46, spiderfyOnMaxZoom: true,
        iconCreateFunction: (c) => {
          const n = c.getChildCount(), s = n < 10 ? 40 : n < 50 ? 46 : 54;
          return L.divIcon({ html: `<div class="cluster" style="width:${s}px;height:${s}px">${n}</div>`, className: "mk", iconSize: [s, s] });
        },
      })
    : L.layerGroup();
  clusterLayer.addTo(map);
  edgeLayer = L.layerGroup().addTo(map);
  thermalLayer = L.layerGroup().addTo(map);
  smokeLayer = L.layerGroup().addTo(map);
  nodeLayer = L.layerGroup().addTo(map);
  routeLayer = L.layerGroup().addTo(map);
  unitLayer = L.layerGroup().addTo(map);
  meLayer = L.layerGroup().addTo(map);

  map.on("click", onMapClick);
  map.on("contextmenu", (e) => dropDraft(e.latlng));      // tekan lama / klik kanan = pasang pin
  map.on("dragstart", () => setActiveRegionChip(null));
  fitRegion(REGION_VIEWS[0], false);
  return map;
}

function applyTiles() {
  if (!map) return;
  if (tileLayer) map.removeLayer(tileLayer);
  const dark = document.documentElement.dataset.theme === "dark";
  const t = tileFallback ? TILES.osm : TILES[dark ? "dark" : "light"];
  tileLayer = L.tileLayer(t.url, { maxNativeZoom: t.nativeZoom, maxZoom: 18, attribution: t.attr, crossOrigin: true }).addTo(map);
  tileLayer.bringToBack();
  map.getPane("tilePane").classList.toggle("tiles-invert", tileFallback && dark);
  // Bila banyak tile gagal (mis. dibatasi penyedia atau butuh key), otomatis pindah ke OpenStreetMap.
  tileErrors = 0;
  tileLayer.on("tileerror", () => {
    if (!tileFallback && ++tileErrors >= 4) { tileFallback = true; applyTiles(); showToast("Peta dasar dialihkan ke OpenStreetMap.", "info"); }
  });
}
window.addEventListener("themechange", applyTiles);

function fitRegion(view, animate = true) {
  if (!map) return;
  const desktop = !isMobile();
  const opts = { paddingTopLeft: [desktop ? 420 : 16, desktop ? 24 : 140], paddingBottomRight: [desktop ? 80 : 16, desktop ? 24 : 120], animate: animate && !prefersReduced(), duration: 1.1 };
  map.fitBounds(view.b, opts);
}

/* Dipanggil setiap tab Peta ditampilkan */
function onMapShown() {
  ensureMap();
  if (!map) return;
  buildRegionChips();
  setTimeout(() => {
    map.invalidateSize();
    if (mapFirstFit) { fitRegion(REGION_VIEWS[0], false); mapFirstFit = false; }
  }, 60);
  const legend = $m("#legend");
  if (legend && !legend.dataset.init) {
    legend.dataset.init = "1";
    if (isMobile()) { legend.classList.add("is-hidden"); $m("#legend-toggle").setAttribute("aria-pressed", "false"); }
    legend.querySelectorAll(".leg-item").forEach((b) =>
      b.addEventListener("click", () => {
        const f = b.dataset.f; filters[f] = !filters[f];
        b.setAttribute("aria-pressed", filters[f]); renderMapLayers();
      })
    );
    window.addEventListener("resize", () => {
      if (isMobile() && !legend.classList.contains("is-hidden")) {
        legend.classList.add("is-hidden");
        $m("#legend-toggle")?.setAttribute("aria-pressed", "false");
      }
    });
  } else if (legend && isMobile()) {
    legend.classList.add("is-hidden");
    $m("#legend-toggle")?.setAttribute("aria-pressed", "false");
  }
  const rc = $m("#card-route");
  if (rc && isMobile() && !routeUserOpened && currentCard === "route") rc.classList.add("peek");
  initSheets();
  loadMap();
}

/* ------------------------------------------------------------------ */
/* Data                                                                 */
/* ------------------------------------------------------------------ */
async function loadMap() {
  try {
    const [g, r, m] = await Promise.all([
      apiFetch("/api/graph"), apiFetch("/api/reports"),
      META.provinces.length ? Promise.resolve(null) : apiFetch("/api/meta"),
    ]);
    if (m) META = m;
    graphData = g; reportsData = r.all_reports || [];
    populateRouteSelects();
    renderEdgeList();
    renderMapLayers();
  } catch (err) { showToast(err.message, true); }
}

function populateRouteSelects() {
  const defs = [["route-posko", "posko"], ["route-hotspot", "hotspot"]];
  defs.forEach(([id, type]) => {
    const sel = document.getElementById(id); if (!sel) return;
    const prev = sel.value;
    const items = graphData.nodes.filter((n) => n.node_type === type);
    sel.innerHTML = items.map((n) => `<option value="${esc(n.id)}">${esc(n.name)}</option>`).join("");
    if (items.some((n) => n.id === prev)) sel.value = prev;
  });
}

function renderEdgeList() {
  const el = document.getElementById("edge-list"); if (!el) return;
  const canEdit = USER_ROLE === "admin" || USER_ROLE === "relawan";
  const nodeName = Object.fromEntries(graphData.nodes.map((n) => [n.id, n.name.split(",")[0]]));
  el.innerHTML = graphData.edges.map((e) => {
    const open = e.status === "open";
    const cutBadge = e.is_cut_edge && open ? '<span class="badge" data-sev="Tinggi" style="margin-left:6px;font-size:10.5px">Cut-Edge</span>' : "";
    return `<div class="edge-row ${open ? "" : "blocked"}">
      <div style="min-width:0"><b>${esc(e.src)} ↔ ${esc(e.dst)}</b>${cutBadge}<small>${esc(nodeName[e.src] || "")} · ${esc(nodeName[e.dst] || "")} · ${esc(e.distance_km)} km</small></div>
      ${canEdit
        ? `<button type="button" class="switch sm" role="switch" aria-checked="${open}" aria-label="Ruas ${esc(e.src)} ke ${esc(e.dst)} terbuka" onclick="toggleEdge('${esc(e.src)}','${esc(e.dst)}','${open ? "blocked" : "open"}',this)"></button>`
        : `<span class="badge ${open ? "ok" : ""}" ${open ? "" : 'data-sev="Kritis"'}>${open ? "Terbuka" : "Tertutup"}</span>`}
    </div>`;
  }).join("");
}

async function toggleEdge(src, dst, status, btn) {
  const prevStatus = status === "blocked" ? "open" : "blocked";
  const edge = graphData.edges.find((e) => (e.src === src && e.dst === dst) || (e.src === dst && e.dst === src));
  if (edge) edge.status = status;
  if (btn) {
    btn.setAttribute("aria-checked", status === "open");
    btn.setAttribute("onclick", `toggleEdge('${esc(src)}','${esc(dst)}','${status === "open" ? "blocked" : "open"}',this)`);
    const row = btn.closest(".edge-row");
    if (row) row.classList.toggle("blocked", status !== "open");
  }
  renderEdgeOverlay();
  renderSchematic();
  try {
    const res = await apiFetch("/api/graph/edge/toggle", { method: "POST", body: JSON.stringify({ src, dst, status }) });
    showToast(res.message);
    if (highlightedPath.length > 1) findRoute(true);
    apiFetch("/api/graph").then((g) => { graphData = g; renderEdgeList(); }).catch(() => {});
  } catch (err) {
    if (edge) edge.status = prevStatus;
    renderEdgeList();
    renderEdgeOverlay();
    renderSchematic();
    showToast(err.message, true);
  }
}

function renderEdgeOverlay() {
  if (!map || !edgeLayer) return;
  edgeLayer.clearLayers();
  if (!filters.edges) return;
  const nm = Object.fromEntries(graphData.nodes.map((n) => [n.id, n]));
  graphData.edges.forEach((e) => {
    const a = nm[e.src], b = nm[e.dst]; if (!a || !b) return;
    L.polyline([[a.lat, a.lng], [b.lat, b.lng]], { className: e.status === "open" ? "edge-open" : "edge-blocked", weight: 2, interactive: false }).addTo(edgeLayer);
  });
}

/* ------------------------------------------------------------------ */
/* Ikon penanda ala Apple Maps                                          */
/* ------------------------------------------------------------------ */
function badgeIcon(type) {
  const g = NODE_META[type] ? NODE_META[type].glyph : "pin";
  return L.divIcon({ className: "mk", iconSize: [34, 34], iconAnchor: [17, 17],
    html: `<div class="mk-badge mk-${esc(type)}"><svg class="ic"><use href="#i-${g}"/></svg></div>` });
}
function pinHTML(sev, opts = {}) {
  const crit = sev === "Kritis" && !opts.resolved;
  return `<div class="pin ${opts.draft ? "draft drop" : ""} ${opts.resolved ? "resolved" : ""}" data-sev="${esc(sev || "Sedang")}">
    <svg class="shape" viewBox="0 0 40 52"><path d="${PIN_PATH}"/></svg>
    ${opts.draft ? '<span class="hole"></span>' : '<svg class="ic glyph"><use href="#i-flame"/></svg>'}
    ${crit ? '<span class="ring"></span>' : ""}</div>`;
}
const reportIcon = (r) => L.divIcon({ className: "mk", iconSize: [40, 52], iconAnchor: [20, 50], html: pinHTML(r.severity, { resolved: r.status === "resolved" }) });
const draftIcon = () => L.divIcon({ className: "mk", iconSize: [40, 52], iconAnchor: [20, 50], html: pinHTML("Sedang", { draft: true }) });

function setSelected(marker) {
  if (selectedMarker && selectedMarker._icon) selectedMarker._icon.classList.remove("sel");
  selectedMarker = marker || null;
  if (selectedMarker && selectedMarker._icon) selectedMarker._icon.classList.add("sel");
}

/* ------------------------------------------------------------------ */
/* Render lapisan                                                       */
/* ------------------------------------------------------------------ */
const nodeById = (id) => graphData.nodes.find((n) => n.id === id);
function isEdgeInPath(src, dst, path) {
  for (let i = 0; i < path.length - 1; i++) if ((path[i] === src && path[i + 1] === dst) || (path[i] === dst && path[i + 1] === src)) return true;
  return false;
}

function renderMapLayers() {
  if (map && clusterLayer) {
    clusterLayer.clearLayers(); nodeLayer.clearLayers(); edgeLayer.clearLayers();
    if (thermalLayer) thermalLayer.clearLayers();
    if (smokeLayer) smokeLayer.clearLayers();
    reportMarkers.clear(); selectedMarker = null;
    const nm = Object.fromEntries(graphData.nodes.map((n) => [n.id, n]));
    if (filters.thermal && thermalLayer) {
      graphData.nodes.filter((n) => n.node_type === "hotspot").forEach((n) => {
        L.circle([n.lat, n.lng], { radius: 22000, color: "#ef4444", weight: 1, fillColor: "#ef4444", fillOpacity: 0.22, interactive: false }).addTo(thermalLayer);
      });
      reportsData.filter((r) => r.lat != null && r.lng != null).forEach((r) => {
        const rad = r.severity === "Kritis" ? 26000 : r.severity === "Tinggi" ? 18000 : 12000;
        L.circle([r.lat, r.lng], { radius: rad, color: "#f97316", weight: 1, fillColor: "#f97316", fillOpacity: 0.18, interactive: false }).addTo(thermalLayer);
      });
    }
    if (filters.smoke && smokeLayer) {
      graphData.nodes.filter((n) => n.node_type === "hotspot").forEach((n) => {
        L.circle([n.lat, n.lng], { radius: 36000, color: "#94a3b8", weight: 1, dashArray: "4 4", fillColor: "#64748b", fillOpacity: 0.16, interactive: false }).addTo(smokeLayer);
      });
      reportsData.filter((r) => r.lat != null && r.lng != null).forEach((r) => {
        L.circle([r.lat, r.lng], { radius: 30000, color: "#94a3b8", weight: 1, dashArray: "4 4", fillColor: "#64748b", fillOpacity: 0.14, interactive: false }).addTo(smokeLayer);
      });
    }

    if (filters.edges) {
      graphData.edges.forEach((e) => {
        const a = nm[e.src], b = nm[e.dst]; if (!a || !b) return;
        L.polyline([[a.lat, a.lng], [b.lat, b.lng]], { className: e.status === "open" ? "edge-open" : "edge-blocked", weight: 2, interactive: false }).addTo(edgeLayer);
      });
    }
    if (filters.reports) {
      reportsData.forEach((r) => {
        if (r.lat == null || r.lng == null) return;
        const mk = L.marker([r.lat, r.lng], { icon: reportIcon(r), riseOnHover: true, keyboard: false });
        mk.on("click", (e) => { L.DomEvent.stopPropagation(e); openPlace("report", r, mk); });
        clusterLayer.addLayer(mk); reportMarkers.set(r.id, mk);
      });
    }
    graphData.nodes.forEach((n) => {
      if (!filters[n.node_type]) return;
      const mk = L.marker([n.lat, n.lng], { icon: badgeIcon(n.node_type), keyboard: false, title: n.name });
      mk.on("click", (e) => { L.DomEvent.stopPropagation(e); openPlace("node", n, mk); });
      clusterLayer.addLayer(mk);
    });
  }
  renderSchematic();
}

/* ------------------------------------------------------------------ */
/* Tampilan skematik (SVG)                                              */
/* ------------------------------------------------------------------ */
function projectSvg(lat, lng) {
  const b = META.bounds;
  return [40 + ((lng - b.west) / (b.east - b.west)) * 620, 40 + ((b.north - lat) / (b.north - b.south)) * 340];
}
function renderSchematic() {
  const svg = document.getElementById("svg-graph"); if (!svg) return;
  let h = '<g class="sv-grid">';
  for (let lng = 95; lng <= 140; lng += 5) { const [x] = projectSvg(0, lng); h += `<line x1="${x}" y1="30" x2="${x}" y2="390"/><text x="${x}" y="404" text-anchor="middle">${lng}°BT</text>`; }
  for (let lat = 5; lat >= -10; lat -= 5) { const [, y] = projectSvg(lat, 100); h += `<line x1="30" y1="${y}" x2="670" y2="${y}"/><text x="20" y="${y + 3}" text-anchor="end">${lat < 0 ? -lat + "°LS" : lat + "°LU"}</text>`; }
  h += "</g>";
  [["Sumatera", 3.8, 99], ["Jawa", -7.2, 110], ["Kalimantan", 3.6, 113], ["Sulawesi", 3.2, 121.5], ["Papua", -3.6, 136], ["Nusa Tenggara", -10.4, 118]].forEach(([t, la, lo]) => {
    const [x, y] = projectSvg(la, lo); h += `<text class="sv-isle" x="${x}" y="${y}" text-anchor="middle">${t}</text>`;
  });
  const nm = Object.fromEntries(graphData.nodes.map((n) => [n.id, n]));
  graphData.edges.forEach((e) => {
    const a = nm[e.src], b = nm[e.dst]; if (!a || !b) return;
    const onPath = isEdgeInPath(e.src, e.dst, highlightedPath);
    const [x1, y1] = projectSvg(a.lat, a.lng), [x2, y2] = projectSvg(b.lat, b.lng);
    h += `<line class="sv-edge ${e.status === "blocked" ? "blocked" : ""} ${onPath ? "route" : ""}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>`;
  });
  if (filters.reports) {
    const sevColors = { Rendah: "var(--sev-rendah)", Sedang: "var(--sev-sedang)", Tinggi: "var(--sev-tinggi)", Kritis: "var(--sev-kritis)" };
    reportsData.forEach((r) => {
      if (r.lat == null || r.lng == null) return;
      const [x, y] = projectSvg(r.lat, r.lng);
      h += `<g class="sv-report" data-rid="${Number(r.id)}" tabindex="0" role="button" aria-label="${esc(r.location_name)}"><title>${esc(r.location_name)} (${esc(r.severity)})</title>
        <circle cx="${x}" cy="${y}" r="6.5" fill="${sevColors[r.severity] || "var(--sev-sedang)"}"/></g>`;
    });
  }
  const colors = { posko: "#3b3833", water: "var(--water)", hotspot: "var(--ember)", evacuation: "#3a8a5d" };
  graphData.nodes.forEach((n) => {
    if (!filters[n.node_type]) return;
    const [x, y] = projectSvg(n.lat, n.lng), g = NODE_META[n.node_type].glyph, inPath = highlightedPath.includes(n.id);
    h += `<g class="sv-node" data-id="${esc(n.id)}" tabindex="0" role="button" aria-label="${esc(n.name)}"><title>${esc(n.name)}</title>
      <circle cx="${x}" cy="${y}" r="${inPath ? 13 : 11}" fill="${colors[n.node_type]}"/>
      <svg class="ic" x="${x - 6.5}" y="${y - 6.5}" width="13" height="13" style="stroke-width:2.2"><use href="#i-${g}"/></svg>
      ${n.node_type === "posko" || inPath ? `<text class="sv-label" x="${x}" y="${y + 25}" text-anchor="middle">${esc(n.name.split(",")[0].replace("Posko ", "").slice(0, 22))}</text>` : ""}</g>`;
  });
  svg.innerHTML = h;
  svg.querySelectorAll(".sv-node").forEach((g) => {
    const open = () => { const n = nodeById(g.dataset.id); if (n) openPlace("node", n, null); };
    g.addEventListener("click", open);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
  });
  svg.querySelectorAll(".sv-report").forEach((g) => {
    const open = () => { const r = reportsData.find((x) => x.id === Number(g.dataset.rid)); if (r) openPlace("report", r, null); };
    g.addEventListener("click", open);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
  });
}

function setMapMode(mode) {
  mapMode = mode;
  Seg.select($m("#mode-seg"), mode);
  $m("#leaflet-map").hidden = mode !== "leaflet";
  $m("#svg-map-wrap").hidden = mode !== "svg";
  const stage = $m(".map-stage");
  if (stage) stage.classList.toggle("is-svg", mode === "svg");
  if (mode === "svg") {
    const l = $m("#legend"), b = $m("#legend-toggle");
    if (l && window.innerWidth <= 1360) {
      l.classList.add("is-hidden");
      if (b) b.setAttribute("aria-pressed", "false");
    }
    if (window.innerWidth <= 1150) {
      const rc = $m("#card-route");
      if (rc) rc.classList.remove("show");
      if (stage) stage.classList.add("svg-full");
    } else if (stage) {
      stage.classList.remove("svg-full");
    }
  } else {
    if (stage) stage.classList.remove("svg-full");
    const rc = $m("#card-route");
    if (rc && currentCard === "route") rc.classList.add("show");
    if (map) setTimeout(() => map.invalidateSize(), 50);
  }
  renderSchematic();
}
function mapZoom(d) { if (mapMode === "leaflet" && map) map.setZoom(map.getZoom() + d); }
function toggleLegend() {
  const l = $m("#legend"), b = $m("#legend-toggle");
  const hide = !l.classList.contains("is-hidden");
  l.classList.toggle("is-hidden", hide); b.setAttribute("aria-pressed", !hide);
  const ctrl = $m(".map-ctrl");
  if (ctrl) ctrl.classList.toggle("legend-open", !hide);
  if (!hide && isMobile()) {
    const rc = $m("#card-route");
    if (rc) rc.classList.add("peek");
  }
}

/* ------------------------------------------------------------------ */
/* Kartu melayang: rute / tempat / laporan                             */
/* ------------------------------------------------------------------ */
function showCard(id) {
  currentCard = id;
  ["route", "place", "report"].forEach((k) => {
    const el = document.getElementById("card-" + k); if (!el) return;
    const on = k === id;
    el.classList.toggle("show", on);
    if (on && !(k === "route" && isMobile() && !routeUserOpened)) el.classList.remove("peek");
    el.style.transform = "";
  });
  const pill = document.getElementById("btn-show-route");
  if (pill) pill.hidden = Boolean(id) || reportMode;
}
function hideRouteCard() { showCard(null); }
function openRoutePanel() {
  routeUserOpened = true;
  switchTab("map");
  requestAnimationFrame(() => { if (reportMode) exitReportMode(true); showCard("route"); setSelected(null); });
}
function closePlace() { setSelected(null); if (currentCard === "place") { showCard("route"); if (isMobile() && !routeUserOpened) $m("#card-route").classList.add("peek"); } }

function nodeTypeLabel(t) { return NODE_META[t] ? NODE_META[t].label : t; }

function openPlace(kind, data, marker) {
  if (reportMode && draft) return;                       // sedang menandai: abaikan penanda lain
  const inner = $m("#place-inner");
  let target;
  if (kind === "report") {
    const stat = STATUS_LABEL[data.status] || data.status;
    target = [data.lat, data.lng];
    inner.innerHTML = `
      <div class="fc-head"><div style="min-width:0">
        <span class="badge" data-sev="${esc(data.severity)}"><span class="sdot"></span>${esc(data.severity)}</span>
        <h3 style="margin-top:9px">${esc(data.location_name)}</h3><p>${esc(data.province)}</p></div>
        <button type="button" class="icon-btn" onclick="closePlace()" aria-label="Tutup"><svg class="ic sm"><use href="#i-x"/></svg></button></div>
      <div class="fc-body scroll">
        <p class="muted place-desc" style="font-size:14px;line-height:1.5">${typeof formatReportDesc === "function" ? formatReportDesc(data.description) : esc(data.description)}</p>
        <div class="report-meta"><span><svg class="ic"><use href="#i-user"/></svg>${esc(data.reporter_name)}</span><span><svg class="ic"><use href="#i-clock"/></svg>${esc(timeAgo(data.created_at))}</span>
          <span class="badge ${data.status === "verified" ? "ok" : "line"}">${esc(stat)}</span></div>
        <span class="coord"><svg class="ic sm"><use href="#i-pin"/></svg>${data.lat != null ? esc(fmtCoord(data.lat, data.lng)) : "-"}</span>
        <div style="display:flex;gap:8px"><button type="button" class="btn btn-tonal sm" style="flex:1" onclick="zoomToReport(${Number(data.id)})"><span class="btn-label"><svg class="ic sm"><use href="#i-crosshair"/></svg>Perbesar</span></button>
          <button type="button" class="btn btn-pine-tonal sm" style="flex:1" onclick="openReportById(${Number(data.id)})"><span class="btn-label">Buka laporan</span></button></div>
      </div>`;
  } else {
    const t = NODE_META[data.node_type] || NODE_META.posko;
    target = [data.lat, data.lng];
    inner.innerHTML = `
      <div class="fc-head"><div style="min-width:0">
        <span class="badge ${data.node_type === "hotspot" ? "ember" : "pine"}"><svg class="ic sm"><use href="#i-${t.glyph}"/></svg>${esc(t.label)}</span>
        <h3 style="margin-top:9px">${esc(data.name)}</h3><p class="mono" style="font-size:12px">${esc(data.id)}</p></div>
        <button type="button" class="icon-btn" onclick="closePlace()" aria-label="Tutup"><svg class="ic sm"><use href="#i-x"/></svg></button></div>
      <div class="fc-body scroll">
        <span class="coord"><svg class="ic sm"><use href="#i-pin"/></svg>${esc(fmtCoord(data.lat, data.lng))}</span>
        <div style="display:flex;gap:8px"><button type="button" class="btn btn-primary sm" style="flex:1" onclick="useNodeForRoute('${esc(data.id)}')"><span class="btn-label"><svg class="ic sm"><use href="#i-route"/></svg>Pakai untuk rute</span></button>
          <button type="button" class="btn btn-tonal sm" onclick="zoomToNode('${esc(data.id)}')" aria-label="Perbesar"><span class="btn-label"><svg class="ic sm"><use href="#i-crosshair"/></svg></span></button></div>
      </div>`;
  }
  setSelected(marker);
  showCard("place");
  if (map && mapMode === "leaflet" && target[0] != null) {
    const z = Math.max(map.getZoom(), kind === "report" ? 9 : 8);
    const pad = !isMobile() ? { paddingTopLeft: [420, 40], paddingBottomRight: [90, 40] } : { paddingTopLeft: [20, 140], paddingBottomRight: [20, 330] };
    const cb = () => map.flyTo(target, z, { duration: 0.9, animate: !prefersReduced() });
    if (marker && clusterLayer.zoomToShowLayer && kind === "report") clusterLayer.zoomToShowLayer(marker, () => { setSelected(marker); }); else cb();
    void pad;
  }
}
function zoomToReport(id) { const r = reportsData.find((x) => x.id === id); if (r && map) map.flyTo([r.lat, r.lng], 14, { duration: 1 }); }
function zoomToNode(id) { const n = nodeById(id); if (n && map) map.flyTo([n.lat, n.lng], 13, { duration: 1 }); }
function focusReportOnMap(id) {
  switchTab("map");
  setTimeout(() => {
    const r = reportsData.find((x) => x.id === id);
    if (!r || r.lat == null) { showToast("Laporan ini tidak punya koordinat.", "info"); return; }
    openPlace("report", r, reportMarkers.get(id) || null);
    if (map) map.flyTo([r.lat, r.lng], 12, { duration: 1 });
  }, 250);
}
function useNodeForRoute(id) {
  const n = nodeById(id); if (!n) return;
  const sel = { posko: "route-posko", hotspot: "route-hotspot" }[n.node_type];
  const el = sel ? document.getElementById(sel) : null;
  if (el) { el.value = id; findRoute(true); }
  routeUserOpened = true; setSelected(null); showCard("route");
  showToast(`${nodeTypeLabel(n.node_type)} dipilih: ${n.name}`, "info");
}

/* ------------------------------------------------------------------ */
/* Rute evakuasi                                                        */
/* ------------------------------------------------------------------ */
async function findRoute(silent) {
  const btn = document.getElementById("btn-route");
  try {
    if (!silent) btnState(btn, "loading");
    const startId = document.getElementById("route-posko")?.value || "";
    const hotspotId = document.getElementById("route-hotspot")?.value || "";
    const res = await apiFetch(`/api/graph/route?start=${encodeURIComponent(startId)}&hotspot=${encodeURIComponent(hotspotId)}`);
    const waterEl = document.getElementById("route-water-auto");
    const evacEl = document.getElementById("route-evacuation-auto");
    if (waterEl) waterEl.textContent = res.auto_detected?.water?.name || "Tidak terjangkau";
    if (evacEl) evacEl.textContent = res.auto_detected?.evacuation?.name || "Tidak terjangkau";
    const d = res.dijkstra, out = document.getElementById("route-result");
    if (d.found) {
      highlightedPath = d.path;
      drawRoute(d.path);
      const names = Object.fromEntries(graphData.nodes.map((n) => [n.id, n.name.split(",")[0]]));
      const legs = (d.legs || []).map((l, i) => `<div class="leg"><span>Tahap ${i + 1}: ${esc(names[l.from] || l.from)} → ${esc(names[l.to] || l.to)}</span><span class="mono">${esc(l.distance_km)} km</span></div>`).join("");
      const cmp = res.comparison || {};
      const cmpHtml = cmp.dijkstra ? `<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin-top:10px;font-size:11.5px">
        <div class="card" style="padding:6px 8px"><b>Dijkstra</b><div class="mono">${cmp.dijkstra.found ? `${cmp.dijkstra.total_distance_km} km · ${cmp.dijkstra.hops} hop` : "N/A"}</div></div>
        <div class="card" style="padding:6px 8px"><b>BFS</b><div class="mono">${cmp.bfs?.found ? `${cmp.bfs.total_distance_km} km · ${cmp.bfs.hops} hop` : "N/A"}</div></div>
        <div class="card" style="padding:6px 8px"><b>DFS</b><div class="mono">${cmp.dfs?.found ? `${cmp.dfs.total_distance_km} km · ${cmp.dfs.hops} hop` : "N/A"}</div></div>
      </div>` : "";
      out.innerHTML = `<div class="route-summary">
        <div class="route-km">${esc(d.total_distance_km)}<small>km total</small></div>
        <div style="margin-top:10px">${legs}</div>${cmpHtml}
        <div class="pres-only mono faint" style="font-size:11.5px;margin-top:8px" ${presentationMode ? "" : "hidden"}>BFS: ${esc(res.bfs.join(" → "))}<br>DFS rekursif: ${esc(res.dfs_recursive.join(" → "))}</div></div>`;
      if (!silent) btnState(btn, "done");
    } else {
      highlightedPath = []; drawRoute([]);
      out.innerHTML = `<div class="alert err" style="margin:0"><svg class="ic sm"><use href="#i-alert"/></svg><span>Tidak ada jalur terbuka${d.failed_segment ? ` pada segmen ${esc(d.failed_segment)}` : ""}. Ruas mungkin tertutup asap atau api.</span></div>`;
      btnState(btn, null);
    }
    renderSchematic();
  } catch (err) { btnState(btn, null); showToast(err.message, true); }
}

async function fetchRoadGeometry(pts) {
  if (pts.length < 2) return pts;
  const key = pts.map((p) => `${p[0].toFixed(3)},${p[1].toFixed(3)}`).join(";");
  if (osrmCache.has(key)) return osrmCache.get(key);
  try {
    const coords = pts.map((p) => `${p[1].toFixed(5)},${p[0].toFixed(5)}`).join(";");
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 3500);
    const resp = await fetch(`https://router.project-osrm.org/route/v1/driving/${coords}?overview=full&geometries=geojson`, { signal: ctrl.signal });
    clearTimeout(timer);
    if (!resp.ok) return pts;
    const data = await resp.json();
    const geom = data?.routes?.[0]?.geometry?.coordinates;
    if (Array.isArray(geom) && geom.length > 1) {
      const roadPts = geom.map(([lng, lat]) => [lat, lng]);
      osrmCache.set(key, roadPts);
      return roadPts;
    }
  } catch (_) {}
  return pts;
}

async function drawRoute(path) {
  if (!map || !routeLayer) return;
  routeLayer.clearLayers();
  if (path.length < 2) { renderMapLayers(); return; }
  const nodePts = path.map(nodeById).filter(Boolean).map((n) => [n.lat, n.lng]);
  const pts = await fetchRoadGeometry(nodePts);
  routeLayer.clearLayers();
  L.polyline(pts, { className: "route-casing", weight: 10, opacity: 0.9, lineCap: "round", lineJoin: "round", interactive: false }).addTo(routeLayer);
  const line = L.polyline(pts, { className: "route-line", weight: 5, lineCap: "round", lineJoin: "round", interactive: false }).addTo(routeLayer);
  if (line._path) { line._path.setAttribute("pathLength", "1"); line._path.classList.add("draw"); }
  const pad = !isMobile() ? { paddingTopLeft: [420, 40], paddingBottomRight: [90, 40] } : { paddingTopLeft: [20, 140], paddingBottomRight: [20, 150] };
  if (mapMode === "leaflet") map.flyToBounds(L.latLngBounds(pts), { ...pad, maxZoom: 11, duration: 1.2, animate: !prefersReduced() });
  renderMapLayers();
}

async function dispatchUnitToReport(reportId, poskoId) {
  switchTab("map");
  setTimeout(async () => {
    await loadMap();
    const rep = reportsData.find((x) => x.id === reportId);
    const posko = nodeById(poskoId) || graphData.nodes.find((n) => n.node_type === "posko");
    if (!rep || !posko || rep.lat == null || rep.lng == null || !map || !unitLayer) {
      showToast("Koordinat laporan atau posko tidak tersedia untuk simulasi pengiriman.", "info");
      return;
    }
    if (unitAnimTimer) { clearInterval(unitAnimTimer); unitAnimTimer = null; }
    unitLayer.clearLayers();
    const pts = await fetchRoadGeometry([[posko.lat, posko.lng], [rep.lat, rep.lng]]);
    L.polyline(pts, { color: "#10b981", weight: 4, dashArray: "6 6", interactive: false }).addTo(unitLayer);
    const icon = L.divIcon({ className: "mk", html: '<div class="pin is-posko" style="background:#10b981;color:#fff;transform:scale(1.1)"><svg class="ic sm"><use href="#i-shield"/></svg></div>', iconSize: [34, 34], iconAnchor: [17, 17] });
    const marker = L.marker(pts[0], { icon, interactive: false }).addTo(unitLayer);
    map.flyToBounds(L.latLngBounds(pts), { padding: [60, 60], maxZoom: 10, duration: 0.9 });
    showToast(`Mengirim unit dari ${posko.name} menuju ${rep.location_name}...`, "info");
    let step = 0;
    const totalSteps = Math.min(45, Math.max(15, pts.length));
    unitAnimTimer = setInterval(() => {
      step += 1;
      const idx = Math.min(pts.length - 1, Math.floor((step / totalSteps) * (pts.length - 1)));
      marker.setLatLng(pts[idx]);
      if (step >= totalSteps) {
        clearInterval(unitAnimTimer);
        unitAnimTimer = null;
        showToast(`Unit dari ${posko.name} tiba di lokasi ${rep.location_name}.`);
      }
    }, 65);
  }, 220);
}

/* ------------------------------------------------------------------ */
/* Pencarian & pintasan wilayah                                         */
/* ------------------------------------------------------------------ */
function buildRegionChips() {
  const box = $m("#region-chips"); if (!box || box.dataset.built) return;
  box.dataset.built = "1";
  box.innerHTML = REGION_VIEWS.map((v, i) => `<button type="button" class="chip" data-id="${v.id}" aria-pressed="${i === 0}">${esc(v.label)}</button>`).join("");
  box.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => {
    const v = REGION_VIEWS.find((x) => x.id === c.dataset.id);
    if (mapMode !== "leaflet") setMapMode("leaflet");
    ensureMap(); fitRegion(v); setActiveRegionChip(v.id);
  }));
  box.addEventListener("scroll", updateChipArrows, { passive: true });
  window.addEventListener("resize", updateChipArrows);
  requestAnimationFrame(updateChipArrows);
}
function scrollRegionChips(dir) {
  const box = $m("#region-chips"); if (!box) return;
  box.scrollBy({ left: dir * 180, behavior: "smooth" });
}
function updateChipArrows() {
  const box = $m("#region-chips"), prev = $m("#chips-prev"), next = $m("#chips-next");
  if (!box || !prev || !next) return;
  prev.disabled = box.scrollLeft <= 2;
  next.disabled = box.scrollLeft + box.clientWidth >= box.scrollWidth - 2;
}
function setActiveRegionChip(id) { document.querySelectorAll("#region-chips .chip").forEach((c) => c.setAttribute("aria-pressed", c.dataset.id === id)); }

(function initSearch() {
  document.addEventListener("DOMContentLoaded", () => {
    const input = $m("#map-q"), pop = $m("#search-pop"); if (!input) return;
    let items = [], kb = -1, t;
    const norm = (s) => String(s || "").toLowerCase();
    const render = () => {
      if (!items.length) { pop.innerHTML = `<div class="empty" style="padding:18px"><span>Tidak ada hasil</span></div>`; return; }
      let last = "", html = "";
      items.forEach((it, i) => {
        if (it.group !== last) { html += `<div class="sp-head">${esc(it.group)}</div>`; last = it.group; }
        html += `<button type="button" class="sp-item ${i === kb ? "kb" : ""}" data-i="${i}"><span class="sp-ic"><svg class="ic sm"><use href="#i-${it.icon}"/></svg></span><span style="min-width:0"><b>${esc(it.title)}</b><small>${esc(it.sub)}</small></span></button>`;
      });
      pop.innerHTML = html;
      pop.querySelectorAll(".sp-item").forEach((b) => b.addEventListener("click", () => choose(items[+b.dataset.i])));
    };
    const search = () => {
      const q = norm(input.value).trim();
      if (!q) { pop.hidden = true; return; }
      const prov = META.provinces.filter((p) => norm(p.name).includes(q) || norm(p.group).includes(q)).slice(0, 5).map((p) => ({ group: "Provinsi", icon: "map", title: p.name, sub: p.group, kind: "prov", p }));
      const nodes = graphData.nodes.filter((n) => norm(n.name).includes(q) || norm(n.id).includes(q)).slice(0, 5).map((n) => ({ group: "Posko & titik", icon: NODE_META[n.node_type].glyph, title: n.name, sub: nodeTypeLabel(n.node_type), kind: "node", n }));
      const reps = reportsData.filter((r) => r.lat != null && (norm(r.location_name).includes(q) || norm(r.province).includes(q) || norm(r.description).includes(q))).slice(0, 5).map((r) => ({ group: "Laporan", icon: "flag", title: r.location_name, sub: `${r.province} · ${r.severity}`, kind: "rep", r }));
      items = [...prov, ...nodes, ...reps]; kb = -1; pop.hidden = false; render();
    };
    const choose = (it) => {
      pop.hidden = true; input.value = it.title; input.blur();
      if (it.kind === "prov") { setMapMode("leaflet"); ensureMap(); map.flyTo([it.p.lat, it.p.lng], 7, { duration: 1.2 }); setActiveRegionChip(null); }
      else if (it.kind === "node") { if (mapMode === "leaflet" && map) map.flyTo([it.n.lat, it.n.lng], 11, { duration: 1.1 }); openPlace("node", it.n, null); }
      else { setMapMode("leaflet"); openPlace("report", it.r, reportMarkers.get(it.r.id) || null); map.flyTo([it.r.lat, it.r.lng], 12, { duration: 1.1 }); }
    };
    input.addEventListener("input", () => { clearTimeout(t); t = setTimeout(search, 80); });
    input.addEventListener("focus", search);
    input.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { pop.hidden = true; input.blur(); }
      else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); kb = (kb + (e.key === "ArrowDown" ? 1 : -1) + items.length) % Math.max(items.length, 1); render(); }
      else if (e.key === "Enter" && items[kb >= 0 ? kb : 0]) { e.preventDefault(); choose(items[kb >= 0 ? kb : 0]); }
    });
    document.addEventListener("pointerdown", (e) => { if (!e.target.closest(".map-search")) pop.hidden = true; });
  });
})();

function locateMe(forReport) {
  if (!navigator.geolocation) { showToast("Perangkat ini tidak mendukung lokasi.", "error"); return; }
  ensureMap();
  navigator.geolocation.getCurrentPosition((pos) => {
    const ll = L.latLng(pos.coords.latitude, pos.coords.longitude);
    if (!inBounds(ll.lat, ll.lng)) { showToast("Lokasi Anda berada di luar wilayah Indonesia.", "info"); return; }
    meLayer.clearLayers();
    L.marker(ll, { icon: L.divIcon({ className: "mk", html: '<div class="me"></div>', iconSize: [20, 20], iconAnchor: [10, 10] }), interactive: false }).addTo(meLayer);
    map.flyTo(ll, 14, { duration: 1.1 });
    if (forReport === true || reportMode) setTimeout(() => dropDraft(ll), 1100);
  }, () => showToast("Izin lokasi ditolak atau tidak tersedia.", "error"), { enableHighAccuracy: true, timeout: 9000 });
}

/* ------------------------------------------------------------------ */
/* Lapor titik api: tandai pin di peta                                  */
/* ------------------------------------------------------------------ */
function startReport() {
  switchTab("map");
  setTimeout(() => { ensureMap(); setMapMode("leaflet"); enterReportMode(); }, 80);
}
function enterReportMode() {
  if (!map) return;
  reportMode = true; setSelected(null);
  $m("#map-stage").classList.add("reporting");
  if (!draft) { showCard(null); $m("#rm-banner").classList.add("show"); }
  else showCard("report");
}
function exitReportMode(silent) {
  reportMode = false; draft = null;
  $m("#map-stage").classList.remove("reporting");
  $m("#rm-banner").classList.remove("show");
  if (draftMarker && map) { map.removeLayer(draftMarker); draftMarker = null; }
  if (!silent) { showCard("route"); if (isMobile() && !routeUserOpened) $m("#card-route").classList.add("peek"); }
}
function onMapClick(e) {
  if (reportMode) { dropDraft(e.latlng); return; }
  closePlace(); $m("#search-pop").hidden = true;
}

function dropDraft(latlng) {
  if (!inBounds(latlng.lat, latlng.lng)) { showToast("Titik berada di luar wilayah Indonesia.", "error"); return; }
  if (!reportMode) enterReportMode();
  $m("#rm-banner").classList.remove("show");
  setSelected(null);
  const first = !draftMarker;
  if (first) {
    draftMarker = L.marker(latlng, { icon: draftIcon(), draggable: true, keyboard: false, zIndexOffset: 2000 }).addTo(map);
    draftMarker.on("dragstart", () => liftPin(true));
    draftMarker.on("dragend", () => { liftPin(false); onDraftMoved(draftMarker.getLatLng()); });
  } else {
    draftMarker.setLatLng(latlng);
    const pin = draftMarker._icon && draftMarker._icon.querySelector(".pin");
    if (pin) { pin.classList.remove("drop"); void pin.offsetWidth; pin.classList.add("drop"); }
  }
  if (navigator.vibrate) try { navigator.vibrate(10); } catch (e) {}
  if (first || !draft) {
    draft = { lat: latlng.lat, lng: latlng.lng, province: nearestProvince(latlng.lat, latlng.lng), provRefined: false, severity: "Sedang", tags: new Set(), name: "", nameTouched: false, desc: "" };
    buildReportSheet();
  }
  onDraftMoved(latlng, true);
  showCard("report");
  keepPinVisible(latlng);
}
function liftPin(on) { const pin = draftMarker && draftMarker._icon && draftMarker._icon.querySelector(".pin"); if (pin) { pin.classList.remove("drop"); pin.classList.toggle("lifted", on); } }
function keepPinVisible(latlng) {
  const p = map.latLngToContainerPoint(latlng), size = map.getSize();
  if (!isMobile()) { const minX = 450; if (p.x < minX) map.panBy([p.x - minX - 40, 0], { duration: 0.6 }); }
  else if (p.y > size.y * 0.42) map.panBy([0, p.y - size.y * 0.3], { duration: 0.6 });
}

function nearestProvince(lat, lng) {
  let best = null, bd = Infinity;
  META.provinces.forEach((p) => { const d = (p.lat - lat) ** 2 + ((p.lng - lng) * Math.cos((lat * Math.PI) / 180)) ** 2; if (d < bd) { bd = d; best = p.name; } });
  return best || "Kalimantan Tengah";
}
function matchProvince(state) {
  if (!state) return null;
  let s = state.toLowerCase().replace(/^provinsi\s+/, "").trim();
  if (s.includes("daerah khusus ibukota") || s === "jakarta") s = "dki jakarta";
  if (s.includes("istimewa yogyakarta") || s.includes("special region of yogyakarta")) s = "di yogyakarta";
  const hit = META.provinces.find((p) => p.name.toLowerCase() === s);
  return hit ? hit.name : null;
}

async function reverseGeocode(lat, lng) {
  const key = lat.toFixed(3) + "," + lng.toFixed(3);
  if (geoCache.has(key)) return geoCache.get(key);
  const ctrl = new AbortController(), t = setTimeout(() => ctrl.abort(), 5500);
  try {
    const res = await fetch(`https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=14&accept-language=id&lat=${lat}&lon=${lng}`, { signal: ctrl.signal, headers: { Accept: "application/json" } });
    if (!res.ok) throw new Error("geocode");
    const j = await res.json(), a = j.address || {};
    const primary = a.village || a.suburb || a.hamlet || a.town || a.city_district || a.city || a.municipality || j.name || "";
    const second = a.county || a.city || a.state_district || "";
    const name = [primary, second].filter((v, i, arr) => v && arr.indexOf(v) === i).join(", ");
    const out = { name, province: matchProvince(a.state) };
    geoCache.set(key, out); return out;
  } catch (e) { return null; } finally { clearTimeout(t); }
}

async function onDraftMoved(latlng, initial) {
  if (!draft) return;
  draft.lat = latlng.lat; draft.lng = latlng.lng;
  const c = document.getElementById("rp-coord"); if (c) c.textContent = fmtCoord(draft.lat, draft.lng);
  draft.provRefined = false;
  draft.province = nearestProvince(draft.lat, draft.lng);
  const ps = document.getElementById("rp-prov"); if (ps) ps.value = draft.province;
  const h = document.getElementById("rp-prov-hint"); if (h) h.textContent = "otomatis dari titik peta";
  const geo = document.getElementById("rp-geo");
  if (geo) geo.innerHTML = '<div class="place-skel"></div>';
  const token = ++geoToken;
  const r = await reverseGeocode(draft.lat, draft.lng);
  if (token !== geoToken || !draft) return;
  if (r && r.name) {
    if (geo) geo.innerHTML = `<span class="muted" style="font-size:13.5px">Dekat <b style="color:var(--text)">${esc(r.name)}</b></span>`;
    if (!draft.nameTouched) { draft.name = r.name; const n = document.getElementById("rp-name"); if (n) n.value = r.name; }
    if (r.province) { draft.province = r.province; draft.provRefined = true; const ps = document.getElementById("rp-prov"); if (ps) { ps.value = r.province; } const h = document.getElementById("rp-prov-hint"); if (h) h.textContent = "terdeteksi"; }
  } else if (geo) {
    geo.innerHTML = '<span class="faint" style="font-size:13px">Nama lokasi otomatis tidak tersedia. Isi manual di bawah.</span>';
  }
}

function buildReportSheet() {
  const provs = {};
  META.provinces.forEach((p) => { (provs[p.group] = provs[p.group] || []).push(p.name); });
  const opts = Object.entries(provs).map(([g, list]) => `<optgroup label="${esc(g)}">${list.map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join("")}</optgroup>`).join("");
  $m("#report-inner").innerHTML = `
    <div class="fc-head"><div><h3>Laporkan titik api</h3><p>Geser pin untuk menyesuaikan lokasi.</p></div>
      <button type="button" class="icon-btn" onclick="exitReportMode()" aria-label="Batalkan laporan"><svg class="ic sm"><use href="#i-x"/></svg></button></div>
    <div class="fc-body scroll">
      <div class="stack" style="gap:9px">
        <div class="sheet-label"><svg class="ic sm"><use href="#i-pin"/></svg>Lokasi di peta</div>
        <div id="rp-geo" style="min-height:22px"><div class="place-skel"></div></div>
        <span class="coord mono" style="align-self:flex-start" id="rp-coord"></span>
      </div>
      <div class="field"><label for="rp-name">Nama lokasi</label><input id="rp-name" class="input" maxlength="120" placeholder="mis. Desa Tumbang Nusa" autocomplete="off" /></div>
      <div class="field"><label for="rp-prov">Provinsi <span id="rp-prov-hint" class="faint" style="font-weight:500">otomatis dari titik peta</span></label><select id="rp-prov" class="select" disabled aria-readonly="true">${opts}</select></div>
      <div class="field"><span class="label">Tingkat keparahan</span>
        <div class="seg full sev-seg" id="rp-sev" role="group" aria-label="Tingkat keparahan"><span class="seg-thumb"></span>
          ${SEVERITIES.map((s) => `<button type="button" data-v="${s}" class="${s === "Sedang" ? "is-active" : ""}"><span class="sdot"></span>${s}</button>`).join("")}</div></div>
      <div class="field"><span class="label">Yang terlihat</span>
        <div class="chips" id="rp-tags">${QUICK_TAGS.map((t) => `<button type="button" class="chip" aria-pressed="false" data-t="${esc(t)}">${esc(t)}</button>`).join("")}</div></div>
      <div class="field"><label for="rp-desc" style="display:flex;justify-content:space-between;align-items:center"><span>Keterangan tambahan</span><span id="rp-desc-count" class="faint" style="font-weight:500">0 / 300</span></label><textarea id="rp-desc" class="textarea" rows="3" maxlength="300" placeholder="Arah angin, jarak dari jalan, kondisi sekitar"></textarea></div>
    </div>
    <div class="fc-foot">
      <div class="field-error" id="rp-err" hidden></div>
      <button type="button" class="btn btn-fire lg block" id="rp-submit" onclick="submitDraft()">
        <span class="btn-label"><svg class="ic"><use href="#i-flag"/></svg>Kirim laporan</span>
        <span class="btn-state"><span class="spinner st-spin"></span><span class="st-done"><svg class="ic"><use href="#i-check"/></svg></span></span></button>
    </div>`;
  const sev = $m("#rp-sev"); Seg.init(sev);
  sev.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => { draft.severity = b.dataset.v; Seg.select(sev, b.dataset.v); }));
  $m("#rp-tags").querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => {
    const on = c.getAttribute("aria-pressed") !== "true"; c.setAttribute("aria-pressed", on);
    on ? draft.tags.add(c.dataset.t) : draft.tags.delete(c.dataset.t);
  }));
  $m("#rp-name").addEventListener("input", (e) => { draft.name = e.target.value; draft.nameTouched = true; });
  $m("#rp-desc").addEventListener("input", (e) => {
    draft.desc = e.target.value.slice(0, 300);
    const cnt = document.getElementById("rp-desc-count");
    if (cnt) cnt.textContent = `${draft.desc.length} / 300`;
    $m("#rp-err").hidden = true;
  });
  $m("#rp-prov").value = draft.province;
  requestAnimationFrame(() => Seg.sync(sev, false));
}

async function submitDraft() {
  if (!draft) return;
  const err = $m("#rp-err"), btn = $m("#rp-submit");
  const tags = [...draft.tags];
  const description = [draft.desc.trim(), tags.length ? `Terlihat: ${tags.join(", ").toLowerCase()}.` : ""].filter(Boolean).join("\n");
  if (!description) {
    err.innerHTML = '<svg class="ic sm"><use href="#i-alert"/></svg>Pilih yang terlihat atau tulis keterangan singkat.'; err.hidden = false;
    err.style.animation = "none"; void err.offsetWidth; err.style.animation = "shake .5s var(--ease-out)"; return;
  }
  btnState(btn, "loading");
  try {
    const res = await apiFetch("/api/reports", { method: "POST", body: JSON.stringify({
      location_name: draft.name.trim(), province: draft.province, severity: draft.severity, description, lat: draft.lat, lng: draft.lng }) });
    btnState(btn, "done", 900);
    const rep = res.report;
    reportsData = [rep, ...reportsData];
    if (draftMarker) { map.removeLayer(draftMarker); draftMarker = null; }
    reportMode = false; $m("#map-stage").classList.remove("reporting");
    renderMapLayers();
    const mk = reportMarkers.get(rep.id);
    if (mk && mk._icon) { const pin = mk._icon.querySelector(".pin"); if (pin) { pin.classList.add("drop", "arrive"); } }
    setTimeout(() => showReportSuccess(rep, res.queue_position), 650);
    if (typeof refreshBadges === "function") refreshBadges();
  } catch (e) {
    btnState(btn, null);
    err.innerHTML = `<svg class="ic sm"><use href="#i-alert"/></svg>${esc(e.message)}`; err.hidden = false;
    showToast(e.message, true);
  }
}
function showReportSuccess(rep, pos) {
  draft = null;
  $m("#report-inner").innerHTML = `
    <div class="fc-body"><div class="success-view">
      <div class="success-ring"><svg class="ic"><use href="#i-check"/></svg></div>
      <h3 style="font:700 20px var(--font-display);letter-spacing:-.025em">Laporan terkirim</h3>
      <p class="muted" style="max-width:30ch">${esc(rep.location_name)} masuk antrean untuk diverifikasi petugas.</p>
      <div style="margin-top:4px"><div class="queue-pos">#${Number(pos) || ""}</div><div class="faint" style="font-size:12.5px">posisi dalam antrean</div></div>
      <div style="display:flex;gap:8px;width:100%;margin-top:8px">
        <button type="button" class="btn btn-tonal" style="flex:1" onclick="enterReportMode()"><span class="btn-label">Laporkan lagi</span></button>
        <button type="button" class="btn btn-primary" style="flex:1" onclick="finishReport(${Number(rep.id)})"><span class="btn-label">Selesai</span></button></div>
    </div></div>`;
  showCard("report");
  showToast("Laporan terkirim ke antrean.");
}
function finishReport(id) {
  showCard("route"); if (isMobile() && !routeUserOpened) $m("#card-route").classList.add("peek");
  const r = reportsData.find((x) => x.id === id), mk = reportMarkers.get(id);
  if (r && mk) setTimeout(() => openPlace("report", r, mk), 300);
}

/* ------------------------------------------------------------------ */
/* Sheet bawah di ponsel: seret dengan momentum (proyeksi ala Apple)   */
/* ------------------------------------------------------------------ */
function initSheets() {
  document.querySelectorAll(".float-card").forEach((card) => {
    if (card.dataset.drag) return; card.dataset.drag = "1";
    const g = card.querySelector(".grabber"); if (!g) return;
    const project = (v) => (v / 1000) * 0.998 / (1 - 0.998);
    let startY = 0, base = 0, lastY = 0, lastT = 0, v = 0, moved = false, active = false;
    const peekOff = () => card.offsetHeight - 112;
    g.addEventListener("pointerdown", (e) => {
      active = true; moved = false; g.setPointerCapture(e.pointerId);
      startY = lastY = e.clientY; lastT = performance.now(); v = 0; base = card.classList.contains("peek") ? peekOff() : 0;
      card.style.transition = "none";
    });
    g.addEventListener("pointermove", (e) => {
      if (!active) return;
      const dy = e.clientY - startY; if (Math.abs(dy) > 4) moved = true;
      let y = base + dy; if (y < 0) y = -Math.sqrt(-y) * 3;                      // karet di tepi atas
      card.style.transform = `translateY(${y}px)`;
      const now = performance.now(); v = (e.clientY - lastY) / Math.max(1, now - lastT) * 1000; lastY = e.clientY; lastT = now;
    });
    const end = () => {
      if (!active) return; active = false; card.style.transition = "";
      const cur = base + (lastY - startY), proj = cur + project(v), max = peekOff();
      card.style.transform = "";
      if (!moved) { card.classList.toggle("peek"); return; }
      if (card.dataset.sheet === "dismiss" && proj > max * 0.85) { closePlace(); return; }
      card.classList.toggle("peek", proj > max * 0.5);
    };
    g.addEventListener("pointerup", end); g.addEventListener("pointercancel", end);
  });
}
