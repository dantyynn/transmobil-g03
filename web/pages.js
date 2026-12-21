/* TransMobil — pages Assistant, Réseau, Supervision, Comment ça marche. */
"use strict";

/* =============================== Assistant =============================== */
(() => {
  const C = JSON.parse(sessionStorage.getItem("tm-chat") || '{"sid":null,"msgs":[]}');
  const save = () => sessionStorage.setItem("tm-chat", JSON.stringify(C));
  const TOOL = {
    resolve_stop: "Identifier l'arrêt", predict_trip: "Prédire la durée", compare_routes: "Comparer les lignes",
    latest_departure: "Calculer le départ au plus tard", get_conditions: "Lire les conditions",
    explain_prediction: "Expliquer la prédiction", report_feedback: "Enregistrer la durée réelle",
  };
  // Formulations testées avec le modèle local (qwen2.5:3b) le 21/12 : elles choisissent le bon outil.
  const SUGS = [
    "Prédis la durée du trajet Gare Petersen -> Keur Massar, départ demain 7h30.",
    "En partant de Gare Petersen, je veux arriver à Keur Massar demain avant 8h avec un risque de retard de 10 %. Quelle est mon heure de départ maximale ?",
    "Compare les itinéraires entre Gare Petersen et Keur Massar demain à 7h30 : quelle ligne choisir ?",
    "Quel temps fera-t-il à Paris demain ?",
  ];
  // Proposée sous la dernière réponse qui contient une prédiction (même conversation).
  const EXPLAIN = "Explique cette prédiction : quels sont les facteurs principaux ?";
  const fmt = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");

  function msgHtml(m) {
    if (m.role === "me") return `<div class="msg me"><div class="av">Vous</div><div><div class="bubble">${esc(m.text)}</div></div></div>`;
    const calls = (m.calls || []).map((c) => `<li><span class="${c.ok ? "ok" : "ko"}">${c.ok ? "✓" : "✗"}</span> ${esc(TOOL[c.name] || c.name)} <code>${esc(JSON.stringify(c.arguments))}</code></li>`).join("");
    return `<div class="msg bot"><div class="av">${BUS_SVG}</div><div>
      <div class="bubble">${m.pending ? `<span class="typing"><i></i><i></i><i></i></span> <span class="el" style="color:var(--muted);font-size:.85rem">l'assistant consulte le service…</span>` : fmt(m.text)}</div>
      ${m.sources && m.sources.length ? `<div class="sources">${m.sources.map((s) => `<span class="chip">🔖 <code>${esc(s)}</code></span>`).join("")}</div>` : ""}
      ${calls ? `<details class="trace"><summary>⚙️ Comment j'ai répondu · ${m.calls.length} outil${m.calls.length > 1 ? "s" : ""}</summary><ol>${calls}</ol>${m.blocked && m.blocked.length ? `<div style="color:var(--warn)">Garde-fou : ${m.blocked.length} chiffre(s) non sourcé(s) retiré(s).</div>` : ""}</details>` : ""}
    </div></div>`;
  }

  function paint() {
    const box = $("#msgs");
    if (!box) return;
    const last = C.msgs[C.msgs.length - 1];
    const followUp = !C.busy && last && last.role === "bot" && last.sources && last.sources.length
      ? `<div class="sugs" style="margin:4px 0 0 46px"><button type="button" data-x="explain">${esc(EXPLAIN)}</button></div>` : "";
    box.innerHTML = C.msgs.length
      ? C.msgs.map(msgHtml).join("") + followUp
      : `<div class="welcome"><div class="brand-mark" style="margin:0 auto 18px;width:56px;height:56px">${BUS_SVG}</div>
          <h2>Bonjour 👋</h2><p>Posez votre question en français. Je calcule les durées avec le service TransMobil et je cite chaque prédiction.</p>
          <div class="sugs">${SUGS.map((s, i) => `<button type="button" data-s="${i}">${esc(s)}</button>`).join("")}</div></div>`;
    $$("[data-s]", box).forEach((b) => b.addEventListener("click", () => send(SUGS[+b.dataset.s])));
    $$("[data-x=explain]", box).forEach((b) => b.addEventListener("click", () => send(EXPLAIN)));
    box.scrollTop = box.scrollHeight;
  }

  async function send(text) {
    text = (text || "").trim();
    if (!text || C.busy) return;
    C.busy = true;
    C.msgs.push({ role: "me", text });
    const bot = { role: "bot", pending: true };
    C.msgs.push(bot);
    paint();
    const t0 = Date.now();
    const timer = setInterval(() => { const el = $(".el"); if (el) el.textContent = `l'assistant consulte le service… ${Math.round((Date.now() - t0) / 1000)} s`; }, 1000);
    const r = await api("/chat", { method: "POST", body: { message: text, session_id: C.sid }, timeout: 300000 });
    clearInterval(timer);
    bot.pending = false;
    if (r.ok) {
      C.sid = r.data.session_id;
      Object.assign(bot, { text: r.data.answer, sources: r.data.prediction_ids, calls: r.data.tool_calls, blocked: r.data.blocked_numbers });
    } else if (r.status === 503) {
      bot.text = "L'assistant n'est pas disponible pour le moment (aucun modèle de langage configuré). La page Itinéraire reste utilisable.";
    } else bot.text = `Une erreur est survenue : ${detail(r)}`;
    C.busy = false;
    save();
    paint();
  }

  TM.pages.assistant = {
    render(view) {
      view.innerHTML = `<div class="page">
        <div class="page-head"><div><div class="eyebrow">Agent conversationnel</div><h1>Assistant</h1>
          <p>Un agent LLM qui n'invente aucun chiffre : il passe par sept outils branchés sur l'API, et un garde-fou retire tout nombre non sourcé.</p></div>
          <button class="btn btn-ghost" id="reset" type="button">Nouvelle conversation</button></div>
        <div class="chat-wrap">
          <section class="chat"><div class="msgs" id="msgs"></div>
            <form class="composer" id="composer"><input class="input" id="q" placeholder="Ex. : Prédis la durée du trajet Gare Petersen -> Keur Massar, départ demain 7h30." autocomplete="off" aria-label="Votre question">
            <button class="btn btn-primary" type="submit"><svg viewBox="0 0 24 24"><path d="M4 12l16-8-6 16-2-7z"/></svg>Envoyer</button></form></section>
          <aside class="card side"><h3>Ce que je sais faire</h3><ul class="caps">
            <li><span class="ic">⏱️</span><div><b>Durée d'un trajet</b>avec une fourchette fiable</div></li>
            <li><span class="ic">🔀</span><div><b>Comparer les lignes</b>entre deux arrêts</div></li>
            <li><span class="ic">⏰</span><div><b>Départ au plus tard</b>pour arriver à l'heure</div></li>
            <li><span class="ic">🌦️</span><div><b>Conditions</b>météo, événements, trafic</div></li>
            <li><span class="ic">🔍</span><div><b>Expliquer</b>une prédiction</div></li>
            <li><span class="ic">📝</span><div><b>Enregistrer</b>la durée réelle d'un trajet</div></li>
            <li><span class="ic">🛡️</span><div><b>Refuser</b>arrêts inconnus, dates passées, hors sujet, injections</div></li>
          </ul></aside>
        </div></div>`;
      $("#composer").addEventListener("submit", (e) => { e.preventDefault(); const q = $("#q"); send(q.value); q.value = ""; });
      $("#reset").addEventListener("click", () => { C.sid = null; C.msgs = []; save(); paint(); });
      paint();
      $("#q").focus();
    },
  };
})();

