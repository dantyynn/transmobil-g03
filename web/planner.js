/* TransMobil — page « Itinéraire » : recherche, trajets avec correspondance, carte, détails. */
"use strict";

(() => {
  const P = { origin: null, dest: null, mode: "depart", conf: 0.9, journeys: [], sel: 0, layer: null, map: null };

  /* ---------- sélecteur d'arrêt avec suggestions ---------- */
  function stopPicker(input, box, onPick) {
    let items = [], hl = -1;
    const list = Object.values(TM.stops);
    const render = () => {
      const q = norm(input.value.trim());
      items = (q ? list.filter((s) => norm(s.stop_name).includes(q) || norm(s.commune).includes(q)) : list)
        .sort((a, b) => (norm(a.stop_name).startsWith(q) ? 0 : 1) - (norm(b.stop_name).startsWith(q) ? 0 : 1) || a.stop_name.localeCompare(b.stop_name, "fr"))
        .slice(0, 8);
      hl = items.length ? 0 : -1;
      box.innerHTML = items.length
        ? items.map((s, i) => `<button type="button" data-i="${i}" class="${i === hl ? "hl" : ""}">
            <span class="dots">${s.lines.slice(0, 4).map((l) => `<i style="background:${modeColor(l.mode)}"></i>`).join("")}</span>
            <span class="name">${esc(s.stop_name)}</span><span class="commune">${esc(s.commune)}</span></button>`).join("")
        : '<div class="empty">Aucun arrêt ne correspond</div>';
      box.classList.add("open");
    };
    const pick = (s) => { input.value = s.stop_name; box.classList.remove("open"); onPick(s); };
    input.addEventListener("focus", () => { input.select(); render(); });
    input.addEventListener("input", () => { onPick(null); render(); });
    input.addEventListener("keydown", (e) => {
      if (!box.classList.contains("open")) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        hl = (hl + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
        $$("button", box).forEach((b, i) => b.classList.toggle("hl", i === hl));
      } else if (e.key === "Enter" && hl >= 0) { e.preventDefault(); pick(items[hl]); }
      else if (e.key === "Escape") box.classList.remove("open");
    });
    box.addEventListener("mousedown", (e) => {
      const b = e.target.closest("button[data-i]");
      if (b) { e.preventDefault(); pick(items[+b.dataset.i]); }
    });
    input.addEventListener("blur", () => setTimeout(() => box.classList.remove("open"), 120));
    return { set: (s) => { input.value = s ? s.stop_name : ""; } };
  }

  /* ---------- carte : trajet en surbrillance ---------- */
  function drawJourney(j) {
    if (P.layer) P.layer.remove();
    P.layer = L.layerGroup().addTo(P.map);
    const bounds = [];
    j.legs.forEach((leg, k) => {
      const pts = segment(leg.line_id, leg.origin_stop, leg.dest_stop).map(ll);
      bounds.push(...pts);
      const color = modeColor(leg.mode);
      L.polyline(pts, { color: cssVar("--bg"), weight: 11, opacity: 0.9 }).addTo(P.layer);
      L.polyline(pts, { color, weight: 6, opacity: 1, lineCap: "round", lineJoin: "round" })
        .bindTooltip(`Ligne ${leg.line_id} · ${MODE[leg.mode]}`, { sticky: true }).addTo(P.layer);
      pts.slice(1, -1).forEach((p, i) => {
        const sid = segment(leg.line_id, leg.origin_stop, leg.dest_stop)[i + 1];
        L.circleMarker(p, { radius: 4, color, weight: 2, fillColor: cssVar("--surface"), fillOpacity: 1 })
          .bindTooltip(TM.stops[sid].stop_name).addTo(P.layer);
      });
      if (k === 1) {
        L.circleMarker(pts[0], { radius: 9, color: "#fff", weight: 3, fillColor: cssVar("--accent-2"), fillOpacity: 1 })
          .bindTooltip(`Correspondance · ${TM.stops[leg.origin_stop].stop_name}`, { permanent: true, direction: "right", offset: [10, 0] }).addTo(P.layer);
      }
    });
    const o = j.legs[0].origin_stop, d = j.legs[j.legs.length - 1].dest_stop;
    L.marker(ll(o), { icon: endPin(cssVar("--ok")) }).bindTooltip(TM.stops[o].stop_name, { permanent: true, direction: "top", offset: [0, -12] }).addTo(P.layer);
    L.marker(ll(d), { icon: endPin(cssVar("--accent")) }).bindTooltip(TM.stops[d].stop_name, { permanent: true, direction: "top", offset: [0, -12] }).addTo(P.layer);
    const panelW = window.innerWidth > 760 ? 480 : 0;
    P.map.fitBounds(bounds, { paddingTopLeft: [panelW + 40, 60], paddingBottomRight: [60, 60], maxZoom: 14 });
  }
  function previewEnds() {
    if (P.layer) P.layer.remove();
    P.layer = L.layerGroup().addTo(P.map);
    const pts = [];
    [[P.origin, "--ok"], [P.dest, "--accent"]].forEach(([s, c]) => {
      if (!s) return;
      pts.push(ll(s.stop_id));
      L.marker(ll(s.stop_id), { icon: endPin(cssVar(c)) }).bindTooltip(s.stop_name, { permanent: true, direction: "top", offset: [0, -12] }).addTo(P.layer);
    });
    if (pts.length === 1) P.map.flyTo(pts[0], 13, { duration: 0.6 });
    if (pts.length === 2) P.map.fitBounds(pts, { paddingTopLeft: [window.innerWidth > 760 ? 520 : 40, 80], paddingBottomRight: [80, 80] });
  }

  /* ---------- rendu des résultats ---------- */
  function journeyCard(j, k, maxUp) {
    const dep = new Date(j.departure_ts);
    const legs = j.legs.map((l) => badge(l.line_id, l.mode)).join(
      j.kind === "correspondance" ? `<span class="xfer">⇄ ${esc(j.transfer_name)}</span>` : "",
    );
    return `<div class="jcard ${k === P.sel ? "sel" : ""}" data-k="${k}" tabindex="0" role="button" aria-label="Itinéraire ${k + 1}">
      ${k === 0 ? '<span class="tag">LE PLUS SÛR</span>' : ""}
      <div class="jtop">
        <div><div class="jtime">${Math.round(j.lower)}–${Math.round(j.upper)} <small>min</small></div>
          <div style="color:var(--muted);font-size:.82rem;margin-top:4px">${j.kind === "direct" ? "Direct" : "1 correspondance"} · ${j.n_stops} arrêts · ${fr(j.distance_km)} km</div></div>
        <div class="jarr">arrivée avant<b>${hm(addMin(dep, j.upper))}</b></div>
      </div>
      <div class="legs">${legs}</div>
      <div class="bar-mini"><span style="left:${(j.lower / maxUp) * 100}%;width:${((j.upper - j.lower) / maxUp) * 100}%"></span></div>
    </div>`;
  }

  function timeline(j) {
    const dep = new Date(j.departure_ts);
    const span = Math.max(j.upper * 1.12, j.upper + 4);
    const x = (m) => `${((m / span) * 100).toFixed(2)}%`;
    return `<div class="timeline" aria-label="Fenêtre d'arrivée">
      <div class="track"></div>
      <div class="band" style="left:${x(j.lower)};width:${x(j.upper - j.lower)}"></div>
      <div class="start"></div>
      <div class="med" style="left:${x(j.q50)}"></div>
      <div class="lab up" style="left:0;transform:none;text-align:left">départ<b>${hm(dep)}</b></div>
      <div class="lab up" style="left:${x(j.q50)}">probable<b>${hm(addMin(dep, j.q50))}</b></div>
      <div class="lab down" style="left:${x(j.lower)}">au plus tôt<b>${hm(addMin(dep, j.lower))}</b></div>
      <div class="lab down" style="left:${x(j.upper)}">au plus tard<b>${hm(addMin(dep, j.upper))}</b></div>
    </div>`;
  }

  function steps(j) {
    const out = [];
    j.legs.forEach((leg, k) => {
      const t0 = new Date(leg.departure_ts);
      out.push(`<div class="step" style="--c:${modeColor(leg.mode)}"><div class="t">${badge(leg.line_id, leg.mode)} &nbsp;${esc(leg.origin_name)}</div>
        <div class="m">${k ? "départ estimé" : "départ"} ${hm(t0)} · ${MODE[leg.mode]} · ${leg.n_stops} arrêts · ${minutes(leg.lower)} à ${minutes(leg.upper)}</div></div>`);
      if (k === 0 && j.kind === "correspondance") {
        out.push(`<div class="step" style="--c:var(--accent-2)"><div class="t">Correspondance à ${esc(j.transfer_name)}</div>
          <div class="m">marge d'attente comptée : ${fr(j.transfer_wait_min, 0)} min</div></div>`);
      }
    });
    const last = j.legs[j.legs.length - 1];
    out.push(`<div class="step" style="--c:var(--accent)"><div class="t">${esc(last.dest_name)}</div>
      <div class="m">arrivée entre ${hm(addMin(new Date(j.departure_ts), j.lower))} et ${hm(addMin(new Date(j.departure_ts), j.upper))}</div></div>`);
    return `<div class="steps">${out.join("")}</div>`;
  }

  function factorsHtml(factors) {
    const lim = Math.max(10, ...factors.map((f) => Math.abs(f.effet_pct))) * 1.1;
    return `<div class="factors">${factors.map((f) => {
      const w = (Math.abs(f.effet_pct) / lim) * 50;
      const pos = f.effet_pct >= 0;
      return `<div class="factor"><span>${esc(cap(f.facteur))}</span>
        <div class="track"><div class="fill" style="${pos ? "left:50%" : `left:${50 - w}%`};width:${w}%;background:${pos ? "var(--bus)" : "var(--brt)"}"></div></div>
        <span class="v">${f.effet_pct > 0 ? "+" : ""}${fr(f.effet_pct, 0)} %</span></div>`;
    }).join("")}</div>
    <div class="legend" style="margin-top:10px"><span><i style="background:var(--brt)"></i>raccourcit</span><span><i style="background:var(--bus)"></i>allonge</span><span>par rapport à un trajet moyen</span></div>`;
  }

  function profileChart(el, points, selectedIso) {
    el.innerHTML = "";
    const W = Math.max(el.clientWidth, 300), H = 170, m = { t: 26, r: 10, b: 24, l: 34 };
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart" }, el);
    const ys = points.map((p) => p.upper);
    const X = scale(0, points.length - 1, m.l, W - m.r), Y = scale(0, Math.max(...ys) * 1.1, H - m.b, m.t);
    [0, 0.5, 1].forEach((f) => {
      const v = Math.max(...ys) * 1.1 * f;
      svgEl("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v), stroke: cssVar("--line") }, svg);
      svgEl("text", { x: m.l - 6, y: Y(v) + 4, "text-anchor": "end" }, svg).textContent = Math.round(v);
    });
    const up = points.map((p, i) => `${X(i)},${Y(p.upper)}`), lo = points.map((p, i) => `${X(i)},${Y(p.lower)}`).reverse();
    svgEl("polygon", { points: [...up, ...lo].join(" "), fill: cssVar("--accent"), "fill-opacity": 0.22, stroke: "none" }, svg);
    svgEl("polyline", { points: points.map((p, i) => `${X(i)},${Y(p.q50)}`).join(" "), stroke: cssVar("--accent-text"), "stroke-width": 2, fill: "none" }, svg);
    points.forEach((p, i) => {
      const d = new Date(p.departure_ts);
      if (d.getMinutes() === 0 && d.getHours() % 3 === 2) svgEl("text", { x: X(i), y: H - 6, "text-anchor": "middle" }, svg).textContent = `${d.getHours()} h`;
    });
    const best = points.reduce((b, p, i) => (p.upper < points[b].upper ? i : b), 0);
    const sel = Math.max(0, points.findIndex((p) => p.departure_ts.slice(11, 16) >= selectedIso.slice(11, 16)));
    [[sel, cssVar("--text"), "vous"], [best, cssVar("--ok"), "idéal"]].forEach(([i, c, t]) => {
      svgEl("line", { x1: X(i), x2: X(i), y1: m.t - 6, y2: H - m.b, stroke: c, "stroke-dasharray": "3 3" }, svg);
      const tx = svgEl("text", { x: X(i), y: m.t - 10, "text-anchor": "middle" }, svg);
      tx.textContent = t;
      tx.style.fill = c;
      tx.style.fontWeight = 700;
    });
    const hit = svgEl("rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, fill: "transparent", stroke: "none" }, svg);
    hit.addEventListener("mousemove", (ev) => {
      const box = svg.getBoundingClientRect();
      const i = Math.max(0, Math.min(points.length - 1, Math.round(((((ev.clientX - box.left) / box.width) * W) - m.l) / ((W - m.l - m.r) / (points.length - 1)))));
      const p = points[i];
      showTip(`<b>Départ ${p.departure_ts.slice(11, 16)}</b><div class="r"><span>fourchette</span><b>${Math.round(p.lower)}–${Math.round(p.upper)} min</b></div><div class="r"><span>probable</span><b>${minutes(p.q50)}</b></div><div class="r"><span>ligne</span><b>${p.line_id}</b></div>`, ev);
    });
    hit.addEventListener("mouseleave", hideTip);
    return { best: points[best], sel: points[sel] };
  }

  async function renderDetail(j, host) {
    const isDirect = j.kind === "direct";
    host.innerHTML = `<div class="detail">
      ${timeline(j)}
      ${!isDirect ? `<div class="callout info"><span class="ico">🧮</span><div>Chaque tronçon est calculé à <b>${pct(j.leg_confidence, 1)}</b> pour garantir <b>${pct(j.confidence, 0)}</b> sur le trajet complet (correction de Bonferroni : les deux risques s'additionnent).</div></div>` : ""}
      <h4>Votre trajet</h4>${steps(j)}
      <h4>Pourquoi cette durée ?</h4><div data-x="factors"><div class="skeleton" style="height:120px"></div></div>
      ${isDirect ? '<h4>À quelle heure partir ?</h4><div data-x="profile"><div class="skeleton" style="height:170px"></div></div><div data-x="profile-note" style="margin-top:8px"></div>' : ""}
      ${isDirect ? `<h4>Vous avez fait ce trajet ?</h4><div class="feedback"><input class="input" type="number" min="1" max="600" value="${Math.round(j.q50)}" aria-label="Durée réelle en minutes"><span style="color:var(--muted)">min</span><button class="btn btn-ghost" type="button" data-x="send">Envoyer la durée réelle</button></div>` : ""}
      <div style="margin-top:14px;color:var(--faint);font-size:.75rem">Réf. ${j.legs.map((l) => `<code>${esc(l.prediction_id)}</code>`).join(" + ")}</div>
    </div>`;
    const ex = await api(`/explain/${j.legs[0].prediction_id}`);
    const fx = $('[data-x="factors"]', host);
    if (fx) fx.innerHTML = ex.ok ? (j.legs.length > 1 ? '<div style="color:var(--muted);font-size:.8rem;margin-bottom:8px">Premier tronçon</div>' : "") + factorsHtml(ex.data.factors) : '<div class="empty">Explication indisponible</div>';
    if (isDirect) {
      const body = { origin_stop: j.legs[0].origin_stop, dest_stop: j.legs[0].dest_stop, departure_ts: j.departure_ts, confidence: j.confidence };
      const pr = await api("/profile", { method: "POST", body });
      const el = $('[data-x="profile"]', host);
      if (el && pr.ok) {
        const r = profileChart(el, pr.data.points, j.departure_ts);
        const gain = r.sel.upper - r.best.upper;
        $('[data-x="profile-note"]', host).innerHTML = gain >= 3
          ? `<div class="callout good"><span class="ico">💡</span><div>En partant à <b>${r.best.departure_ts.slice(11, 16)}</b>, le pire cas passe à <b>${Math.round(r.best.upper)} min</b> au lieu de ${Math.round(r.sel.upper)} : <b>${Math.round(gain)} min</b> de marge gagnées.</div></div>`
          : '<div class="callout good"><span class="ico">👍</span><div>Vous partez déjà à un bon moment de la journée.</div></div>';
      } else if (el) el.innerHTML = '<div class="empty">Profil indisponible</div>';
      const send = $('[data-x="send"]', host);
      send && send.addEventListener("click", async (e) => {
        e.stopPropagation();
        const v = Number($(".feedback input", host).value);
        if (!(v > 0)) return toast("Indiquez une durée en minutes.", "bad");
        send.disabled = true;
        const r = await api("/feedback", { method: "POST", body: { prediction_id: j.legs[0].prediction_id, actual_duration_min: v } });
        if (r.ok) toast(`Merci ! ${r.data.covered ? "Durée dans la fourchette ✓" : "Durée hors fourchette : les prochains intervalles s'élargissent"} (α = ${fr(r.data.alpha_t, 3)})`, "good");
        else { toast(r.status === 409 ? "Retour déjà enregistré pour ce trajet." : `Envoi impossible : ${detail(r)}`, "bad"); send.disabled = false; }
      });
    }
  }

  function renderResults() {
    const host = $("#results");
    if (!P.journeys.length) { host.innerHTML = ""; return; }
    const maxUp = Math.max(...P.journeys.map((j) => j.upper)) * 1.05;
    host.innerHTML = `<div class="results-head"><span>${P.journeys.length} itinéraire${P.journeys.length > 1 ? "s" : ""}</span><span>fiabilité ${pct(P.conf, 0)}</span></div>
      ${P.journeys.map((j, k) => journeyCard(j, k, maxUp) + (k === P.sel ? '<div id="detail-host"></div>' : "")).join("")}`;
    $$(".jcard", host).forEach((c) => {
      const go = () => { P.sel = +c.dataset.k; renderResults(); };
      c.addEventListener("click", go);
      c.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
    });
    drawJourney(P.journeys[P.sel]);
    renderDetail(P.journeys[P.sel], $("#detail-host"));
  }

  async function search() {
    if (!P.origin || !P.dest) return toast("Choisissez un départ et une arrivée.", "bad");
    if (P.origin.stop_id === P.dest.stop_id) return toast("Le départ et l'arrivée sont identiques.", "bad");
    const btn = $("#go");
    btn.disabled = true;
    btn.textContent = "Calcul en cours…";
    $("#latest").innerHTML = "";
    $("#results").innerHTML = '<div class="skeleton" style="height:120px"></div><div class="skeleton" style="height:120px"></div>';
    let when = `${$("#day").value}T${$("#hour").value}:00`;
    try {
      if (P.mode === "arrivee") {
        const r = await api("/latest_departure", { method: "POST", body: {
          origin_stop: P.origin.stop_id, dest_stop: P.dest.stop_id, desired_arrival_ts: when,
          accepted_risk: Math.max(0.005, Math.min(0.25, +(1 - P.conf).toFixed(3))),
        } });
        if (!r.ok) {
          $("#results").innerHTML = `<div class="callout bad"><span class="ico">🚫</span><div>${esc(detail(r))}<br><small>Le mode « arriver avant » n'utilise que les lignes directes.</small></div></div>`;
          return;
        }
        const dep = new Date(r.data.latest_departure_ts);
        $("#latest").innerHTML = `<div class="callout good" style="margin-top:16px"><span class="ico">⏰</span><div>Partez au plus tard à <b style="font-size:1.15rem">${hm(dep)}</b> (ligne ${esc(r.data.line_id)}) pour arriver avant <b>${$("#hour").value}</b> avec ${pct(1 - r.data.accepted_risk, 0)} de chances.</div></div>`;
        when = r.data.latest_departure_ts.length === 16 ? `${r.data.latest_departure_ts}:00` : r.data.latest_departure_ts;
      }
      const r = await api("/journeys", { method: "POST", body: {
        origin_stop: P.origin.stop_id, dest_stop: P.dest.stop_id, departure_ts: when, confidence: P.conf,
      } });
      if (!r.ok) {
        P.journeys = [];
        $("#results").innerHTML = `<div class="callout bad"><span class="ico">🚫</span><div>${esc(detail(r))}</div></div>`;
        return;
      }
      P.journeys = r.data;
      P.sel = 0;
      renderResults();
    } finally {
      btn.disabled = false;
      btn.textContent = "Rechercher";
    }
  }

  async function loadConditions() {
    const el = $("#conds");
    if (!el) return;
    const r = await api(`/conditions?departure_ts=${encodeURIComponent(`${$("#day").value}T${$("#hour").value}:00`)}`);
    if (!r.ok) { el.innerHTML = ""; return; }
    const c = r.data;
    el.innerHTML = `<span class="chip">${WEATHER_ICON[c.weather] || ""} <b>${cap(LABEL[c.weather] || c.weather)}</b></span>
      <span class="chip">📅 ${esc(cap(LABEL[c.event] || c.event))}</span>
      ${c.traffic_index != null ? `<span class="chip">🚦 trafic <b>${fr(c.traffic_index, 2)}</b></span>` : ""}
      <span class="chip" title="Source des conditions">${c.source === "calendrier" ? "calendrier" : "par défaut"}</span>`;
  }

  TM.pages.trajet = {
    async render(view) {
      const now = new Date(Date.now() + 5 * 60000);
      now.setMinutes(Math.ceil(now.getMinutes() / 5) * 5, 0, 0);
      view.innerHTML = `<div class="planner">
        <div class="map" id="pmap"></div>
        <section class="planner-panel"><div class="panel-scroll">
          <div class="eyebrow">Dakar · BRT, bus, minibus</div>
          <h1 style="margin-top:6px">Sachez quand vous <em>arriverez</em>.</h1>
          <div class="od">
            <div class="row"><span class="pin o"></span><input id="o-in" placeholder="D'où partez-vous ?" autocomplete="off" aria-label="Arrêt de départ"><div class="suggest" id="o-box"></div></div>
            <div class="row"><span class="pin d"></span><input id="d-in" placeholder="Où allez-vous ?" autocomplete="off" aria-label="Arrêt d'arrivée"><div class="suggest" id="d-box"></div></div>
            <button class="swap" id="swap" type="button" aria-label="Inverser départ et arrivée"><svg viewBox="0 0 24 24"><path d="M7 4v16M7 4L3 8M7 4l4 4M17 20V4M17 20l-4-4M17 20l4-4"/></svg></button>
          </div>
          <div class="opts">
            <div class="seg" id="mode"><button type="button" class="on" data-v="depart">Partir à</button><button type="button" data-v="arrivee">Arriver avant</button></div>
            <div class="seg" id="conf" title="Fiabilité de la fourchette"><button type="button" data-v="0.8">80 %</button><button type="button" class="on" data-v="0.9">90 %</button><button type="button" data-v="0.95">95 %</button></div>
          </div>
          <div class="when">
            <div class="field"><label for="day">Jour</label><input class="input" type="date" id="day" value="${isoLocal(now).slice(0, 10)}"></div>
            <div class="field"><label for="hour">Heure</label><input class="input" type="time" id="hour" step="300" value="${hm(now)}"></div>
          </div>
          <div class="conditions" id="conds"></div>
          <button class="btn btn-primary go" id="go" type="button">Rechercher</button>
          <div id="latest"></div>
          <div class="results" id="results"></div>
          <div class="empty" id="hint" style="padding:22px 0 0;font-size:.85rem">Essayez <a href="#" id="demo">Gare Petersen → Keur Massar</a> ou un trajet sans ligne directe : <a href="#" id="demo2">Almadies → Rufisque Gare</a>.</div>
        </div></section>
        <div class="map-legend legend"><span><i style="background:var(--brt)"></i>BRT</span><span><i style="background:var(--bus)"></i>Bus</span><span><i style="background:var(--minibus)"></i>Minibus</span></div>
      </div>`;
      P.map = makeMap($("#pmap"));
      P.net = drawNetwork(P.map, { opacity: 0.22, weight: 2 });
      P.layer = null;
      const op = stopPicker($("#o-in"), $("#o-box"), (s) => { P.origin = s; if (s) previewEnds(); });
      const dp = stopPicker($("#d-in"), $("#d-box"), (s) => { P.dest = s; if (s) previewEnds(); });
      if (P.origin) op.set(P.origin);
      if (P.dest) dp.set(P.dest);
      $("#swap").addEventListener("click", () => { [P.origin, P.dest] = [P.dest, P.origin]; op.set(P.origin); dp.set(P.dest); previewEnds(); });
      $$("#mode button").forEach((b) => b.addEventListener("click", () => { P.mode = b.dataset.v; $$("#mode button").forEach((x) => x.classList.toggle("on", x === b)); }));
      $$("#conf button").forEach((b) => b.addEventListener("click", () => { P.conf = +b.dataset.v; $$("#conf button").forEach((x) => x.classList.toggle("on", x === b)); }));
      ["#day", "#hour"].forEach((id) => $(id).addEventListener("change", loadConditions));
      $("#go").addEventListener("click", search);
      const byName = (n) => Object.values(TM.stops).find((s) => norm(s.stop_name) === norm(n));
      const demo = (a, b) => (e) => { e.preventDefault(); P.origin = byName(a); P.dest = byName(b); op.set(P.origin); dp.set(P.dest); search(); };
      $("#demo").addEventListener("click", demo("Gare Petersen", "Keur Massar"));
      $("#demo2").addEventListener("click", demo("Almadies", "Rufisque Gare"));
      loadConditions();
      if (P.journeys.length) renderResults(); else if (P.origin || P.dest) previewEnds();
    },
    onTheme() { if (currentPage() === "trajet") route(); },
  };
})();
