// Hybrid Map Visualization: Light-mode Leaflet.js (Kalimantan) + Crisp Stitch SVG Schematic Graph

let leafletMap = null;
let leafletLayerGroup = null;
let currentGraphData = { nodes: [], edges: [] };
let currentHighlightedPath = [];
let mapMode = "leaflet";

const NODE_COLORS = {
  posko: "#0F172A",       // Charcoal ink
  water: "#0284C7",       // Sky blue
  hotspot: "#C2410C",     // Burnt terracotta
  evacuation: "#15803D",  // Forest green
};

function initLeafletMap() {
  if (leafletMap || typeof L === "undefined") return;
  leafletMap = L.map("leaflet-map").setView([-1.65, 113.5], 6);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(leafletMap);
  leafletLayerGroup = L.layerGroup().addTo(leafletMap);
}

function setMapMode(mode) {
  mapMode = mode;
  const leafletEl = document.getElementById("leaflet-map");
  const svgWrap = document.getElementById("svg-map-wrap");
  const btnLeaflet = document.getElementById("btn-mode-leaflet");
  const btnSvg = document.getElementById("btn-mode-svg");

  if (mode === "leaflet") {
    leafletEl.classList.remove("hidden");
    svgWrap.classList.add("hidden");
    btnLeaflet.className = "px-3 py-1.5 text-xs font-medium rounded-md bg-white text-slate-900 border border-slate-200 transition-colors";
    btnSvg.className = "px-3 py-1.5 text-xs font-medium rounded-md text-slate-600 hover:text-slate-900 transition-colors";
    if (leafletMap) setTimeout(() => leafletMap.invalidateSize(), 100);
  } else {
    leafletEl.classList.add("hidden");
    svgWrap.classList.remove("hidden");
    btnSvg.className = "px-3 py-1.5 text-xs font-medium rounded-md bg-white text-slate-900 border border-slate-200 transition-colors";
    btnLeaflet.className = "px-3 py-1.5 text-xs font-medium rounded-md text-slate-600 hover:text-slate-900 transition-colors";
  }
  renderGraphVisuals(currentGraphData, currentHighlightedPath);
}

function isEdgeInPath(src, dst, path) {
  for (let i = 0; i < path.length - 1; i++) {
    if ((path[i] === src && path[i + 1] === dst) || (path[i] === dst && path[i + 1] === src)) {
      return true;
    }
  }
  return false;
}

function renderGraphVisuals(graphData, highlightedPath = []) {
  currentGraphData = graphData;
  currentHighlightedPath = highlightedPath;
  const nodeMap = Object.fromEntries(graphData.nodes.map((n) => [n.id, n]));

  const metaEl = document.getElementById("graph-meta");
  if (metaEl) {
    metaEl.textContent = `V = ${graphData.nodes.length} Simpul • E = ${graphData.edges.length} Sisi`;
  }

  // 1. Render Leaflet
  if (typeof L !== "undefined") {
    initLeafletMap();
    if (leafletLayerGroup) {
      leafletLayerGroup.clearLayers();
      // On Leaflet, keep the map clean by only drawing edges on the active searched route
      if (highlightedPath.length > 1) {
        graphData.edges.forEach((edge) => {
          const a = nodeMap[edge.src];
          const b = nodeMap[edge.dst];
          if (!a || !b) return;
          if (!isEdgeInPath(edge.src, edge.dst, highlightedPath)) return;
          const poly = L.polyline(
            [
              [a.lat, a.lng],
              [b.lat, b.lng],
            ],
            {
              color: "#C2410C",
              weight: 4.5,
              dashArray: "8,5",
              opacity: 0.95,
            }
          );
          poly.bindTooltip(`${edge.src} ↔ ${edge.dst} (${edge.distance_km} km)`);
          poly.addTo(leafletLayerGroup);
        });
      }

      graphData.nodes.forEach((node) => {
        const inPath = highlightedPath.includes(node.id);
        const marker = L.circleMarker([node.lat, node.lng], {
          radius: inPath ? 10 : 7,
          fillColor: NODE_COLORS[node.node_type] || "#0F172A",
          color: inPath ? "#C2410C" : "#FFFFFF",
          weight: inPath ? 3 : 2,
          fillOpacity: 0.95,
        });
        marker.bindPopup(`<strong>${node.name}</strong><br/>ID: ${node.id}<br/>Tipe: ${node.node_type}`);
        marker.addTo(leafletLayerGroup);
      });
    }
  }

  // 2. Render Crisp Light-Mode SVG Schematic Graph
  const svg = document.getElementById("svg-graph");
  if (!svg) return;
  let html = `
    <defs>
      <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse">
        <path d="M 40 0 L 0 0 0 40" fill="none" stroke="#E2E8F0" stroke-width="0.75" />
      </pattern>
    </defs>
    <rect width="700" height="420" rx="6" fill="url(#grid)" />
    <path d="M70,120 L210,75 L390,65 L590,95 L650,185 L565,305 L465,385 L270,350 L110,275 Z"
          fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.5" />
  `;

  graphData.edges.forEach((edge) => {
    const a = nodeMap[edge.src];
    const b = nodeMap[edge.dst];
    if (!a || !b) return;
    const onPath = isEdgeInPath(edge.src, edge.dst, highlightedPath);
    const stroke = edge.status === "blocked" ? "#EF4444" : onPath ? "#C2410C" : "#CBD5E1";
    const dash = edge.status === "blocked" ? 'stroke-dasharray="5,5"' : onPath ? 'stroke-dasharray="6,4"' : "";
    html += `<line x1="${a.svg_x}" y1="${a.svg_y}" x2="${b.svg_x}" y2="${b.svg_y}" stroke="${stroke}" stroke-width="${onPath ? 3.5 : 2}" ${dash} />`;
    const mx = (a.svg_x + b.svg_x) / 2;
    const my = (a.svg_y + b.svg_y) / 2;
    html += `<text x="${mx}" y="${my - 4}" fill="${onPath ? "#C2410C" : "#64748B"}" font-family="JetBrains Mono, monospace" font-size="9" font-weight="${onPath ? "600" : "400"}" text-anchor="middle">${edge.distance_km}km</text>`;
  });

  graphData.nodes.forEach((node) => {
    const inPath = highlightedPath.includes(node.id);
    const fill = NODE_COLORS[node.node_type] || "#0F172A";
    const stroke = inPath ? "#C2410C" : "#FFFFFF";
    html += `<circle cx="${node.svg_x}" cy="${node.svg_y}" r="${inPath ? 9 : 7}" fill="${fill}" stroke="${stroke}" stroke-width="${inPath ? 3 : 2}" />`;
    html += `<text x="${node.svg_x}" y="${node.svg_y + 18}" fill="#0F172A" font-family="JetBrains Mono, monospace" font-size="9.5" font-weight="600" text-anchor="middle">${node.id}</text>`;
  });

  svg.innerHTML = html;
}