/* ================================ Réseau ================================ */
(() => {
  const R = { sel: null, group: null, map: null, filter: "" };

  function list() {
    const q = norm(R.filter);
    const lines = Object.values(TM.lines).filter((l) => !q || l.line_id.toLowerCase().includes(q) || l.stops.some((s) => norm(TM.stops[s].stop_name).includes(q)));
    $("#lines").innerHTML = lines.map((l) => `<div class="lrow ${R.sel === l.line_id ? "sel" : ""}" data-l="${l.line_id}" tabindex="0" role="button">
      ${badge(l.line_id, l.mode)}<div class="info"><div class="ends">${esc(TM.stops[l.stops[0]].stop_name)} ⇄ ${esc(TM.stops[l.stops[l.stops.length - 1]].stop_name)}</div>
      <div class="meta">${MODE[l.mode]} · ${l.stops.length} arrêts · ${fr(l.length_km)} km</div></div></div>`).join("") || '<div class="empty">Aucune ligne</div>';
    $$(".lrow").forEach((r) => {
      r.addEventListener("click", () => select(r.dataset.l));
      r.addEventListener("keydown", (e) => { if (e.key === "Enter") select(r.dataset.l); });
    });
  }

  function select(id) {
    R.sel = R.sel === id ? null : id;
    list();
    R.group.eachLayer((pl) => {
      const on = !R.sel || pl._tm_line === R.sel;
      pl.setStyle({ opacity: on ? 0.9 : 0.08, weight: pl._tm_line === R.sel ? 6 : 3 });
      if (pl._tm_line === R.sel) pl.bringToFront();
    });
    if (R.dots) R.dots.remove();
    const panel = $("#stoplist");
    if (!R.sel) { panel.classList.remove("open"); R.map.flyTo([14.74, -17.38], 11, { duration: 0.6 }); return; }
    const l = TM.lines[R.sel], c = modeColor(l.mode);
    R.dots = L.layerGroup().addTo(R.map);
    l.stops.forEach((s) => L.circleMarker(ll(s), { radius: 5, color: c, weight: 3, fillColor: cssVar("--surface"), fillOpacity: 1 }).bindTooltip(TM.stops[s].stop_name).addTo(R.dots));
    R.map.flyToBounds(l.stops.map(ll), { paddingTopLeft: [40, 40], paddingBottomRight: [340, 40], duration: 0.7 });
    panel.style.setProperty("--c", c);
    panel.innerHTML = `${badge(l.line_id, l.mode)} <b style="margin-left:6px">${MODE[l.mode]}</b>
      <div style="color:var(--muted);font-size:.82rem;margin-top:6px">${l.stops.length} arrêts · ${fr(l.length_km)} km</div>
      <ol>${l.stops.map((s) => {
        const others = TM.stops[s].lines.filter((x) => x.line_id !== l.line_id);
        return `<li data-s="${s}">${esc(TM.stops[s].stop_name)}<br><small>${esc(TM.stops[s].commune)}${others.length ? ` · ⇄ ${others.map((x) => x.line_id).join(", ")}` : ""}</small></li>`;
      }).join("")}</ol>`;
    panel.classList.add("open");
    $$("li", panel).forEach((li) => li.addEventListener("click", () => R.map.flyTo(ll(li.dataset.s), 15, { duration: 0.6 })));
  }

  TM.pages.reseau = {
    render(view) {
      const km = Object.values(TM.lines).reduce((a, l) => a + l.length_km, 0);
      const hubs = Object.values(TM.stops).filter((s) => s.lines.length >= 3).length;
      const byMode = (m) => Object.values(TM.lines).filter((l) => l.mode === m).length;
      view.innerHTML = `<div class="page" style="max-width:none">
        <div class="page-head"><div><div class="eyebrow">Explorer</div><h1>Le réseau</h1>
          <p>${Object.keys(TM.lines).length} lignes, ${Object.keys(TM.stops).length} arrêts et ${fr(km, 0)} km de tracés. Cliquez une ligne pour voir ses arrêts et ses correspondances.</p></div>
          <div class="toolbar"><span class="chip"><i class="line-badge mode-brt" style="min-width:12px;height:12px;padding:0"></i> <b>${byMode("brt")}</b> BRT</span>
          <span class="chip"><i class="line-badge mode-bus" style="min-width:12px;height:12px;padding:0"></i> <b>${byMode("bus")}</b> bus</span>
          <span class="chip"><i class="line-badge mode-minibus" style="min-width:12px;height:12px;padding:0"></i> <b>${byMode("minibus")}</b> minibus</span>
          <span class="chip">⇄ <b>${hubs}</b> pôles (3 lignes et plus)</span></div></div>
        <div class="network"><div style="display:flex;flex-direction:column;min-height:0">
          <div class="search"><input class="input" id="lf" placeholder="Filtrer par ligne ou par arrêt (ex. Pikine)" aria-label="Filtrer"></div>
          <div class="lines-list" id="lines"></div></div>
          <div class="net-map"><div class="map" id="nmap"></div><aside class="stoplist" id="stoplist"></aside></div></div></div>`;
      R.map = makeMap($("#nmap"));
      R.group = drawNetwork(R.map, { opacity: 0.85, weight: 3, onClick: select });
      Object.values(TM.stops).forEach((s) => {
        const hub = s.lines.length >= 3;
        L.circleMarker([s.lat, s.lon], { radius: hub ? 5 : 2.5, color: cssVar("--text"), weight: hub ? 2 : 0, fillColor: hub ? cssVar("--surface") : cssVar("--muted"), fillOpacity: 1 })
          .bindTooltip(`${s.stop_name} · ${s.lines.map((l) => l.line_id).join(", ")}`).addTo(R.map);
      });
      $("#lf").addEventListener("input", (e) => { R.filter = e.target.value; list(); });
      const keep = R.sel;
      R.sel = null;
      list();
      if (keep) select(keep);
    },
  };
})();

