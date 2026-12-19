"""Application TransMobil (EF4.3) : prédire un trajet, dialoguer avec l'assistant, superviser.

    streamlit run dashboard/app.py          (API attendue sur TRANSMOBIL_API_URL, défaut :8000)

L'application ne touche jamais aux modèles : chaque chiffre affiché vient de l'API (prédictions,
explications, couverture issue des retours réels). Thème : `.streamlit/config.toml`.
"""

from __future__ import annotations

import html
import os
from datetime import date, datetime, time

import altair as alt
import httpx
import pandas as pd
import streamlit as st

API_URL = os.getenv("TRANSMOBIL_API_URL", "http://localhost:8000")
TARGET, ALERT = 0.90, 0.85

# Palette validée (guide dataviz, 3 premiers emplacements catégoriels) : la couleur suit
# l'entité (BRT toujours bleu, bus orange, minibus vert d'eau).
COLORS = ["#257de0", "#f47230", "#00b894"]
C = {"text": "#191919", "muted": "#666666", "grid": "#e7e7e7", "crit": "#dc3c3d"}
BRAND = "#1757ac"
GROUPS = {
    "mode": ("Mode de transport", ["brt", "bus", "minibus"]),
    "peak": ("Période", ["creuse", "pointe"]),
    "weather": ("Météo", ["sec", "pluie_legere", "forte_pluie"]),
    "segment": ("Segment détaillé", None),
}
LABELS = {
    "brt": "BRT",
    "bus": "Bus",
    "minibus": "Minibus",
    "creuse": "heure creuse",
    "pointe": "heure de pointe",
    "sec": "temps sec",
    "pluie_legere": "pluie légère",
    "forte_pluie": "forte pluie",
    "aucun": "aucun événement",
    "marche": "jour de marché",
    "match": "match",
    "fete_religieuse": "fête religieuse",
}
SUGGESTIONS = [
    "Gare Petersen → Keur Massar demain à 7h30 ?",
    "Quelle ligne de Keur Massar à Diamniadio à 17h ?",
    "Ngor → Diamniadio, arrivée à 10h : je pars quand ?",
]

st.set_page_config(
    page_title="TransMobil — durées de trajet fiables", page_icon="🚌", layout="wide"
)

