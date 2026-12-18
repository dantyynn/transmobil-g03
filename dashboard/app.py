"""Tableau de bord TransMobil (EF4.3) : prédire un trajet, suivre la couverture, dialoguer.

    streamlit run dashboard/app.py          (API attendue sur TRANSMOBIL_API_URL, défaut :8000)

Le tableau de bord ne touche jamais aux modèles : il passe uniquement par l'API.
Onglets : « Prédire un trajet » et « Couverture » (étudiant A), « Assistant » (étudiant B).
"""

from __future__ import annotations

import os
from datetime import date, datetime, time

import altair as alt
import httpx
import pandas as pd
import streamlit as st

API_URL = os.getenv("TRANSMOBIL_API_URL", "http://localhost:8000")
TARGET, ALERT = 0.90, 0.85

# Palette validée (scripts/validate_palette.js du guide dataviz) : 3 premiers emplacements
# catégoriels, une variante par thème. La couleur suit l'entité (brt est toujours bleu).
PALETTE = {"light": ["#257de0", "#f47230", "#00b894"], "dark": ["#338ced", "#e76624", "#00a888"]}
INK = {
    "light": {"text": "#191919", "muted": "#666666", "grid": "#e7e7e7", "crit": "#dc3c3d"},
    "dark": {"text": "#efefef", "muted": "#9c9c9c", "grid": "#303030", "crit": "#dc3c3d"},
}
GROUPS = {
    "mode": ("Mode", ["brt", "bus", "minibus"]),
    "peak": ("Heure", ["creuse", "pointe"]),
    "weather": ("Météo", ["sec", "pluie_legere", "forte_pluie"]),
    "segment": ("Segment (mode | heure | météo)", None),
}
LABELS = {
    "brt": "BRT",
    "bus": "Bus",
    "minibus": "Minibus",
    "creuse": "Heure creuse",
    "pointe": "Heure de pointe",
    "sec": "Sec",
    "pluie_legere": "Pluie légère",
    "forte_pluie": "Forte pluie",
}

st.set_page_config(page_title="TransMobil — durées de trajet", page_icon="🚌", layout="wide")
THEME = (
    "dark" if getattr(getattr(st.context, "theme", None), "type", "light") == "dark" else "light"
)
COLORS, C = PALETTE[THEME], INK[THEME]


# ---------------------------------------------------------------------------------------------
# Accès à l'API
# ---------------------------------------------------------------------------------------------
def api(method: str, path: str, **kw):
    """Renvoie (code HTTP, JSON). Une API injoignable donne le code 0."""
    try:
        r = httpx.request(method, API_URL + path, timeout=30, **kw)
        return r.status_code, (r.json() if r.content else None)
    except httpx.HTTPError as exc:
        return 0, {"detail": f"API injoignable ({API_URL}) : {exc}"}