/* ============================== Supervision ============================== */
(() => {
  const S = { window: 7, by: "mode" };
  const GROUP = { mode: ["brt", "bus", "minibus"], peak: ["creuse", "pointe"], weather: ["sec", "pluie_legere", "forte_pluie"] };
  const NAME = (g) => MODE[g] || cap(LABEL[g] || g);
  const segName = (s) => s.split("|").map((p) => MODE[p] || LABEL[p] || p).join(" · ");
  const mix = (a, b, t) => {
    const p = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
    const [x, y] = [p(a), p(b)];
    return `rgb(${x.map((v, i) => Math.round(v + (y[i] - v) * t)).join(",")})`;
  };
  const heatColor = (c) => (c < 0.9 ? mix(cssVar("--crit"), "#6b7280", Math.max(0, (c - 0.85) / 0.05)) : mix("#6b7280", cssVar("--brt"), Math.min(1, (c - 0.9) / 0.1)));

  async function load() {
    const [cov, segs, hist] = await Promise.all([
      api(`/coverage?window_days=${S.window}&by=${S.by}&min_count=30`),
      api(`/coverage?window_days=${S.window}&by=segment&min_count=10`),
      api("/aci_history"),
    ]);
    const body = $("#sup-body");
    if (!body) return;
    if (!cov.ok) { body.innerHTML = `<div class="callout bad"><span class="ico">⛔</span><div>${esc(detail(cov))}</div></div>`; return; }
    const c = cov.data;
    if (!c.n) { body.innerHTML = '<div class="callout info"><span class="ico">ℹ️</span><div>Aucun retour réel pour l\'instant. Lancez <code>make replay</code> pour rejouer octobre à décembre.</div></div>'; return; }
    const gap = (c.window_coverage - 0.9) * 100;
    const end = new Date(c.window_end);
    body.innerHTML = `<div class="kpis">
        <div class="kpi" style="--k:${c.window_coverage >= 0.85 ? "var(--ok)" : "var(--crit)"}"><div class="l">Couverture · ${S.window} derniers jours</div><div class="v">${pct(c.window_coverage)}</div><div class="d ${gap >= 0 ? "up" : "down"}">${gap >= 0 ? "▲" : "▼"} ${fr(Math.abs(gap))} pt vs objectif 90 %</div></div>
        <div class="kpi" style="--k:var(--brt)"><div class="l">Couverture depuis le début</div><div class="v">${pct(c.coverage)}</div><div class="d">sur ${fr(c.n, 0)} trajets réels</div></div>
        <div class="kpi" style="--k:var(--bus)"><div class="l">Niveau ACI α<sub>t</sub></div><div class="v">${fr(c.alpha_t, 3)}</div><div class="d">${c.alpha_t < 0.1 ? "intervalles élargis" : "intervalles resserrés"} (cible 0,100)</div></div>
        <div class="kpi" style="--k:var(--minibus)"><div class="l">Dernier retour</div><div class="v">${end.toLocaleDateString("fr-FR", { day: "2-digit", month: "short" })}</div><div class="d">${Object.keys(c.segments).length} segments suivis (≥ 30 trajets)</div></div>
      </div>
      <div style="margin-top:18px">${c.alerts.length
        ? `<div class="callout bad"><span class="ico">🚨</span><div><b>Alerte : couverture sous 85 % sur ${S.window} jours</b><br>${c.alerts.map((a) => `${esc(a.segment === "global" ? "Réseau entier" : segName(a.segment))} : <b>${pct(a.coverage)}</b> sur ${fr(a.n, 0)} trajets`).join("<br>")}</div></div>`
        : `<div class="callout good"><span class="ico">✅</span><div>Aucune alerte : tous les segments suivis restent au-dessus de 85 % sur ${S.window} jours.</div></div>`}</div>
      <div class="sup-grid">
        <div class="card"><h3>Couverture glissante sur ${S.window} jours</h3><div class="sub">Par ${{ mode: "mode", peak: "période", weather: "météo" }[S.by]} · survolez pour lire les valeurs</div><div id="cov-chart"></div></div>
        <div class="card"><h3>Carte des segments</h3><div class="sub">Mode × période × météo, ${S.window} derniers jours</div><div id="heat"></div>
          <div class="gradient"></div><div class="gradient-l"><span>≤ 85 %</span><span>90 %</span><span>100 %</span></div></div>
      </div>
      <div class="card" style="margin-top:18px"><h3>L'ACI au travail</h3><div class="sub">Quand la couverture du jour baisse, α<sub>t</sub> descend et élargit les intervalles suivants (α<sub>t+1</sub> = α<sub>t</sub> + γ(α − erreur<sub>t</sub>), γ = ${fr(TM.health.gamma, 2)}).</div><div id="aci-chart"></div></div>`;
    const series = Object.entries(c.series)
      .sort(([a], [b]) => GROUP[S.by].indexOf(a) - GROUP[S.by].indexOf(b))
      .map(([g, pts], i) => ({ name: NAME(g), color: S.by === "mode" ? modeColor(g) : [cssVar("--brt"), cssVar("--bus"), cssVar("--minibus")][i], points: pts.map((p) => ({ x: new Date(p.day), y: p.coverage })) }));
    const draw = () => {
      if (series.length) lineChart($("#cov-chart"), series, { yMin: 0.8, yMax: 1, yFmt: (v) => pct(v, 0), refs: [{ y: 0.9, label: "objectif 90 %", color: cssVar("--muted") }, { y: 0.85, label: "alerte 85 %", color: cssVar("--crit") }] });
      if (hist.ok && hist.data.length) {
        lineChart($("#aci-chart"), [{ name: "α_t", color: cssVar("--accent-text"), points: hist.data.map((d) => ({ x: new Date(d.day), y: d.alpha_t })) }],
          { height: 220, yFmt: (v) => fr(v, 3), refs: [{ y: 0.1, label: "α cible 0,10", color: cssVar("--muted") }], area: true, endLabels: false });
      }
    };
    draw();
    S.redraw = draw;
    const seg = segs.ok ? segs.data.segments : {};
    const rows = [];
    ["brt", "bus", "minibus"].forEach((m) => ["creuse", "pointe"].forEach((p) => {
      rows.push(`<div class="r">${MODE[m]} · ${p}</div>` + ["sec", "pluie_legere", "forte_pluie"].map((w) => {
        const v = seg[`${m}|${p}|${w}`];
        return v ? `<div class="c" style="background:${heatColor(v.coverage)}" title="${esc(segName(`${m}|${p}|${w}`))} : ${pct(v.coverage)} sur ${v.n} trajets">${pct(v.coverage, 0)}<small>${v.n} trajets</small></div>` : '<div class="c na" title="Moins de 10 trajets sur la fenêtre">—</div>';
      }).join(""));
    }));
    $("#heat").innerHTML = `<div class="heat"><div></div><div class="h">☀️ Sec</div><div class="h">🌦️ Pluie</div><div class="h">🌧️ Forte</div>${rows.join("")}</div>`;
  }

  TM.pages.supervision = {
    render(view) {
      view.innerHTML = `<div class="page">
        <div class="page-head"><div><div class="eyebrow">Exploitant</div><h1>Supervision</h1>
          <p>La promesse « 9 fois sur 10 » est-elle tenue ? Couverture observée sur les trajets réels, alertes par segment et ajustement automatique (ACI).</p></div>
          <div class="toolbar">
            <div class="seg" id="win">${[1, 7, 14, 30].map((w) => `<button type="button" data-v="${w}" class="${w === S.window ? "on" : ""}">${w} j</button>`).join("")}</div>
            <div class="seg" id="by">${[["mode", "Mode"], ["peak", "Période"], ["weather", "Météo"]].map(([k, t]) => `<button type="button" data-v="${k}" class="${k === S.by ? "on" : ""}">${t}</button>`).join("")}</div>
          </div></div>
        <div id="sup-body"><div class="kpis">${'<div class="skeleton" style="height:120px"></div>'.repeat(4)}</div></div></div>`;
      $$("#win button").forEach((b) => b.addEventListener("click", () => { S.window = +b.dataset.v; $$("#win button").forEach((x) => x.classList.toggle("on", x === b)); load(); }));
      $$("#by button").forEach((b) => b.addEventListener("click", () => { S.by = b.dataset.v; $$("#by button").forEach((x) => x.classList.toggle("on", x === b)); load(); }));
      load();
    },
    onResize() { S.redraw && S.redraw(); },
    onTheme() { load(); },
  };
})();