st.markdown(
    f"""
<style>
  .block-container {{ padding-top: 1.6rem; padding-bottom: 2rem; max-width: 1240px; }}
  header[data-testid="stHeader"] {{ background: transparent; }}
  .tm-banner {{
    display: flex; align-items: center; gap: 18px; padding: 22px 26px; border-radius: 16px;
    background: linear-gradient(120deg, #0e3d7e 0%, {BRAND} 55%, #257de0 100%); color: #fff;
    margin-bottom: 6px;
  }}
  .tm-logo {{
    width: 52px; height: 52px; border-radius: 14px; background: rgba(255,255,255,.16);
    display: flex; align-items: center; justify-content: center; font-size: 28px;
  }}
  .tm-banner h1 {{ color: #fff; font-size: 1.75rem; margin: 0; padding: 0; line-height: 1.2; }}
  .tm-banner p {{ color: rgba(255,255,255,.85); margin: 2px 0 0 0; font-size: .98rem; }}
  .tm-pills {{
    margin-left: auto; display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end;
  }}
  .tm-pill {{
    background: rgba(255,255,255,.14); border: 1px solid rgba(255,255,255,.25); color: #fff;
    padding: 5px 11px; border-radius: 999px; font-size: .82rem; white-space: nowrap;
  }}
  .tm-pill b {{ font-weight: 600; }}
  .tm-dot {{ display:inline-block; width:8px; height:8px; border-radius:50%;
    background:#3ddc84; margin-right:6px; vertical-align: 1px; }}
  .tm-card {{
    background: #fff; border: 1px solid #e3e6eb; border-radius: 14px; padding: 20px 24px;
  }}
  .tm-result-label {{ color: {C["muted"]}; font-size: .9rem; margin-bottom: 2px; }}
  .tm-result-main {{ font-size: 2.5rem; font-weight: 700; color: {C["text"]}; line-height: 1.1; }}
  .tm-result-main span {{ font-size: 1.3rem; font-weight: 500; color: {C["muted"]}; }}
  .tm-kpis {{ display: flex; gap: 34px; margin-top: 14px; flex-wrap: wrap; }}
  .tm-kpi .v {{ font-size: 1.25rem; font-weight: 600; color: {C["text"]}; }}
  .tm-kpi .l {{ font-size: .82rem; color: {C["muted"]}; }}
  .tm-route {{ color: {C["muted"]}; font-size: .9rem; margin-top: 12px; }}
  .tm-alert {{
    border-left: 4px solid {C["crit"]}; background: #fdeeee; border-radius: 10px;
    padding: 12px 16px; margin: 6px 0 4px 0; color: {C["text"]};
  }}
  .tm-ok {{
    border-left: 4px solid #0aac23; background: #edf8ef; border-radius: 10px;
    padding: 12px 16px; margin: 6px 0 4px 0; color: {C["text"]};
  }}
  .tm-section {{ font-weight: 600; font-size: 1.05rem; margin: 6px 0 6px 0; color: {C["text"]}; }}
  .tm-footer {{ color: {C["muted"]}; font-size: .8rem; text-align: center; margin-top: 28px; }}
  .tm-sources {{ color: {C["muted"]}; font-size: .78rem; }}
  div[data-testid="stMetric"] {{
    background: #fff; border: 1px solid #e3e6eb; border-radius: 14px; padding: 14px 18px;
  }}
  .stTabs [data-baseweb="tab-list"] {{ gap: 6px; }}
  .stTabs [data-baseweb="tab"] {{ font-size: 1rem; padding: 10px 14px; }}
</style>
""",
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------------------------
# Outils
# ---------------------------------------------------------------------------------------------
def api(method: str, path: str, timeout: float = 30, **kw):
    """Renvoie (code HTTP, JSON). Une API injoignable donne le code 0."""
    try:
        r = httpx.request(method, API_URL + path, timeout=timeout, **kw)
        return r.status_code, (r.json() if r.content else None)
    except httpx.HTTPError as exc:
        return 0, {"detail": f"service injoignable ({exc})"}


@st.cache_data(ttl=300)
def load_stops() -> pd.DataFrame:
    code, data = api("GET", "/stops")
    return (
        pd.DataFrame(data)
        if code == 200
        else pd.DataFrame(columns=["stop_id", "stop_name", "commune"])
    )


def fr(x: float, d: int = 1) -> str:
    """Nombre à la française : virgule décimale, espace pour les milliers."""
    return f"{x:,.{d}f}".replace(",", " ").replace(".", ",")


def pct(x: float, d: int = 1) -> str:
    return f"{fr(x * 100, d)} %"


def fmt_min(x: float) -> str:
    return f"{x:.0f} min" if x >= 10 else f"{fr(x, 1)} min"


def seg_label(segment: str) -> str:
    """« bus|pointe|sec » -> « Bus · heure de pointe · temps sec »."""
    return " · ".join(LABELS.get(part, part) for part in segment.split("|"))


def cap(text: str) -> str:
    """Majuscule initiale seulement (« BRT » reste « BRT »)."""
    return text[:1].upper() + text[1:]


def esc(text) -> str:
    return html.escape(str(text))


def chart_config(chart: alt.Chart) -> alt.Chart:
    return (
        chart.configure_view(strokeWidth=0)
        .configure_axis(
            gridColor=C["grid"],
            domainColor=C["grid"],
            tickColor=C["grid"],
            labelColor=C["muted"],
            titleColor=C["muted"],
            labelFontSize=12,
            titleFontSize=12,
            titleFontWeight="normal",
        )
        .configure_legend(
            labelColor=C["text"],
            titleColor=C["muted"],
            orient="top",
            labelFontSize=12,
            titleFontWeight="normal",
        )
        .properties(background="transparent")
    )


# ---------------------------------------------------------------------------------------------
# En-tête : identité et état du service
# ---------------------------------------------------------------------------------------------
code, health = api("GET", "/health")
if code != 200:
    st.markdown(
        '<div class="tm-banner"><div class="tm-logo">🚌</div><div><h1>TransMobil</h1>'
        "<p>Durées de trajet fiables à 90 % — réseau de Dakar</p></div></div>",
        unsafe_allow_html=True,
    )
    st.error(
        "Le service de prédiction ne répond pas. Réessayez dans un instant "
        f"({esc(health['detail'] if health else 'aucune réponse')})."
    )
    st.stop()

st.markdown(
    f"""
<div class="tm-banner">
  <div class="tm-logo">🚌</div>
  <div>
    <h1>TransMobil</h1>
    <p>Des durées de trajet fiables à 90 % sur le réseau BRT, bus et minibus de Dakar</p>
  </div>
  <div class="tm-pills">
    <span class="tm-pill"><span class="tm-dot"></span>Service en ligne</span>
    <span class="tm-pill">Intervalles conformes <b>CQR + ACI</b></span>
    <span class="tm-pill"><b>{fr(health["n_feedback"], 0)}</b> trajets réels suivis</span>
  </div>
</div>
""",
    unsafe_allow_html=True,
)

tab_pred, tab_chat, tab_cov = st.tabs(["🚌  Mon trajet", "💬  Assistant", "📈  Supervision"])


# ---------------------------------------------------------------------------------------------
# Onglet 1 : prédire un trajet
# ---------------------------------------------------------------------------------------------
def interval_chart(p: dict) -> alt.Chart:
    """Intervalle annoncé [lower, upper] et médiane q50, sur un axe en minutes."""
    d = pd.DataFrame([p])
    hi_axis = max(p["upper"] * 1.15, p["upper"] + 5)
    x = alt.X(
        "lower:Q",
        scale=alt.Scale(domain=[0, hi_axis], nice=False),
        title="durée du trajet (minutes)",
        axis=alt.Axis(tickCount=8, grid=False),
    )
    band = (
        alt.Chart(d)
        .mark_bar(height=30, cornerRadius=6, color=COLORS[0], opacity=0.3)
        .encode(
            x=x,
            x2="upper:Q",
            tooltip=[
                alt.Tooltip("lower:Q", title="borne basse (min)", format=".1f"),
                alt.Tooltip("q50:Q", title="durée la plus probable (min)", format=".1f"),
                alt.Tooltip("upper:Q", title="borne haute (min)", format=".1f"),
            ],
        )
    )
    med = alt.Chart(d).mark_tick(thickness=3, size=38, color=BRAND).encode(x="q50:Q")
    lo_lab = (
        alt.Chart(d)
        .mark_text(color=C["text"], fontSize=13, align="right", dx=-10)
        .encode(x="lower:Q", text=alt.value(fmt_min(p["lower"])))
    )
    hi_lab = (
        alt.Chart(d)
        .mark_text(color=C["text"], fontSize=13, align="left", dx=10)
        .encode(x="upper:Q", text=alt.value(fmt_min(p["upper"])))
    )
    med_lab = (
        alt.Chart(d)
        .mark_text(color=BRAND, fontSize=12, fontWeight="bold", dy=-30)
        .encode(x="q50:Q", text=alt.value(f"le plus probable : {fmt_min(p['q50'])}"))
    )
    return chart_config(
        (band + med + lo_lab + hi_lab + med_lab).properties(height=110, padding={"top": 24})
    )


def factors_chart(factors: list[dict]) -> alt.Chart:
    d = pd.DataFrame(factors)
    d["sens"] = d["sens"].map(
        {"allonge": "allonge le trajet", "raccourcit": "raccourcit le trajet"}
    )
    d["label"] = d["effet_pct"].map(lambda v: f"{v:+.0f} %")
    order = d["facteur"].tolist()
    lim = max(abs(d["effet_pct"]).max() * 1.35, 10)
    base = alt.Chart(d).encode(y=alt.Y("facteur:N", sort=order, title=None))
    bars = base.mark_bar(cornerRadius=4, height=18).encode(
        x=alt.X("effet_pct:Q", title="effet sur la durée (%)", scale=alt.Scale(domain=[-lim, lim])),
        color=alt.Color(
            "sens:N",
            title=None,
            scale=alt.Scale(
                domain=["raccourcit le trajet", "allonge le trajet"], range=[COLORS[0], COLORS[1]]
            ),
        ),
        tooltip=[
            alt.Tooltip("facteur:N"),
            alt.Tooltip("effet_pct:Q", title="effet (%)", format="+.1f"),
        ],
    )
    pos = (
        base.transform_filter("datum.effet_pct >= 0")
        .mark_text(color=C["text"], fontSize=12, dx=6, align="left")
        .encode(x="effet_pct:Q", text="label:N")
    )
    neg = (
        base.transform_filter("datum.effet_pct < 0")
        .mark_text(color=C["text"], fontSize=12, dx=-6, align="right")
        .encode(x="effet_pct:Q", text="label:N")
    )
    zero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color=C["muted"]).encode(x="x:Q")
    return chart_config((bars + zero + pos + neg).properties(height=40 * len(d) + 30))


