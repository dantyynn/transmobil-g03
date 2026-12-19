"""Application TransMobil (EF4.3) : prédire un trajet, dialoguer avec l'assistant, superviser.

    streamlit run dashboard/app.py          (API attendue sur TRANSMOBIL_API_URL, défaut :8000)

L'application ne touche jamais aux modèles : chaque chiffre affiché vient de l'API (prédictions,
explications, réseau, couverture issue des retours réels). Thème : `.streamlit/config.toml`.
"""

from __future__ import annotations

import html
import os
from datetime import date, datetime, time, timedelta

import altair as alt
import httpx
import pandas as pd
import pydeck as pdk
import streamlit as st

API_URL = os.getenv("TRANSMOBIL_API_URL", "http://localhost:8000")
TARGET, ALERT = 0.90, 0.85

# Palette catégorielle validée pour fond sombre (guide dataviz) : la couleur suit le mode.
MODE_HEX = {"brt": "#338ced", "bus": "#e76624", "minibus": "#00a888"}
MODE_RGB = {"brt": [51, 140, 237], "bus": [231, 102, 36], "minibus": [0, 168, 136]}
C = {
    "text": "#e8edf6",
    "muted": "#93a0b8",
    "grid": "#233049",
    "card": "#121a2c",
    "crit": "#ef5a5b",
    "ok": "#2fbf71",
    "accent": "#3b8cff",
}
GROUPS = {
    "mode": ("Mode de transport", ["brt", "bus", "minibus"]),
    "peak": ("Période", ["creuse", "pointe"]),
    "weather": ("Météo", ["sec", "pluie_legere", "forte_pluie"]),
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
WEATHER_ICON = {"sec": "☀️", "pluie_legere": "🌦️", "forte_pluie": "🌧️"}
SUGGESTIONS = [
    "Combien de temps de Gare Petersen à Keur Massar lundi 6 octobre 2025 à 7h30 ?",
    "Quelle ligne prendre de Keur Massar à Diamniadio le 6 octobre 2025 à 17h ?",
    "Quelles sont les conditions le 6 octobre 2025 à 8h ?",
]

st.set_page_config(
    page_title="TransMobil — durées de trajet fiables", page_icon="🚌", layout="wide"
)

st.markdown(
    f"""
<style>
  .block-container {{ padding-top: 1.4rem; padding-bottom: 2rem; max-width: 1320px; }}
  header[data-testid="stHeader"] {{ background: transparent; }}
  .tm-banner {{
    position: relative; overflow: hidden; display: flex; align-items: center; gap: 20px;
    padding: 26px 30px; border-radius: 20px; margin-bottom: 14px; color: #fff;
    background:
      radial-gradient(circle at 85% -20%, rgba(0,168,136,.55), transparent 45%),
      radial-gradient(circle at 60% 140%, rgba(231,102,36,.45), transparent 45%),
      linear-gradient(115deg, #0b2a66 0%, #1650b8 55%, #2a7cf0 100%);
    box-shadow: 0 18px 40px rgba(10, 30, 80, .45);
  }}
  .tm-logo {{
    width: 60px; height: 60px; border-radius: 18px; background: rgba(255,255,255,.15);
    border: 1px solid rgba(255,255,255,.25); display: flex; align-items: center;
    justify-content: center; font-size: 32px; flex-shrink: 0;
  }}
  .tm-banner h1 {{
    color: #fff; font-size: 2rem; margin: 0; padding: 0; line-height: 1.1; letter-spacing: -.5px;
  }}
  .tm-banner p {{ color: rgba(255,255,255,.88); margin: 4px 0 0 0; font-size: 1rem; }}
  .tm-pills {{
    margin-left: auto; display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end;
    max-width: 46%;
  }}
  .tm-pill {{
    background: rgba(8,18,40,.35); border: 1px solid rgba(255,255,255,.22); color: #fff;
    padding: 6px 12px; border-radius: 999px; font-size: .83rem; white-space: nowrap;
    backdrop-filter: blur(6px);
  }}
  .tm-dot {{ display:inline-block; width:8px; height:8px; border-radius:50%;
    background:#3ddc84; margin-right:7px; vertical-align: 1px; box-shadow: 0 0 8px #3ddc84; }}
  .stTabs [role="tablist"] {{
    gap: 6px; background: {C["card"]}; padding: 6px; border-radius: 14px;
    border: 1px solid {C["grid"]}; width: fit-content;
  }}
  .stTabs button[role="tab"] {{
    font-size: 1rem; padding: 9px 20px; border-radius: 10px; height: auto;
  }}
  .stTabs button[role="tab"][aria-selected="true"] {{
    background: {C["accent"]}; color: #fff !important;
  }}
  .stTabs button[role="tab"] p {{ font-size: 1rem; }}
  .stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] {{
    display: none;
  }}
  .tm-card {{
    background: {C["card"]}; border: 1px solid {C["grid"]}; border-radius: 18px;
    padding: 22px 26px; margin-bottom: 14px;
  }}
  .tm-eyebrow {{
    color: {C["muted"]}; font-size: .78rem; text-transform: uppercase; letter-spacing: 1.2px;
    font-weight: 600; margin-bottom: 6px;
  }}
  .tm-big {{ font-size: 2.6rem; font-weight: 800; line-height: 1.05; letter-spacing: -1px; }}
  .tm-big span {{ font-size: 1.15rem; font-weight: 500; color: {C["muted"]}; letter-spacing: 0; }}
  .tm-sub {{ color: {C["muted"]}; font-size: .95rem; margin-top: 4px; }}
  .tm-chips {{ display: flex; gap: 8px; flex-wrap: wrap; margin-top: 14px; }}
  .tm-chip {{
    background: #1a2540; border: 1px solid {C["grid"]}; border-radius: 999px;
    padding: 5px 12px; font-size: .85rem; color: {C["text"]};
  }}
  .tm-badge {{
    display: inline-block; padding: 3px 10px; border-radius: 8px; font-weight: 700;
    font-size: .85rem; color: #fff;
  }}
  /* frise de l'heure d'arrivée */
  .tm-tl {{ position: relative; height: 104px; margin: 34px 8px 8px 8px; }}
  .tm-tl-track {{
    position: absolute; top: 40px; left: 0; right: 0; height: 6px; border-radius: 3px;
    background: #1d2942;
  }}
  .tm-tl-band {{
    position: absolute; top: 32px; height: 22px; border-radius: 11px;
    background: linear-gradient(90deg, rgba(59,140,255,.55), rgba(0,168,136,.75));
    box-shadow: 0 0 18px rgba(59,140,255,.35);
  }}
  .tm-tl-med {{
    position: absolute; top: 24px; width: 4px; height: 38px; border-radius: 2px;
    background: #fff; transform: translateX(-2px); box-shadow: 0 0 10px rgba(255,255,255,.7);
  }}
  .tm-tl-start {{
    position: absolute; top: 33px; left: 0; width: 20px; height: 20px; border-radius: 50%;
    background: {C["accent"]}; border: 3px solid {C["card"]}; transform: translateX(-10px);
  }}
  .tm-tl-lab {{ position: absolute; font-size: .82rem; color: {C["muted"]}; white-space: nowrap; }}
  .tm-tl-lab b {{ color: {C["text"]}; font-size: 1rem; display: block; }}
  .tm-route-card {{
    background: #16203a; border: 1px solid {C["grid"]}; border-radius: 14px; padding: 14px 16px;
    margin-bottom: 10px; display: flex; align-items: center; gap: 14px;
  }}
  .tm-route-card.best {{ border-color: {C["ok"]}; box-shadow: 0 0 0 1px {C["ok"]} inset; }}
  .tm-route-card .t {{ font-size: 1.25rem; font-weight: 700; }}
  .tm-route-card .m {{ color: {C["muted"]}; font-size: .85rem; }}
  .tm-tag {{
    margin-left: auto; font-size: .75rem; padding: 3px 9px; border-radius: 999px;
    background: rgba(47,191,113,.15); color: {C["ok"]}; border: 1px solid rgba(47,191,113,.4);
  }}
  .tm-kpi {{
    background: {C["card"]}; border: 1px solid {C["grid"]}; border-radius: 18px;
    padding: 18px 20px; height: 100%;
  }}
  .tm-kpi .v {{ font-size: 2.1rem; font-weight: 800; letter-spacing: -.5px; margin-top: 2px; }}
  .tm-kpi .d {{ font-size: .85rem; color: {C["muted"]}; margin-top: 4px; }}
  .tm-kpi .bar {{ height: 4px; border-radius: 2px; margin-bottom: 12px; width: 42px; }}
  .tm-alert {{
    border: 1px solid rgba(239,90,91,.45); background: rgba(239,90,91,.10); border-radius: 14px;
    padding: 14px 18px; margin: 14px 0; color: {C["text"]};
  }}
  .tm-okbox {{
    border: 1px solid rgba(47,191,113,.45); background: rgba(47,191,113,.10);
    border-radius: 14px; padding: 14px 18px; margin: 14px 0; color: {C["text"]};
  }}
  .tm-section {{ font-weight: 700; font-size: 1.1rem; margin: 4px 0 10px 0; }}
  .tm-legend {{
    display: flex; gap: 16px; color: {C["muted"]}; font-size: .82rem; margin-top: 8px;
  }}
  .tm-legend i {{
    display: inline-block; width: 14px; height: 4px; border-radius: 2px; margin-right: 6px;
    vertical-align: middle;
  }}
  .tm-sources {{ color: {C["muted"]}; font-size: .78rem; margin-top: 6px; }}
  .tm-cap li {{ margin-bottom: 6px; color: {C["muted"]}; }}
  .tm-cap b {{ color: {C["text"]}; }}
  .tm-footer {{ color: {C["muted"]}; font-size: .8rem; text-align: center; margin-top: 30px; }}
  div[data-testid="stForm"] {{
    background: {C["card"]}; border: 1px solid {C["grid"]}; border-radius: 18px; padding: 8px 6px;
  }}
  div[data-testid="stChatMessage"] {{
    background: {C["card"]}; border: 1px solid {C["grid"]}; border-radius: 16px; padding: 12px 16px;
  }}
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


@st.cache_data(ttl=600)
def load_network() -> tuple[pd.DataFrame, list[dict]]:
    code, data = api("GET", "/network")
    if code != 200:
        return pd.DataFrame(columns=["stop_id", "stop_name", "commune", "lat", "lon"]), []
    return pd.DataFrame(data["stops"]).set_index("stop_id", drop=False), data["lines"]


def fr(x: float, d: int = 1) -> str:
    """Nombre à la française : virgule décimale, espace pour les milliers."""
    return f"{x:,.{d}f}".replace(",", " ").replace(".", ",")


def pct(x: float, d: int = 1) -> str:
    return f"{fr(x * 100, d)} %"


def fmt_min(x: float) -> str:
    return f"{x:.0f} min" if x >= 10 else f"{fr(x, 1)} min"


def cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def seg_label(segment: str) -> str:
    return " · ".join(LABELS.get(part, part) for part in segment.split("|"))


def esc(text) -> str:
    return html.escape(str(text))


def badge(line_id: str, mode: str) -> str:
    return (
        f'<span class="tm-badge" style="background:{MODE_HEX.get(mode, C["accent"])}">'
        f"{esc(line_id)}</span>"
    )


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
# En-tête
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

stops, lines = load_network()
st.markdown(
    f"""
<div class="tm-banner">
  <div class="tm-logo">🚌</div>
  <div>
    <h1>TransMobil</h1>
    <p>Sachez quand vous arriverez, avec une fourchette fiable 9 fois sur 10.</p>
  </div>
  <div class="tm-pills">
    <span class="tm-pill"><span class="tm-dot"></span>Service en ligne</span>
    <span class="tm-pill">{len(lines)} lignes · {len(stops)} arrêts</span>
    <span class="tm-pill">{fr(health["n_feedback"], 0)} trajets réels suivis</span>
    <span class="tm-pill">Prédiction conforme CQR + ACI</span>
  </div>
</div>
""",
    unsafe_allow_html=True,
)

tab_pred, tab_chat, tab_cov = st.tabs(["🚌  Mon trajet", "💬  Assistant", "📈  Supervision"])


# ---------------------------------------------------------------------------------------------
# Carte du réseau
# ---------------------------------------------------------------------------------------------
def network_map(route: dict | None = None, height: int = 470) -> pdk.Deck:
    """Toutes les lignes (couleur du mode) ; le trajet choisi en surbrillance."""
    paths = []
    for ln in lines:
        coords = [[stops.at[s, "lon"], stops.at[s, "lat"]] for s in ln["stops"] if s in stops.index]
        paths.append(
            {
                "path": coords,
                "color": MODE_RGB.get(ln["mode"], [150, 150, 150]) + [95 if route else 170],
                "name": f"Ligne {ln['line_id']} ({LABELS.get(ln['mode'], ln['mode'])})",
            }
        )
    pts = stops.assign(name=stops["stop_name"] + " — " + stops["commune"])
    layers = [
        pdk.Layer(
            "PathLayer",
            paths,
            get_path="path",
            get_color="color",
            get_width=1,
            width_min_pixels=3,
            pickable=True,
            joint_rounded=True,
            cap_rounded=True,
        ),
        pdk.Layer(
            "ScatterplotLayer",
            pts[["lon", "lat", "name"]].to_dict("records"),
            get_position=["lon", "lat"],
            get_fill_color=[232, 237, 246, 200],
            get_radius=1,
            radius_min_pixels=4,
            pickable=True,
        ),
    ]
    view = pdk.ViewState(latitude=14.74, longitude=-17.36, zoom=10.3, pitch=0)
    if route:
        seq = next(ln["stops"] for ln in lines if ln["line_id"] == route["line_id"])
        i, j = seq.index(route["origin_stop"]), seq.index(route["dest_stop"])
        part = seq[min(i, j) : max(i, j) + 1]
        if i > j:
            part = part[::-1]
        coords = [[stops.at[s, "lon"], stops.at[s, "lat"]] for s in part]
        rgb = MODE_RGB.get(route["mode"], [59, 140, 255])
        ends = [
            {
                "lon": coords[0][0],
                "lat": coords[0][1],
                "name": route["origin_name"],
                "c": [61, 220, 132],
            },
            {
                "lon": coords[-1][0],
                "lat": coords[-1][1],
                "name": route["dest_name"],
                "c": [255, 255, 255],
            },
        ]
        mids = [
            {"lon": c[0], "lat": c[1], "name": stops.at[s, "stop_name"]}
            for s, c in zip(part[1:-1], coords[1:-1], strict=True)
        ]
        layers += [
            pdk.Layer(
                "PathLayer",
                [{"path": coords, "name": f"Votre trajet — ligne {route['line_id']}"}],
                get_path="path",
                get_color=rgb + [255],
                get_width=1,
                width_min_pixels=7,
                joint_rounded=True,
                cap_rounded=True,
                pickable=True,
            ),
            pdk.Layer(
                "ScatterplotLayer",
                mids,
                get_position=["lon", "lat"],
                get_fill_color=[10, 16, 32, 255],
                get_line_color=rgb + [255],
                stroked=True,
                line_width_min_pixels=2,
                get_radius=1,
                radius_min_pixels=5,
                pickable=True,
            ),
            pdk.Layer(
                "ScatterplotLayer",
                ends,
                get_position=["lon", "lat"],
                get_fill_color="c",
                get_line_color=[10, 16, 32, 255],
                stroked=True,
                line_width_min_pixels=3,
                get_radius=1,
                radius_min_pixels=10,
                pickable=True,
            ),
            pdk.Layer(
                "TextLayer",
                ends,
                get_position=["lon", "lat"],
                get_text="name",
                get_color=[255, 255, 255, 255],
                get_size=14,
                get_pixel_offset=[0, -22],
                font_weight=700,
                outline_width=4,
                outline_color=[10, 16, 32, 255],
                font_settings={"sdf": True},
            ),
        ]
        lats, lons = [c[1] for c in coords], [c[0] for c in coords]
        span = max(max(lats) - min(lats), max(lons) - min(lons), 0.02)
        zoom = 12.6 if span < 0.04 else 11.6 if span < 0.09 else 10.9 if span < 0.17 else 10.3
        view = pdk.ViewState(
            latitude=(max(lats) + min(lats)) / 2, longitude=(max(lons) + min(lons)) / 2, zoom=zoom
        )
    return pdk.Deck(
        layers=layers,
        initial_view_state=view,
        map_provider="carto",
        map_style="dark",
        tooltip={"text": "{name}"},
    )


def map_legend() -> None:
    st.markdown(
        '<div class="tm-legend">'
        + "".join(
            f'<span><i style="background:{MODE_HEX[m]}"></i>{LABELS[m]}</span>' for m in MODE_HEX
        )
        + "</div>",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------------------------
# Onglet 1 : mon trajet
# ---------------------------------------------------------------------------------------------
def arrival_timeline(p: dict) -> str:
    """Frise : départ, arrivée au plus tôt / la plus probable / au plus tard."""
    dep = datetime.fromisoformat(p["departure_ts"])
    span = max(p["upper"] * 1.12, p["upper"] + 4)

    def x(m: float) -> float:
        return 100 * m / span

    lo, md, hi = (dep + timedelta(minutes=p[k]) for k in ("lower", "q50", "upper"))
    return f"""
<div class="tm-tl">
  <div class="tm-tl-track"></div>
  <div class="tm-tl-band"
    style="left:{x(p["lower"]):.2f}%; width:{x(p["upper"] - p["lower"]):.2f}%"></div>
  <div class="tm-tl-start"></div>
  <div class="tm-tl-med" style="left:{x(p["q50"]):.2f}%"></div>
  <div class="tm-tl-lab" style="left:0; top:-6px">Départ<b>{dep:%H:%M}</b></div>
  <div class="tm-tl-lab" style="left:{x(p["q50"]):.2f}%; top:-26px; transform:translateX(-50%);
    text-align:center">le plus probable<b>{md:%H:%M}</b></div>
  <div class="tm-tl-lab" style="left:{x(p["lower"]):.2f}%; top:64px; transform:translateX(-50%);
    text-align:center">au plus tôt<b>{lo:%H:%M}</b></div>
  <div class="tm-tl-lab" style="left:{x(p["upper"]):.2f}%; top:64px; transform:translateX(-50%);
    text-align:center">au plus tard<b>{hi:%H:%M}</b></div>
</div>"""


def factors_chart(factors: list[dict]) -> alt.Chart:
    d = pd.DataFrame(factors)
    d["sens"] = d["sens"].map(
        {"allonge": "allonge le trajet", "raccourcit": "raccourcit le trajet"}
    )
    d["label"] = d["effet_pct"].map(lambda v: f"{v:+.0f} %")
    order = d["facteur"].tolist()
    lim = max(abs(d["effet_pct"]).max() * 1.35, 10)
    base = alt.Chart(d).encode(
        y=alt.Y("facteur:N", sort=order, title=None, axis=alt.Axis(labelColor=C["text"]))
    )
    bars = base.mark_bar(cornerRadius=4, height=18).encode(
        x=alt.X("effet_pct:Q", title="effet sur la durée (%)", scale=alt.Scale(domain=[-lim, lim])),
        color=alt.Color(
            "sens:N",
            title=None,
            scale=alt.Scale(
                domain=["raccourcit le trajet", "allonge le trajet"],
                range=[MODE_HEX["brt"], MODE_HEX["bus"]],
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
    labels = (stops["stop_name"] + " — " + stops["commune"]).tolist()
    options = dict(zip(labels, stops["stop_id"], strict=True))
    labels_sorted = sorted(options)
    left, right = st.columns([5, 7], gap="medium")
    with left:
        with st.form("trajet", border=False):
            st.markdown('<div class="tm-section">Où allez-vous ?</div>', unsafe_allow_html=True)
            origin = st.selectbox(
                "Départ", labels_sorted, index=None, placeholder="🟢  Arrêt de départ"
            )
            dest = st.selectbox(
                "Arrivée", labels_sorted, index=None, placeholder="⚪  Arrêt d'arrivée"
            )
            c3, c4 = st.columns(2)
            day = c3.date_input("Jour", value=date(2025, 10, 6), format="DD/MM/YYYY")
            hour = c4.time_input("Heure de départ", value=time(7, 30), step=300)
            conf = st.select_slider(
                "Fiabilité de la fourchette",
                options=[0.80, 0.85, 0.90, 0.95, 0.99],
                value=0.90,
                format_func=lambda v: f"{v * 100:.0f} %",
                help="Proportion des trajets réels qui tombent dans la fourchette annoncée.",
            )
            with st.expander("Conditions particulières"):
                st.caption("Sans précision, la météo et les événements viennent du calendrier.")
                weather = st.selectbox(
                    "Météo",
                    ["auto", "sec", "pluie_legere", "forte_pluie"],
                    format_func=lambda v: "selon le calendrier" if v == "auto" else cap(LABELS[v]),
                )
                event = st.selectbox(
                    "Événement",
                    ["auto", "aucun", "marche", "match", "fete_religieuse"],
                    format_func=lambda v: "selon le calendrier" if v == "auto" else cap(LABELS[v]),
                )
                use_traffic = st.checkbox("Préciser le trafic", value=False)
                traffic = st.slider(
                    "Indice de trafic", 0.0, 1.0, 0.4, 0.05, help="0 = fluide, 1 = saturé"
                )
            go = st.form_submit_button(
                "Estimer mon heure d'arrivée", type="primary", width="stretch"
            )

    if go:
        if not origin or not dest:
            st.toast("Choisissez un arrêt de départ et un arrêt d'arrivée.", icon="⚠️")
        elif origin == dest:
            st.toast("L'arrêt de départ et l'arrêt d'arrivée sont identiques.", icon="⚠️")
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
            with st.spinner("Calcul de la fourchette…"):
                code, routes = api("POST", "/routes", json=body)
            if code == 422 and "ligne directe" in str(routes):
                st.session_state.pop("trip", None)
                st.session_state["trip_error"] = (
                    "Aucune ligne directe ne relie ces deux arrêts. Essayez un arrêt voisin."
                )
            elif code != 200 or not routes:
                st.session_state.pop("trip", None)
                st.session_state["trip_error"] = (
                    f"Estimation impossible : {routes.get('detail') if routes else code}"
                )
            else:
                st.session_state["trip"] = (routes, body)
                st.session_state.pop("trip_error", None)
                st.session_state.pop("feedback_done", None)

    trip = st.session_state.get("trip")
    best = trip[0][0] if trip else None
    with right:
        st.pydeck_chart(network_map(best), height=470)
        map_legend()
        if st.session_state.get("trip_error"):
            st.error(st.session_state["trip_error"])

    if trip:
        routes, body = trip
        p = best
        dep = datetime.fromisoformat(p["departure_ts"])
        arr_hi = dep + timedelta(minutes=p["upper"])
        mode_txt = LABELS.get(p["mode"], p["mode"])
        weather_txt = cap(LABELS.get(p["weather"], p["weather"]))
        st.markdown(
            f"""
<div class="tm-card">
  <div class="tm-eyebrow">{esc(p["origin_name"])} → {esc(p["dest_name"])} ·
  {dep:%d/%m/%Y}</div>
  <div style="display:flex; gap:40px; flex-wrap:wrap; align-items:flex-end">
    <div><div class="tm-big">{p["lower"]:.0f}–{p["upper"]:.0f} <span>min de trajet</span></div>
      <div class="tm-sub">Arrivée avant <b style="color:{C["text"]}">{arr_hi:%H:%M}</b>
      dans {p["confidence"] * 100:.0f} % des cas</div></div>
  </div>
  {arrival_timeline(p)}
  <div class="tm-chips">
    <span class="tm-chip">{badge(p["line_id"], p["mode"])} &nbsp;{mode_txt}</span>
    <span class="tm-chip">🚏 {p["n_stops"]} arrêts</span>
    <span class="tm-chip">📏 {fr(p["distance_km"])} km</span>
    <span class="tm-chip">{WEATHER_ICON.get(p["weather"], "")} {weather_txt}</span>
    <span class="tm-chip">📅 {cap(LABELS.get(p["event"], p["event"]))}</span>
    <span class="tm-chip" title="Identifiant de la prédiction">🔖 {esc(p["prediction_id"])}</span>
  </div>
</div>
""",
            unsafe_allow_html=True,
        )

        c_routes, c_why = st.columns([5, 7], gap="medium")
        with c_routes:
            st.markdown('<div class="tm-section">Lignes directes</div>', unsafe_allow_html=True)
            cards = []
            for k, r in enumerate(routes):
                cards.append(
                    f'<div class="tm-route-card{" best" if k == 0 else ""}">'
                    f"{badge(r['line_id'], r['mode'])}"
                    f'<div><div class="t">{r["lower"]:.0f}–{r["upper"]:.0f} min</div>'
                    f'<div class="m">{LABELS.get(r["mode"], r["mode"])} · {r["n_stops"]} arrêts · '
                    f"le plus probable {fmt_min(r['q50'])}</div></div>"
                    + ('<span class="tm-tag">la plus sûre</span>' if k == 0 else "")
                    + "</div>"
                )
            st.markdown("".join(cards), unsafe_allow_html=True)
            st.caption("Classées par heure d'arrivée au plus tard.")

            st.markdown(
                '<div class="tm-section" style="margin-top:14px">Vous avez fait ce trajet ?</div>',
                unsafe_allow_html=True,
            )
            fc1, fc2 = st.columns([3, 2])
            actual = fc1.number_input(
                "Durée réelle (minutes)",
                min_value=0.5,
                max_value=600.0,
                value=float(round(p["q50"])),
                step=1.0,
                format="%.0f",
                label_visibility="collapsed",
            )
            if fc2.button("Envoyer", width="stretch", disabled="feedback_done" in st.session_state):
                code, fb = api(
                    "POST",
                    "/feedback",
                    json={"prediction_id": p["prediction_id"], "actual_duration_min": actual},
                )
                if code == 200:
                    st.session_state["feedback_done"] = True
                    st.success(
                        "Merci ! "
                        + (
                            "Durée dans la fourchette."
                            if fb["covered"]
                            else "Durée hors fourchette."
                        )
                        + f" Les prochains intervalles s'ajustent (α = {fr(fb['alpha_t'], 3)})."
                    )
                elif code == 409:
                    st.info("Un retour a déjà été enregistré pour cette prédiction.")
                else:
                    st.error(f"Envoi impossible : {esc(fb.get('detail') if fb else code)}")
        with c_why:
            st.markdown(
                '<div class="tm-section">Pourquoi cette durée ?</div>', unsafe_allow_html=True
            )
            code, ex = api("GET", f"/explain/{p['prediction_id']}")
            if code == 200:
                st.altair_chart(factors_chart(ex["factors"]), width="stretch")
                st.caption("Effet de chaque facteur par rapport à un trajet moyen du réseau.")
            else:
                st.info("Explication indisponible pour cette prédiction.")


# ---------------------------------------------------------------------------------------------
# Onglet 2 : assistant (agent LLM)
# ---------------------------------------------------------------------------------------------
def sources_html(ids: list[str]) -> str:
    return (
        '<div class="tm-sources">🔖 Sources : prédiction '
        + ", ".join(f"<code>{esc(s)}</code>" for s in ids)
        + "</div>"
    )


with tab_chat:
    st.session_state.setdefault("chat", [])
    main, side = st.columns([8, 4], gap="medium")
    with side:
        st.markdown(
            """
<div class="tm-card">
  <div class="tm-eyebrow">Assistant TransMobil</div>
  <div class="tm-section">Ce qu'il sait faire</div>
  <ul class="tm-cap" style="padding-left:18px; margin:0">
    <li><b>Durée d'un trajet</b> avec sa fourchette fiable</li>
    <li><b>Comparer les lignes</b> entre deux arrêts</li>
    <li><b>Heure de départ au plus tard</b> pour arriver à temps</li>
    <li><b>Conditions</b> : météo, événements, trafic</li>
    <li><b>Expliquer</b> une prédiction</li>
    <li><b>Enregistrer</b> la durée réelle d'un trajet</li>
  </ul>
  <div class="tm-sub" style="margin-top:12px">Chaque chiffre annoncé vient d'une prédiction
  du service, citée en source. L'assistant refuse les arrêts inconnus, les dates passées et
  les questions hors sujet.</div>
</div>""",
            unsafe_allow_html=True,
        )
        if st.session_state["chat"] and st.button("🗑️  Nouvelle conversation", width="stretch"):
            st.session_state["chat"] = []
            st.session_state.pop("session_id", None)
            st.rerun()
    with main:
        if not st.session_state["chat"]:
            st.markdown(
                '<div class="tm-card"><div class="tm-big" style="font-size:1.8rem">'
                'Bonjour 👋</div><div class="tm-sub">Posez votre question en français, '
                "ou essayez un exemple :</div></div>",
                unsafe_allow_html=True,
            )
            for text in SUGGESTIONS:
                if st.button(f"💬  {text}", width="stretch"):
                    st.session_state["pending"] = text
        for msg in st.session_state["chat"]:
            with st.chat_message(msg["role"], avatar="🧑" if msg["role"] == "user" else "🚌"):
                st.markdown(msg["content"])
                if msg.get("sources"):
                    st.markdown(sources_html(msg["sources"]), unsafe_allow_html=True)
        question = st.session_state.pop("pending", None)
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
                        json={
                            "message": question,
                            "session_id": st.session_state.get("session_id"),
                        },
                    )
                sources: list[str] = []
                if code == 200:
                    st.session_state["session_id"] = rep.get("session_id")
                    answer = rep.get("answer") or "Je n'ai pas de réponse à proposer."
                    sources = rep.get("prediction_ids") or []
                elif code == 503:
                    answer = (
                        "L'assistant n'est pas disponible pour le moment (aucun modèle de "
                        "langage configuré). Utilisez l'onglet « Mon trajet » en attendant."
                    )
                else:
                    detail = rep.get("detail") if isinstance(rep, dict) else rep
                    answer = f"Une erreur est survenue ({code}) : {detail}"
                st.markdown(answer)
                if sources:
                    st.markdown(sources_html(sources), unsafe_allow_html=True)
            st.session_state["chat"].append(
                {"role": "assistant", "content": answer, "sources": sources}
            )
    typed = st.chat_input(
        "Écrivez votre question… ex. : Je pars de Ngor à 8h, j'arrive à Plateau quand ?"
    )
    if typed:
        st.session_state["pending"] = typed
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
    palette = list(MODE_HEX.values())
    color = alt.Color(
        "groupe:N", title=None, scale=alt.Scale(domain=domain, range=palette[: len(domain)])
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
    lines_ = alt.Chart(d).mark_line(strokeWidth=2).encode(x=x, y=y, color=color)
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
    points = lines_.mark_point(filled=True, size=70).encode(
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
        (ref_rules + ref_text + lines_ + points + rule + end_labels).properties(
            height=380, padding={"right": 80}
        )
    )


def segment_heatmap(segments: dict) -> alt.Chart:
    """Couverture des 18 segments : ligne = mode × période, colonne = météo."""
    rows = []
    for seg, v in segments.items():
        mode, peak, weather = seg.split("|")
        rows.append(
            {
                "ligne": f"{LABELS[mode]} · {peak}",
                "météo": cap(LABELS[weather]),
                "coverage": v["coverage"],
                "n": v["n"],
                "txt": pct(v["coverage"], 0),
            }
        )
    seen = {(r["ligne"], r["météo"]) for r in rows}
    for m in ("brt", "bus", "minibus"):
        for pk in ("creuse", "pointe"):
            for w in ("sec", "pluie_legere", "forte_pluie"):
                key = (f"{LABELS[m]} · {pk}", cap(LABELS[w]))
                if key not in seen:
                    rows.append(
                        {"ligne": key[0], "météo": key[1], "coverage": None, "n": 0, "txt": "—"}
                    )
    d = pd.DataFrame(rows)
    y_order = [
        f"{LABELS[m]} · {p}" for m in ("brt", "bus", "minibus") for p in ("creuse", "pointe")
    ]
    x_order = [cap(LABELS[w]) for w in ("sec", "pluie_legere", "forte_pluie")]
    base = alt.Chart(d).encode(
        x=alt.X("météo:N", sort=x_order, title=None, axis=alt.Axis(orient="top", labelAngle=0)),
        y=alt.Y("ligne:N", sort=y_order, title=None, axis=alt.Axis(labelColor=C["text"])),
    )
    empty = (
        base.transform_filter("datum.n == 0")
        .mark_rect(cornerRadius=6, stroke="#0a1020", strokeWidth=3, color="#141d31")
        .encode(tooltip=[alt.Tooltip("ligne:N", title="segment"), alt.Tooltip("météo:N")])
    )
    cells = (
        base.transform_filter("datum.n > 0")
        .mark_rect(cornerRadius=6, stroke="#0a1020", strokeWidth=3)
        .encode(
            color=alt.Color(
                "coverage:Q",
                title="couverture",
                scale=alt.Scale(
                    domain=[0.85, 0.90, 1.0], range=[C["crit"], "#2b3650", C["accent"]], clamp=True
                ),
                legend=alt.Legend(format=".0%", orient="bottom", gradientLength=220),
            ),
            tooltip=[
                alt.Tooltip("ligne:N", title="segment"),
                alt.Tooltip("météo:N"),
                alt.Tooltip("coverage:Q", title="couverture", format=".1%"),
                alt.Tooltip("n:Q", title="trajets"),
            ],
        )
    )
    text = base.mark_text(fontSize=13, fontWeight="bold", color="#ffffff").encode(text="txt:N")
    return chart_config((empty + cells + text).properties(height=330))


def kpi(col, label: str, value: str, detail: str, color: str) -> None:
    col.markdown(
        f'<div class="tm-kpi"><div class="bar" style="background:{color}"></div>'
        f'<div class="tm-eyebrow">{label}</div><div class="v">{value}</div>'
        f'<div class="d">{detail}</div></div>',
        unsafe_allow_html=True,
    )


with tab_cov:
    f1, f2, f3 = st.columns([2, 2, 3])
    window = f1.select_slider(
        "Fenêtre glissante",
        options=[1, 3, 7, 14, 30],
        value=7,
        format_func=lambda v: f"{v} jour" + ("s" if v > 1 else ""),
    )
    by = f2.selectbox("Courbes par", list(GROUPS), format_func=lambda k: GROUPS[k][0])
    f3.caption(
        "La couverture est la part des trajets réels dont la durée est tombée dans la "
        "fourchette annoncée. Objectif : 90 %. Alerte sous 85 %."
    )
    code, cov = api("GET", "/coverage", params={"window_days": window, "by": by, "min_count": 30})
    code_s, cov_s = api(
        "GET", "/coverage", params={"window_days": window, "by": "segment", "min_count": 10}
    )
    if code != 200:
        st.error("Couverture indisponible pour le moment.")
    elif not cov["n"]:
        st.info(
            "Aucun retour réel pour l'instant : la couverture se calcule à partir des durées "
            "réelles envoyées par les usagers (ou rejouées avec `make replay`)."
        )
    else:
        gap = (cov["window_coverage"] - TARGET) * 100
        k1, k2, k3, k4 = st.columns(4)
        kpi(
            k1,
            f"Couverture · {window} derniers jours",
            pct(cov["window_coverage"]),
            f"{'+' if gap >= 0 else '−'}{fr(abs(gap))} pt par rapport à l'objectif",
            C["ok"] if cov["window_coverage"] >= ALERT else C["crit"],
        )
        kpi(k2, "Couverture depuis le début", pct(cov["coverage"]), "objectif : 90 %", C["accent"])
        kpi(
            k3,
            'Ajustement ACI <span style="text-transform:none">α</span>',
            fr(cov["alpha_t"], 3),
            "intervalles élargis" if cov["alpha_t"] < 0.10 else "intervalles resserrés",
            MODE_HEX["bus"],
        )
        end = datetime.fromisoformat(cov["window_end"])
        kpi(
            k4,
            "Trajets réels reçus",
            fr(cov["n"], 0),
            f"jusqu'au {end:%d/%m/%Y}",
            MODE_HEX["minibus"],
        )

        if cov["alerts"]:
            items = "".join(
                f"<li><b>{esc(seg_label(a['segment']))}</b> : {pct(a['coverage'])} "
                f"sur {fr(a['n'], 0)} trajets</li>"
                for a in cov["alerts"]
            )
            st.markdown(
                f'<div class="tm-alert">🚨 <b>Alerte : couverture sous 85 %</b> '
                f"sur les {window} derniers jours"
                f'<ul style="margin:6px 0 0 0">{items}</ul></div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f'<div class="tm-okbox">✅ Aucune alerte : tous les segments suivis restent '
                f"au-dessus de 85 % sur {window} jours.</div>",
                unsafe_allow_html=True,
            )

        g1, g2 = st.columns([7, 5], gap="medium")
        with g1:
            st.markdown(
                f'<div class="tm-section">Évolution par {GROUPS[by][0].lower()}</div>',
                unsafe_allow_html=True,
            )
            if cov["series"]:
                st.altair_chart(
                    coverage_chart(cov["series"], GROUPS[by][1], window), width="stretch"
                )
            else:
                st.info("Pas assez de retours par groupe pour tracer une couverture glissante.")
        with g2:
            st.markdown(
                f'<div class="tm-section">Carte des segments · {window} derniers jours</div>',
                unsafe_allow_html=True,
            )
            if code_s == 200 and cov_s["segments"]:
                st.altair_chart(segment_heatmap(cov_s["segments"]), width="stretch")
                st.caption(
                    "Rouge : sous l'objectif. Case vide : moins de 10 trajets sur la fenêtre "
                    "(la pluie est rare d'octobre à décembre)."
                )
            else:
                st.info("Pas assez de retours par segment sur cette fenêtre.")
        with st.expander("Voir les données (tableau)"):
            if cov["series"]:
                table = pd.DataFrame(
                    {
                        cap(LABELS.get(g, g)): pd.Series({pt["day"]: pt["coverage"] for pt in pts})
                        for g, pts in cov["series"].items()
                    }
                )
                st.dataframe(table.style.format(lambda v: pct(v)), width="stretch")
            if code_s == 200 and cov_s["segments"]:
                seg = pd.DataFrame([{"segment": s, **v} for s, v in cov_s["segments"].items()])
                seg["Segment"] = seg["segment"].map(seg_label)
                seg["Couverture"] = seg["coverage"].map(pct)
                st.dataframe(
                    seg.sort_values("coverage")[["Segment", "Couverture", "n"]].rename(
                        columns={"n": "Trajets"}
                    ),
                    hide_index=True,
                    width="stretch",
                )

st.markdown(
    '<div class="tm-footer">TransMobil SA · Dakar · intervalles de prédiction conforme '
    "(CQR Mondrian + ACI) · projet G03</div>",
    unsafe_allow_html=True,
)
