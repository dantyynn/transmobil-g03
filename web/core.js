/* TransMobil — socle : appels API, formats, carte, graphiques SVG, navigation. */
"use strict";

const TM = {
  network: null, stops: {}, lines: {}, health: null, maps: [], pages: {},
};

/* ---------- outils ---------- */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fr = (x, d = 1) => Number(x).toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = (x, d = 1) => `${fr(x * 100, d)} %`;
const minutes = (x) => (x >= 10 ? `${Math.round(x)} min` : `${fr(x, 1)} min`);
const pad = (n) => String(n).padStart(2, "0");
const hm = (d) => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
const addMin = (d, m) => new Date(d.getTime() + m * 60000);
const isoLocal = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:00`;
const dateFr = (d) => d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
const norm = (s) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const modeColor = (mode) => cssVar(`--${mode}`) || cssVar("--accent");
const MODE = { brt: "BRT", bus: "Bus", minibus: "Minibus" };
const LABEL = {
  sec: "temps sec", pluie_legere: "pluie légère", forte_pluie: "forte pluie",
  aucun: "aucun événement", marche: "jour de marché", match: "match", fete_religieuse: "fête religieuse",
  creuse: "heure creuse", pointe: "heure de pointe",
};
const WEATHER_ICON = { sec: "☀️", pluie_legere: "🌦️", forte_pluie: "🌧️" };
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const badge = (lineId, mode) => `<span class="line-badge mode-${esc(mode)}">${esc(lineId)}</span>`;
const BUS_SVG = '<svg class="logo-glyph" viewBox="9 9 46 46"><path class="bl" d="M25 16H16v32h9"/><path class="br" d="M39 16h9v32h-9"/><path class="trail" d="M22 32h10"/><circle class="dot" cx="37" cy="32" r="5.5"/></svg>';

async function api(path, { method = "GET", body, timeout = 30000 } = {}) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), timeout);
  try {
    const r = await fetch(path, {
      method, signal: ctrl.signal,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = r.status === 204 ? null : await r.json().catch(() => null);
    return { ok: r.ok, status: r.status, data };
  } catch (e) {
    return { ok: false, status: 0, data: { detail: e.name === "AbortError" ? "délai dépassé" : "service injoignable" } };
  } finally {
    clearTimeout(t);
  }
}
const detail = (res) => {
  const d = res.data && res.data.detail;
  return Array.isArray(d) ? d.map((x) => x.msg).join(" ; ") : d || `erreur ${res.status}`;
};

function toast(text, kind = "") {
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = text;
  $("#toasts").append(el);
  setTimeout(() => el.remove(), 4200);
}

/* ---------- infobulle partagée ---------- */
const tip = document.createElement("div");
tip.className = "tip";
document.body.append(tip);
function showTip(html, ev) {
  tip.innerHTML = html;
  tip.style.display = "block";
  const w = tip.offsetWidth, h = tip.offsetHeight;
  let x = ev.clientX + 16, y = ev.clientY - h - 12;
  if (x + w > innerWidth - 8) x = ev.clientX - w - 16;
  if (y < 8) y = ev.clientY + 18;
  tip.style.left = `${x}px`;
  tip.style.top = `${y}px`;
}
const hideTip = () => { tip.style.display = "none"; };

/* ---------- thème ---------- */
function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem("tm-theme", theme);
  TM.maps.forEach((m) => m._tm_setTiles && m._tm_setTiles());
  const page = currentPage();
  if (TM.pages[page] && TM.pages[page].onTheme) TM.pages[page].onTheme();
}
$("#theme-toggle").addEventListener("click", () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));
document.documentElement.dataset.theme = localStorage.getItem("tm-theme") || "dark";

/* ---------- carte (Leaflet, fond CARTO) ---------- */
function makeMap(el, opts = {}) {
  const map = L.map(el, { zoomControl: false, attributionControl: true, ...opts }).setView([14.74, -17.38], 11);
  L.control.zoom({ position: "bottomright" }).addTo(map);
  let tiles = null;
  map._tm_setTiles = () => {
    if (tiles) tiles.remove();
    // Tuiles OpenStreetMap (sans clé) ; le thème sombre les filtre en CSS (.leaflet-tile-pane).
    tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">contributeurs OpenStreetMap</a>',
    }).addTo(map);
    tiles.bringToBack();
  };
  map._tm_setTiles();
  TM.maps.push(map);
  return map;
}
function disposeMaps() {
  TM.maps.forEach((m) => m.remove());
  TM.maps = [];
}
const ll = (sid) => [TM.stops[sid].lat, TM.stops[sid].lon];
function segment(lineId, a, b) {
  const seq = TM.lines[lineId].stops;
  const i = seq.indexOf(a), j = seq.indexOf(b);
  const part = seq.slice(Math.min(i, j), Math.max(i, j) + 1);
  return i <= j ? part : part.reverse();
}
function drawNetwork(map, { opacity = 0.55, weight = 3, onClick } = {}) {
  const group = L.layerGroup().addTo(map);
  Object.values(TM.lines).forEach((ln) => {
    const pl = L.polyline(ln.stops.map(ll), { color: modeColor(ln.mode), weight, opacity, lineCap: "round", lineJoin: "round" });
    pl.bindTooltip(`Ligne ${ln.line_id} · ${MODE[ln.mode]}`, { sticky: true });
    if (onClick) pl.on("click", () => onClick(ln.line_id));
    pl.addTo(group);
    pl._tm_line = ln.line_id;
  });
  return group;
}
function endPin(color) {
  return L.divIcon({ className: "", html: `<div class="pin-end" style="background:${color}"></div>`, iconSize: [22, 22], iconAnchor: [11, 11] });
}

/* ---------- graphiques SVG ---------- */
const NS = "http://www.w3.org/2000/svg";
function svgEl(tag, attrs = {}, parent) {
  const el = document.createElementNS(NS, tag);
  Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v));
  if (parent) parent.append(el);
  return el;
}
function scale(d0, d1, r0, r1) {
  return (v) => r0 + ((v - d0) / (d1 - d0 || 1)) * (r1 - r0);
}

/**
 * Courbes sur un axe de temps partagé.
 * series : [{ name, color, points: [{ x: Date, y }] }] ; refs : [{ y, label, color }]
 */
function lineChart(container, series, { height = 300, yMin, yMax, yFmt = (v) => v, refs = [], area = false, endLabels = true } = {}) {
  container.innerHTML = "";
  const W = Math.max(container.clientWidth, 320), H = height;
  const m = { t: 14, r: endLabels ? 74 : 16, b: 28, l: 46 };
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img" }, container);
  const xs = series[0].points.map((p) => p.x);
  const all = series.flatMap((s) => s.points.map((p) => p.y));
  const y0 = yMin ?? Math.min(...all), y1 = yMax ?? Math.max(...all);
  const X = scale(xs[0], xs[xs.length - 1], m.l, W - m.r), Y = scale(y0, y1, H - m.b, m.t);
  const grid = svgEl("g", { class: "grid" }, svg);
  for (let k = 0; k <= 4; k++) {
    const v = y0 + ((y1 - y0) * k) / 4;
    svgEl("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v) }, grid);
    svgEl("text", { x: m.l - 8, y: Y(v) + 4, "text-anchor": "end" }, svg).textContent = yFmt(v);
  }
  const ticks = Math.min(8, xs.length);
  for (let k = 0; k < ticks; k++) {
    const d = xs[Math.round((k * (xs.length - 1)) / Math.max(ticks - 1, 1))];
    svgEl("text", { x: X(d), y: H - 8, "text-anchor": "middle" }, svg).textContent = `${pad(d.getDate())}/${pad(d.getMonth() + 1)}`;
  }
  refs.forEach((r) => {
    svgEl("line", { x1: m.l, x2: W - m.r, y1: Y(r.y), y2: Y(r.y), stroke: r.color, class: "ref" }, svg);
    svgEl("text", { x: m.l + 6, y: Y(r.y) - 5 }, svg).textContent = r.label;
  });
  series.forEach((s) => {
    const d = s.points.map((p, i) => `${i ? "L" : "M"}${X(p.x).toFixed(1)},${Y(Math.max(y0, Math.min(y1, p.y))).toFixed(1)}`).join("");
    if (area) {
      const base = `L${X(s.points[s.points.length - 1].x)},${Y(y0)}L${X(s.points[0].x)},${Y(y0)}Z`;
      svgEl("path", { d: d + base, fill: s.color, "fill-opacity": 0.12, stroke: "none" }, svg);
    }
    svgEl("path", { d, stroke: s.color, "stroke-width": 2.2, fill: "none" }, svg);
    if (endLabels) {
      const last = s.points[s.points.length - 1];
      const t = svgEl("text", { x: X(last.x) + 8, y: Y(last.y) + 4 }, svg);
      t.textContent = s.name;
      t.style.fill = cssVar("--text");
    }
  });
  // survol : réticule + valeurs du jour
  const cross = svgEl("line", { y1: m.t, y2: H - m.b, stroke: cssVar("--faint"), "stroke-dasharray": "3 3", opacity: 0 }, svg);
  const dots = series.map((s) => svgEl("circle", { r: 4.5, fill: s.color, stroke: cssVar("--surface"), "stroke-width": 2, opacity: 0 }, svg));
  const hit = svgEl("rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, fill: "transparent", stroke: "none" }, svg);
  hit.addEventListener("mousemove", (ev) => {
    const box = svg.getBoundingClientRect();
    const px = ((ev.clientX - box.left) / box.width) * W;
    let i = 0, best = Infinity;
    xs.forEach((x, k) => { const dd = Math.abs(X(x) - px); if (dd < best) { best = dd; i = k; } });
    cross.setAttribute("x1", X(xs[i])); cross.setAttribute("x2", X(xs[i])); cross.setAttribute("opacity", 1);
    const rows = series.map((s, k) => {
      const p = s.points[i];
      if (!p) return "";
      dots[k].setAttribute("cx", X(p.x)); dots[k].setAttribute("cy", Y(p.y)); dots[k].setAttribute("opacity", 1);
      return `<div class="r"><span><i style="background:${s.color}"></i>${esc(s.name)}</span><b>${yFmt(p.y)}</b></div>`;
    }).join("");
    showTip(`<div style="margin-bottom:4px;color:var(--muted)">${xs[i].toLocaleDateString("fr-FR")}</div>${rows}`, ev);
  });
  hit.addEventListener("mouseleave", () => { cross.setAttribute("opacity", 0); dots.forEach((d) => d.setAttribute("opacity", 0)); hideTip(); });
}

/* ---------- navigation ---------- */
const currentPage = () => (location.hash.replace(/^#\//, "") || "trajet").split("?")[0];
async function route() {
  const page = TM.pages[currentPage()] ? currentPage() : "trajet";
  $$(".nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === page));
  disposeMaps();
  hideTip();
  const view = $("#view");
  view.innerHTML = "";
  await TM.pages[page].render(view);
  view.focus({ preventScroll: true });
}
window.addEventListener("hashchange", route);
let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    const p = TM.pages[currentPage()];
    if (p && p.onResize) p.onResize();
  }, 200);
});

// Écran d'ouverture : visible au moins 2,7 s (le temps de l'animation du logo), puis fondu.
const SPLASH_T0 = performance.now();
function hideSplash() {
  const sp = document.getElementById("splash");
  if (!sp) return;
  const wait = Math.max(0, 2700 - (performance.now() - SPLASH_T0));
  setTimeout(() => { sp.classList.add("out"); setTimeout(() => sp.remove(), 600); }, wait);
}

async function boot() {
  const [h, n] = await Promise.all([api("/health"), api("/network")]);
  hideSplash();
  const st = $("#status");
  if (!h.ok || !n.ok) {
    st.className = "status off";
    st.lastElementChild.textContent = "Service indisponible";
    $("#view").innerHTML = '<div class="page"><div class="callout bad"><span class="ico">⛔</span><div><b>Le service de prédiction ne répond pas.</b><br>Vérifiez que l\'API tourne, puis rechargez la page.</div></div></div>';
    return;
  }
  TM.health = h.data;
  TM.network = n.data;
  n.data.stops.forEach((s) => { TM.stops[s.stop_id] = s; });
  n.data.lines.forEach((l) => { TM.lines[l.line_id] = l; });
  Object.values(TM.stops).forEach((s) => { s.lines = Object.values(TM.lines).filter((l) => l.stops.includes(s.stop_id)); });
  st.className = "status on";
  st.lastElementChild.textContent = `En ligne · ${fr(h.data.n_feedback, 0)} retours`;
  route();
}
document.addEventListener("DOMContentLoaded", boot);