with tab_pred:
    stops = load_stops()
    stops["label"] = stops["stop_name"] + " — " + stops["commune"]
    options = dict(zip(stops["label"], stops["stop_id"], strict=True))
    labels_sorted = sorted(options)
    with st.form("trajet", border=True):
        c1, c2 = st.columns(2)
        origin = c1.selectbox(
            "Je pars de", labels_sorted, index=None, placeholder="Choisir un arrêt de départ"
        )
        dest = c2.selectbox(
            "Je vais à", labels_sorted, index=None, placeholder="Choisir un arrêt d'arrivée"
        )
        c3, c4, c5 = st.columns([1, 1, 2])
        day = c3.date_input("Jour", value=date(2025, 10, 6), format="DD/MM/YYYY")
        hour = c4.time_input("Heure de départ", value=time(7, 30), step=300)
        conf = c5.select_slider(
            "Fiabilité souhaitée",
            options=[0.80, 0.85, 0.90, 0.95, 0.99],
            value=0.90,
            format_func=lambda v: f"{v:.0%}".replace(" ", ""),
            help="Proportion des trajets réels qui tombent dans la fourchette annoncée.",
        )
        with st.expander("Conditions particulières (facultatif)"):
            st.caption("Sans précision, la météo et les événements viennent du calendrier.")
            c6, c7, c8 = st.columns(3)
            weather = c6.selectbox(
                "Météo",
                ["auto", "sec", "pluie_legere", "forte_pluie"],
                format_func=lambda v: "selon le calendrier" if v == "auto" else LABELS[v],
            )
            event = c7.selectbox(
                "Événement",
                ["auto", "aucun", "marche", "match", "fete_religieuse"],
                format_func=lambda v: "selon le calendrier" if v == "auto" else LABELS[v],
            )
            use_traffic = c8.checkbox("Préciser le trafic", value=False)
            traffic = c8.slider(
                "Indice de trafic", 0.0, 1.0, 0.4, 0.05, help="0 = fluide, 1 = saturé"
            )
        go = st.form_submit_button("Estimer la durée", type="primary", width="stretch")

    if go:
        if not origin or not dest:
            st.warning("Choisissez un arrêt de départ et un arrêt d'arrivée.")
        elif origin == dest:
            st.warning("L'arrêt de départ et l'arrêt d'arrivée sont identiques.")
        else:
            body = {
                "origin_stop": options[origin],
                "dest_stop": options[dest],
                "departure_ts": datetime.combine(day, hour).isoformat(),
                "confidence": conf,
            }
            if weather != "auto":
                body["weather"] = weather
            if event != "auto":
                body["event"] = event
            if use_traffic:
                body["traffic_index"] = traffic
            with st.spinner("Calcul de l'intervalle…"):
                code, p = api("POST", "/predict", json=body)
            if code == 422 and "ligne directe" in str(p):
                st.error(
                    "Aucune ligne directe ne relie ces deux arrêts. Essayez un arrêt voisin "
                    "(par exemple la version « Arrêt 2 » du même lieu)."
                )
            elif code != 200:
                st.error(f"Estimation impossible : {esc(p.get('detail') if p else code)}")
            else:
                st.session_state["last_pred"] = (p, body)
                st.session_state.pop("feedback_done", None)

    if "last_pred" in st.session_state:
        p, body = st.session_state["last_pred"]
        dep = datetime.fromisoformat(p["departure_ts"])
        st.markdown(
            f"""
<div class="tm-card">
  <div class="tm-result-label">{esc(p["origin_name"])} → {esc(p["dest_name"])} · départ le
  {dep:%d/%m/%Y} à {dep:%H:%M}</div>
  <div class="tm-result-main">{p["lower"]:.0f} à {p["upper"]:.0f} <span>minutes</span></div>
  <div class="tm-kpis">
    <div class="tm-kpi"><div class="v">{fmt_min(p["q50"])}</div>
      <div class="l">durée la plus probable</div></div>
    <div class="tm-kpi"><div class="v">{pct(p["confidence"], 0)}</div>
      <div class="l">des trajets dans la fourchette</div></div>
    <div class="tm-kpi"><div class="v">Ligne {esc(p["line_id"])}</div>
      <div class="l">{LABELS.get(p["mode"], p["mode"])} · {p["n_stops"]} arrêts ·
      {fr(p["distance_km"])} km</div></div>
    <div class="tm-kpi"><div class="v">{cap(LABELS.get(p["weather"], p["weather"]))}</div>
      <div class="l">{LABELS.get(p["event"], p["event"])}</div></div>
  </div>
  <div class="tm-route">Référence de la prédiction : <code>{esc(p["prediction_id"])}</code></div>
</div>
""",
            unsafe_allow_html=True,
        )
        st.altair_chart(interval_chart(p), width="stretch")

        left, right = st.columns(2, gap="large")
        with left:
            st.markdown(
                '<div class="tm-section">Pourquoi cette durée ?</div>', unsafe_allow_html=True
            )
            code, ex = api("GET", f"/explain/{p['prediction_id']}")
            if code == 200:
                st.altair_chart(factors_chart(ex["factors"]), width="stretch")
                st.caption("Effet de chaque facteur par rapport à un trajet moyen du réseau.")
            else:
                st.info("Explication indisponible pour cette prédiction.")
        with right:
            st.markdown(
                '<div class="tm-section">Lignes directes possibles</div>', unsafe_allow_html=True
            )
            code, routes = api("POST", "/routes", json=dict(body))
            if code == 200 and routes:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Ligne": r["line_id"],
                                "Mode": LABELS.get(r["mode"], r["mode"]),
                                "Arrêts": r["n_stops"],
                                "Le plus probable": fmt_min(r["q50"]),
                                "Fourchette": f"{r['lower']:.0f} à {r['upper']:.0f} min",
                            }
                            for r in routes
                        ]
                    ),
                    hide_index=True,
                    width="stretch",
                )
                st.caption("Classées de la plus sûre à la moins sûre (borne haute croissante).")
            st.markdown(
                '<div class="tm-section">Vous avez fait ce trajet ?</div>', unsafe_allow_html=True
            )
            fc1, fc2 = st.columns([2, 1])
            actual = fc1.number_input(
                "Durée réelle (minutes)",
                min_value=0.5,
                max_value=600.0,
                value=float(round(p["q50"])),
                step=1.0,
                format="%.0f",
            )
            fc2.markdown("<div style='height: 28px'></div>", unsafe_allow_html=True)
            if fc2.button("Envoyer", width="stretch", disabled="feedback_done" in st.session_state):
                code, fb = api(
                    "POST",
                    "/feedback",
                    json={"prediction_id": p["prediction_id"], "actual_duration_min": actual},
                )
                if code == 200:
                    st.session_state["feedback_done"] = True
                    st.success(
                        "Merci ! Durée enregistrée : "
                        + ("dans la fourchette." if fb["covered"] else "hors de la fourchette.")
                        + f" Les prochains intervalles s'ajustent (α = {fr(fb['alpha_t'], 3)})."
                    )
                elif code == 409:
                    st.info("Un retour a déjà été enregistré pour cette prédiction.")
                else:
                    st.error(f"Envoi impossible : {esc(fb.get('detail') if fb else code)}")