@st.cache_data(ttl=300)
def load_stops() -> pd.DataFrame:
    code, data = api("GET", "/stops")
    return (
        pd.DataFrame(data)
        if code == 200
        else pd.DataFrame(columns=["stop_id", "stop_name", "commune"])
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


def fmt_min(x: float) -> str:
    return f"{x:.0f} min" if x >= 10 else f"{x:.1f} min".replace(".", ",")


# ---------------------------------------------------------------------------------------------
# En-tête : état du service
# ---------------------------------------------------------------------------------------------
st.title("TransMobil SA — durée des trajets à 90 %")
code, health = api("GET", "/health")
if code != 200:
    st.error(f"⛔ {health['detail'] if health else 'API indisponible'}")
    st.stop()
st.caption(
    f"API {API_URL} · modèle {health['primary_model']} · ACI γ = {health['gamma']} · "
    f"{health['n_feedback']} retours reçus"
)

tab_pred, tab_cov, tab_chat = st.tabs(["Prédire un trajet", "Couverture", "Assistant"])


# ---------------------------------------------------------------------------------------------
# Onglet 1 : prédire un trajet
# ---------------------------------------------------------------------------------------------
def interval_chart(p: dict) -> alt.Chart:
    """Intervalle annoncé [lower, upper] et médiane q50, sur un axe en minutes."""
    d = pd.DataFrame([p])
    lo_axis = 0
    hi_axis = max(p["upper"] * 1.15, p["upper"] + 5)
    x = alt.X("lower:Q", scale=alt.Scale(domain=[lo_axis, hi_axis]), title="minutes")
    band = (
        alt.Chart(d)
        .mark_bar(height=26, cornerRadius=4, color=COLORS[0], opacity=0.35)
        .encode(
            x=x,
            x2="upper:Q",
            tooltip=[
                alt.Tooltip("lower:Q", title="borne basse", format=".1f"),
                alt.Tooltip("q50:Q", title="médiane", format=".1f"),
                alt.Tooltip("upper:Q", title="borne haute", format=".1f"),
            ],
        )
    )
    med = alt.Chart(d).mark_tick(thickness=3, size=34, color=COLORS[0]).encode(x="q50:Q")
    lo_lab = (
        alt.Chart(d)
        .mark_text(color=C["text"], fontSize=13, align="right", dx=-8)
        .encode(x="lower:Q", text=alt.value(fmt_min(p["lower"])))
    )
    hi_lab = (
        alt.Chart(d)
        .mark_text(color=C["text"], fontSize=13, align="left", dx=8)
        .encode(x="upper:Q", text=alt.value(fmt_min(p["upper"])))
    )
    med_lab = (
        alt.Chart(d)
        .mark_text(color=C["text"], fontSize=12, dy=-26)
        .encode(x="q50:Q", text=alt.value(f"médiane {fmt_min(p['q50'])}"))
    )
    return chart_config(
        (band + med + lo_lab + hi_lab + med_lab).properties(height=90)
    ).configure_axisX(grid=False)


def factors_chart(factors: list[dict]) -> alt.Chart:
    d = pd.DataFrame(factors)
    d["sens"] = d["sens"].map(
        {"allonge": "allonge le trajet", "raccourcit": "raccourcit le trajet"}
    )
    d["label"] = d["effet_pct"].map(lambda v: f"{v:+.0f} %")
    order = d["facteur"].tolist()
    base = alt.Chart(d).encode(y=alt.Y("facteur:N", sort=order, title=None))
    bars = base.mark_bar(cornerRadius=4, height=18).encode(
        x=alt.X(
            "effet_pct:Q",
            title="effet sur la durée médiane (%)",
            scale=alt.Scale(
                domain=[
                    -max(abs(d["effet_pct"]).max() * 1.3, 10),
                    max(abs(d["effet_pct"]).max() * 1.3, 10),
                ]
            ),
        ),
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
    with st.form("trajet"):
        c1, c2 = st.columns(2)
        origin = c1.selectbox("Départ", labels_sorted, index=None, placeholder="Choisir un arrêt")
        dest = c2.selectbox("Arrivée", labels_sorted, index=None, placeholder="Choisir un arrêt")
        c3, c4, c5 = st.columns([1, 1, 2])
        day = c3.date_input("Jour", value=date(2025, 10, 6), format="DD/MM/YYYY")
        hour = c4.time_input("Heure de départ", value=time(7, 30), step=300)
        conf = c5.slider("Niveau de confiance", 0.50, 0.99, 0.90, 0.01, format="%.2f")
        with st.expander("Conditions (sinon : calendrier connu, ou temps sec)"):
            c6, c7, c8 = st.columns(3)
            weather = c6.selectbox(
                "Météo",
                ["auto", "sec", "pluie_legere", "forte_pluie"],
                format_func=lambda v: LABELS.get(v, v),
            )
            event = c7.selectbox(
                "Événement", ["auto", "aucun", "marche", "match", "fete_religieuse"]
            )
            traffic = c8.slider("Indice de trafic (0 = fluide)", 0.0, 1.0, 0.4, 0.05)
            use_traffic = c8.checkbox("Utiliser cet indice", value=False)
        go = st.form_submit_button("Prédire", type="primary")

    if go:
        if not origin or not dest:
            st.warning("Choisis un arrêt de départ et un arrêt d'arrivée.")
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
            code, p = api("POST", "/predict", json=body)
            if code != 200:
                st.error(f"⛔ {p.get('detail') if isinstance(p, dict) else p}")
            else:
                st.session_state["last_pred"] = (p, body)

    if "last_pred" in st.session_state:
        p, body = st.session_state["last_pred"]
        st.subheader(f"Entre {fmt_min(p['lower'])} et {fmt_min(p['upper'])}")
        st.caption(
            f"{p['origin_name']} → {p['dest_name']} · ligne {p['line_id']} ({p['mode']}, "
            f"{p['n_stops']} arrêts, {p['distance_km']:.1f} km) · confiance "
            f"{p['confidence']:.0%} · méthode {p['method']} · prédiction {p['prediction_id']}"
        )
        st.altair_chart(interval_chart(p), width="stretch")

        left, right = st.columns(2)
        with left:
            st.markdown("**Pourquoi cette durée ?**")
            code, ex = api("GET", f"/explain/{p['prediction_id']}")
            if code == 200:
                st.altair_chart(factors_chart(ex["factors"]), width="stretch")
                st.caption(ex["reference"])
            else:
                st.info(ex.get("detail", "Explication indisponible"))
        with right:
            st.markdown("**Autres lignes directes** (classées par borne haute)")
            code, routes = api("POST", "/routes", json={k: v for k, v in body.items()})
            if code == 200:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Ligne": r["line_id"],
                                "Mode": r["mode"],
                                "Arrêts": r["n_stops"],
                                "Médiane (min)": r["q50"],
                                "Intervalle (min)": f"{r['lower']:.0f} – {r['upper']:.0f}",
                            }
                            for r in routes
                        ]
                    ),
                    hide_index=True,
                    width="stretch",
                )
            st.markdown("**Durée réelle observée ?**")
            fc1, fc2 = st.columns([2, 1])
            actual = fc1.number_input(
                "minutes",
                min_value=0.5,
                max_value=600.0,
                value=float(round(p["q50"])),
                label_visibility="collapsed",
            )
            if fc2.button("Envoyer le retour"):
                code, fb = api(
                    "POST",
                    "/feedback",
                    json={"prediction_id": p["prediction_id"], "actual_duration_min": actual},
                )
                (st.success if code == 200 else st.error)(
                    fb["message"] + f" (α_t = {fb['alpha_t']:.4f})"
                    if code == 200
                    else fb.get("detail")
                )