/* =========================== Comment ça marche =========================== */
TM.pages.fiabilite = {
  async render(view) {
    const r = await api("/coverage?window_days=30&by=mode&min_count=30");
    const c = r.ok && r.data.n ? r.data : null;
    const cov = c ? c.coverage : 0.9;
    const R = 100, len = 2 * Math.PI * R;
    view.innerHTML = `<div class="page">
      <div class="page-head"><div><div class="eyebrow">Notre promesse</div><h1>Une fourchette tenue 9 fois sur 10</h1>
        <p>TransMobil n'annonce pas une durée unique, souvent fausse : il annonce un intervalle dont la fiabilité est garantie par la prédiction conforme et vérifiée chaque jour sur les trajets réels.</p></div></div>
      <div class="card hero-stat">
        <div class="prose"><h2 style="font-size:1.6rem;margin-bottom:10px">Mesuré, pas promis</h2>
          <p>${c ? `Sur <b>${fr(c.n, 0)} trajets réels</b> rejoués d'octobre à décembre, <b>${pct(cov)}</b> ont duré un temps compris dans la fourchette annoncée. L'objectif est 90 %.` : "Les retours réels n'ont pas encore été rejoués."}</p>
          <p>Une fourchette trop large serait inutile, trop étroite elle serait fausse. Le modèle apprend les quantiles des durées, puis une calibration conforme corrige ses bornes pour atteindre exactement le niveau visé.</p>
          <a class="btn btn-primary" href="#/trajet" style="margin-top:6px;text-decoration:none">Essayer un trajet</a></div>
        <div class="big-ring"><svg viewBox="0 0 240 240" style="width:240px;height:240px;transform:rotate(-90deg)">
          <circle cx="120" cy="120" r="${R}" stroke="var(--surface-3)" stroke-width="18"/>
          <circle cx="120" cy="120" r="${R}" stroke="url(#g)" stroke-width="18" stroke-dasharray="${len}" stroke-dashoffset="${len}" id="ring"/>
          <defs><linearGradient id="g"><stop offset="0" stop-color="var(--accent-2)"/><stop offset="1" stop-color="var(--accent)"/></linearGradient></defs></svg>
          <div class="c"><div><b>${pct(cov)}</b><span>des trajets réels<br>dans la fourchette</span></div></div></div>
      </div>
      <h2 style="margin:34px 0 16px;font-size:1.5rem">Comment est calculée une fourchette</h2>
      <div class="flow">
        <div class="card"><h3>Apprendre</h3><p>Sur 9 mois de trajets, un modèle apprend 7 quantiles de la durée (perte pinball) : la durée « au plus tôt », « médiane », « au plus tard ».</p></div>
        <div class="card"><h3>Calibrer</h3><p>Sur des trajets mis de côté, on mesure de combien les bornes se trompent (CQR), segment par segment : mode × heure × météo (Mondrian).</p></div>
        <div class="card"><h3>Garantir</h3><p>La correction retenue est le quantile de rang ⌈(n+1)(1−α)⌉ de ces erreurs : la couverture visée est alors garantie en moyenne.</p></div>
        <div class="card"><h3>S'adapter</h3><p>Chaque durée réelle reçue ajuste le niveau (ACI) : si le réseau ralentit, les fourchettes s'élargissent toutes seules.</p></div>
      </div>
      <div class="grid" style="grid-template-columns:1fr 1fr;margin-top:18px">
        <div class="card prose"><h3>Trajets avec correspondance</h3>
          <p>Deux tronçons, deux incertitudes. Pour garantir 90 % sur le trajet complet, chaque tronçon est calculé à 95 % et les bornes s'additionnent :</p>
          <div class="formula">P(total hors fourchette) ≤ P(tronçon 1 hors) + P(tronçon 2 hors) ≤ 5 % + 5 % = 10 %</div>
          <p style="margin-top:10px">Cette inégalité tient même si les deux tronçons sont ralentis par la même pluie. Une marge fixe de 5 min couvre l'attente à la correspondance.</p></div>
        <div class="card prose"><h3>L'ajustement en continu</h3>
          <div class="formula">α<sub>t+1</sub> = α<sub>t</sub> + γ · (α − erreur<sub>t</sub>)</div>
          <p style="margin-top:10px">Une durée hors de la fourchette fait baisser α<sub>t</sub>, ce qui élargit les fourchettes suivantes ; une série de succès les resserre. Niveau actuel : <b>${fr(TM.health.alpha_t, 3)}</b> (γ = ${fr(TM.health.gamma, 2)}).</p>
          <a href="#/supervision">Voir la supervision →</a></div>
      </div></div>`;
    requestAnimationFrame(() => {
      const ring = $("#ring");
      if (ring) { ring.style.transition = "stroke-dashoffset 1.4s cubic-bezier(.2,.8,.2,1)"; ring.style.strokeDashoffset = len * (1 - cov); }
    });
  },
};