# ---------------------------------------------------------------------------------------------
# Onglet 2 : assistant (agent LLM)
# ---------------------------------------------------------------------------------------------
with tab_chat:
    st.session_state.setdefault("chat", [])
    if not st.session_state["chat"]:
        st.markdown(
            '<div class="tm-card"><div class="tm-section">Posez votre question en français</div>'
            '<div class="tm-result-label">L\'assistant interroge le service de prédiction : '
            "chaque durée qu'il annonce vient d'une prédiction vérifiable, jamais d'une "
            "estimation inventée.</div></div>",
            unsafe_allow_html=True,
        )
        st.write("")
        cols = st.columns(len(SUGGESTIONS))
        for col, text in zip(cols, SUGGESTIONS, strict=True):
            if col.button(text, width="stretch"):
                st.session_state["pending"] = text
    for msg in st.session_state["chat"]:
        with st.chat_message(msg["role"], avatar="🧑" if msg["role"] == "user" else "🚌"):
            st.markdown(msg["content"])
            if msg.get("sources"):
                st.markdown(
                    '<div class="tm-sources">Sources : prédiction '
                    + ", ".join(f"<code>{esc(s)}</code>" for s in msg["sources"])
                    + "</div>",
                    unsafe_allow_html=True,
                )
    typed = st.chat_input("Ex. : Je pars de Gare Petersen à 7h30, j'arrive à Keur Massar quand ?")
    question = typed or st.session_state.pop("pending", None)
    if question:
        st.session_state["chat"].append({"role": "user", "content": question})
        with st.chat_message("user", avatar="🧑"):
            st.markdown(question)
        with st.chat_message("assistant", avatar="🚌"):
            with st.spinner("L'assistant consulte le service…"):
                code, rep = api(
                    "POST",
                    "/chat",
                    timeout=300,
                    json={"message": question, "session_id": st.session_state.get("session_id")},
                )
            sources: list[str] = []
            if code == 200:
                st.session_state["session_id"] = rep.get("session_id")
                answer = rep.get("answer") or "Je n'ai pas de réponse à proposer."
                sources = rep.get("prediction_ids") or []
            elif code == 503:
                answer = (
                    "L'assistant n'est pas disponible pour le moment (aucun modèle de langage "
                    "configuré). Utilisez l'onglet « Mon trajet » en attendant."
                )
            else:
                detail = rep.get("detail") if isinstance(rep, dict) else rep
                answer = f"Une erreur est survenue ({code}) : {detail}"
            st.markdown(answer)
            if sources:
                st.markdown(
                    '<div class="tm-sources">Sources : prédiction '
                    + ", ".join(f"<code>{esc(s)}</code>" for s in sources)
                    + "</div>",
                    unsafe_allow_html=True,
                )
        st.session_state["chat"].append(
            {"role": "assistant", "content": answer, "sources": sources}
        )
    if st.session_state["chat"]:
        if st.button("Nouvelle conversation"):
            st.session_state["chat"] = []
            st.session_state.pop("session_id", None)
            st.rerun()