# ---------------------------------------------------------------------------------------------
# Onglet 2 : couverture
# ---------------------------------------------------------------------------------------------
def coverage_chart(series: dict, order: list[str], window: int) -> alt.Chart:
    rows = [
        {"day": pt["day"], "groupe": LABELS.get(g, g), "coverage": pt["coverage"]}
        for g, pts in series.items()
        for pt in pts
    ]
    d = pd.DataFrame(rows)
    d["day"] = pd.to_datetime(d["day"])
    domain = [LABELS.get(g, g) for g in order if g in series]
    color = alt.Color(
        "groupe:N", title=None, scale=alt.Scale(domain=domain, range=COLORS[: len(domain)])
    )
    ymin = min(0.80, float(d["coverage"].min()) - 0.01)
    yscale = alt.Scale(domain=[ymin, 1.0], zero=False, clamp=True)
    y = alt.Y(
        "coverage:Q",
        title=f"couverture glissante {window} j",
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
        {"y": [TARGET, ALERT], "t": ["cible 90 %", "seuil d'alerte 85 %"], "dash": [[4, 4], [2, 3]]}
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

    # étiquette directe en fin de ligne (texte à l'encre normale, pas à la couleur de la série)
    last = d.sort_values("day").groupby("groupe").tail(1)
    end_labels = (
        alt.Chart(last)
        .mark_text(align="left", dx=8, fontSize=12, color=C["text"])
        .encode(x=x, y=y, text="groupe:N")
    )
    return chart_config(
        (ref_rules + ref_text + lines + points + rule + end_labels).properties(
            height=340, padding={"right": 90}
        )
    )


with tab_cov:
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
        st.error(f"⛔ {cov}")
    elif not cov["n"]:
        st.info(
            "Aucun retour réel pour l'instant : la couverture se calcule à partir de /feedback "
            "(lancer `make replay` pour rejouer octobre-décembre)."
        )
    else:
        k1, k2, k3, k4 = st.columns(4)
        k1.metric(
            f"Couverture, {window} derniers jours",
            f"{cov['window_coverage']:.1%}",
            f"{(cov['window_coverage'] - TARGET) * 100:+.1f} pt vs cible",
            delta_color="off",
        )
        k2.metric("Couverture depuis le début", f"{cov['coverage']:.1%}")
        k3.metric(
            "Niveau ACI α_t",
            f"{cov['alpha_t']:.3f}",
            "intervalles élargis" if cov["alpha_t"] < 0.10 else "intervalles resserrés",
            delta_color="off",
        )
        k4.metric("Retours réels", f"{cov['n']:,}".replace(",", " "))
        st.caption(f"Fenêtre se terminant le {cov['window_end'][:10]} (dernier départ connu).")

        if cov["alerts"]:
            st.error(
                "⚠ **Alerte couverture < 85 %** — "
                + " ; ".join(
                    f"{a['segment']} : {a['coverage']:.1%} ({a['n']} trajets)"
                    for a in cov["alerts"]
                )
            )
        else:
            st.success(
                f"✓ Aucune alerte : tous les segments suivis restent ≥ 85 % sur {window} jours."
            )

        order = GROUPS[by][1] or sorted(cov["series"])
        if by == "segment":
            st.markdown(f"**Couverture sur {window} jours par segment** (≥ 30 retours)")
            seg = pd.DataFrame([{"segment": s, **v} for s, v in cov["segments"].items()])
            seg[["mode", "heure", "météo"]] = seg["segment"].str.split("|", expand=True)
            seg["statut"] = seg["coverage"].map(lambda c: "⚠ sous 85 %" if c < ALERT else "✓")
            seg = seg.sort_values("coverage")
            st.dataframe(
                seg[["mode", "heure", "météo", "coverage", "n", "statut"]],
                hide_index=True,
                width="stretch",
                column_config={
                    "coverage": st.column_config.ProgressColumn(
                        "couverture", format="%.3f", min_value=0.0, max_value=1.0
                    ),
                    "n": "trajets",
                },
            )
        elif cov["series"]:
            st.altair_chart(coverage_chart(cov["series"], order, window), width="stretch")
            with st.expander("Voir les données (tableau)"):
                table = pd.DataFrame(
                    {
                        LABELS.get(g, g): pd.Series({p["day"]: p["coverage"] for p in pts})
                        for g, pts in cov["series"].items()
                    }
                )
                st.dataframe(table.style.format("{:.1%}"), width="stretch")
        else:
            st.info("Pas assez de retours par groupe pour tracer une couverture glissante.")


# ---------------------------------------------------------------------------------------------
# Onglet 3 : assistant (agent LLM, étudiant B)
# ---------------------------------------------------------------------------------------------
with tab_chat:
    st.session_state.setdefault("chat", [])
    for msg in st.session_state["chat"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
    question = st.chat_input("Ex. : Je pars de Parcelles à 7h30, j'arrive à Plateau quand ?")
    if question:
        st.session_state["chat"].append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)
        code, rep = api(
            "POST",
            "/chat",
            json={"message": question, "session_id": st.session_state.get("session_id")},
        )
        if code == 200:
            st.session_state["session_id"] = rep.get("session_id")
            answer = rep.get("answer") or rep.get("message") or str(rep)
        elif code == 503:
            detail = rep.get("detail") if isinstance(rep, dict) else rep
            answer = f"Assistant indisponible : {detail}"
        else:
            answer = f"Erreur {code} : {rep.get('detail') if isinstance(rep, dict) else rep}"
        st.session_state["chat"].append({"role": "assistant", "content": answer})
        with st.chat_message("assistant"):
            st.markdown(answer)