# ---------------------------------------------------------------------------------------------
# Onglet 3 : supervision de la couverture
# ---------------------------------------------------------------------------------------------
def coverage_chart(series: dict, order: list[str], window: int) -> alt.Chart:
    rows = [
        {"day": pt["day"], "groupe": cap(LABELS.get(g, g)), "coverage": pt["coverage"]}
        for g, pts in series.items()
        for pt in pts
    ]
    d = pd.DataFrame(rows)
    d["day"] = pd.to_datetime(d["day"])
    domain = [cap(LABELS.get(g, g)) for g in order if g in series]
    color = alt.Color(
        "groupe:N", title=None, scale=alt.Scale(domain=domain, range=COLORS[: len(domain)])
    )
    ymin = min(0.80, float(d["coverage"].min()) - 0.01)
    yscale = alt.Scale(domain=[ymin, 1.0], zero=False, clamp=True)
    y = alt.Y(
        "coverage:Q",
        title=f"couverture sur {window} jours glissants",
        scale=yscale,
        axis=alt.Axis(format=".0%", tickCount=5),
    )
    x = alt.X("day:T", title=None, axis=alt.Axis(format="%d/%m", grid=False, tickCount="week"))
    lines = alt.Chart(d).mark_line(strokeWidth=2).encode(x=x, y=y, color=color)

    # survol : ligne verticale + infobulle de toutes les séries du jour
    hover = alt.selection_point(fields=["day"], nearest=True, on="pointerover", empty=False)
    wide = d.pivot_table(index="day", columns="groupe", values="coverage").reset_index()
    tips = [alt.Tooltip("day:T", title="jour", format="%d/%m/%Y")] + [
        alt.Tooltip(f"{g}:Q", format=".1%") for g in domain if g in wide.columns
    ]
    rule = (
        alt.Chart(wide)
        .mark_rule(color=C["muted"])
        .encode(x="day:T", opacity=alt.condition(hover, alt.value(0.6), alt.value(0)), tooltip=tips)
        .add_params(hover)
    )
    points = lines.mark_point(filled=True, size=70).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0))
    )
    refs = pd.DataFrame(
        {
            "y": [TARGET, ALERT],
            "t": ["objectif 90 %", "seuil d'alerte 85 %"],
            "dash": [[4, 4], [2, 3]],
        }
    )
    ref_rules = (
        alt.Chart(refs)
        .mark_rule(strokeWidth=1)
        .encode(
            y=alt.Y("y:Q", scale=yscale),
            strokeDash=alt.StrokeDash("dash:N", legend=None),
            color=alt.condition(alt.datum.y < TARGET, alt.value(C["crit"]), alt.value(C["muted"])),
        )
    )
    ref_text = (
        alt.Chart(refs)
        .mark_text(align="left", dx=4, dy=-7, fontSize=11, color=C["muted"])
        .encode(y=alt.Y("y:Q", scale=yscale), text="t:N", x=alt.value(0))
    )
    last = d.sort_values("day").groupby("groupe").tail(1)
    end_labels = (
        alt.Chart(last)
        .mark_text(align="left", dx=8, fontSize=12, color=C["text"])
        .encode(x=x, y=y, text="groupe:N")
    )
    return chart_config(
        (ref_rules + ref_text + lines + points + rule + end_labels).properties(
            height=360, padding={"right": 90}
        )
    )


with tab_cov:
    st.caption(
        "Part des trajets réels dont la durée est tombée dans la fourchette annoncée. "
        "Objectif : 90 % ; alerte sous 85 %."
    )
    f1, f2, _ = st.columns([1, 1, 2])
    window = f1.select_slider(
        "Fenêtre glissante",
        options=[1, 3, 7, 14, 30],
        value=7,
        format_func=lambda v: f"{v} jour" + ("s" if v > 1 else ""),
    )
    by = f2.selectbox("Regrouper par", list(GROUPS), format_func=lambda k: GROUPS[k][0])
    code, cov = api("GET", "/coverage", params={"window_days": window, "by": by, "min_count": 30})
    if code != 200:
        st.error("Couverture indisponible pour le moment.")
    elif not cov["n"]:
        st.info(
            "Aucun retour réel pour l'instant : la couverture se calcule à partir des durées "
            "réelles envoyées par les usagers (ou rejouées avec `make replay`)."
        )
    else:
        k1, k2, k3, k4 = st.columns(4)
        k1.metric(
            f"Couverture, {window} derniers jours",
            pct(cov["window_coverage"]),
            f"{fr((cov['window_coverage'] - TARGET) * 100)} pt par rapport à l'objectif",
            delta_color="off",
        )
        k2.metric("Couverture depuis le début", pct(cov["coverage"]))
        k3.metric(
            "Niveau d'ajustement α",
            fr(cov["alpha_t"], 3),
            "intervalles élargis" if cov["alpha_t"] < 0.10 else "intervalles resserrés",
            delta_color="off",
            help="ACI : α descend sous 0,10 quand les trajets dépassent trop souvent la "
            "fourchette, ce qui élargit les intervalles suivants.",
        )
        k4.metric("Trajets réels reçus", fr(cov["n"], 0))
        end = datetime.fromisoformat(cov["window_end"])
        st.caption(f"Fenêtre se terminant le {end:%d/%m/%Y} (dernier trajet reçu).")

        if cov["alerts"]:
            items = "".join(
                f"<li><b>{esc(seg_label(a['segment']))}</b> : {pct(a['coverage'])} "
                f"sur {fr(a['n'], 0)} trajets</li>"
                for a in cov["alerts"]
            )
            st.markdown(
                f'<div class="tm-alert">⚠ <b>Alerte : couverture sous 85 %</b>'
                f'<ul style="margin:6px 0 0 0">{items}</ul></div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f'<div class="tm-ok">✓ Aucune alerte : tous les segments suivis restent au-dessus '
                f"de 85 % sur {window} jours.</div>",
                unsafe_allow_html=True,
            )

        order = GROUPS[by][1] or sorted(cov["series"])
        if by == "segment":
            st.markdown(
                f'<div class="tm-section">Couverture sur {window} jours par segment '
                "(au moins 30 trajets)</div>",
                unsafe_allow_html=True,
            )
            seg = pd.DataFrame([{"segment": s, **v} for s, v in cov["segments"].items()])
            seg["Segment"] = seg["segment"].map(seg_label)
            seg["Statut"] = seg["coverage"].map(
                lambda c: "⚠ sous 85 %" if c < ALERT else "✓ conforme"
            )
            seg = seg.sort_values("coverage")
            st.dataframe(
                seg[["Segment", "coverage", "n", "Statut"]],
                hide_index=True,
                width="stretch",
                column_config={
                    "coverage": st.column_config.ProgressColumn(
                        "Couverture", format="percent", min_value=0.0, max_value=1.0
                    ),
                    "n": st.column_config.NumberColumn("Trajets", format="%d"),
                },
            )
        elif cov["series"]:
            st.altair_chart(coverage_chart(cov["series"], order, window), width="stretch")
            with st.expander("Voir les données (tableau)"):
                table = pd.DataFrame(
                    {
                        cap(LABELS.get(g, g)): pd.Series({p["day"]: p["coverage"] for p in pts})
                        for g, pts in cov["series"].items()
                    }
                )
                st.dataframe(table.style.format(lambda v: pct(v)), width="stretch")
        else:
            st.info("Pas assez de retours par groupe pour tracer une couverture glissante.")

st.markdown(
    '<div class="tm-footer">TransMobil SA · réseau 2025 : 15 lignes, 120 arrêts · '
    "intervalles de prédiction conforme (CQR Mondrian + ACI) · projet G03</div>",
    unsafe_allow_html=True,
)
