"""T18 — Expérience de validité (EF2.6) et comparaison avec MAPIE (EF2.5).

Prérequis : modèles entraînés et calibrés (make train calibrate).
Sorties : docs/validite_mapie.json et docs/figures/validite_beta.png.

    PYTHONPATH=src python notebooks/validite_mapie.py
"""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from scipy import stats  # noqa: E402

from transmobil.conformal.validity import (  # noqa: E402
    beta_reference,
    mapie_comparison,
    summarize_draws,
    validity_draws,
)
from transmobil.data import load_trips, temporal_split  # noqa: E402
from transmobil.pipeline import ALPHA, HI_Q, LO_Q, TARGET, Paths, predict_sorted  # noqa: E402

N_CAL = (500, 2000)  # tailles de calibration testées (n = 2000 : courbe principale)
N_DRAWS = 100
OUT = Path("docs/validite_mapie.json")
FIG = Path("docs/figures/validite_beta.png")
# Palette de référence (série 1 bleu, série 2 orange), encres de texte neutres.
BLUE, ORANGE, INK, INK2 = "#257de0", "#f47230", "#191919", "#666666"


def quantiles(model, df):
    P, _ = predict_sorted(model, df)
    return P[LO_Q].to_numpy(), P[HI_Q].to_numpy(), P[0.5].to_numpy()


def figure(cov: np.ndarray, n_cal: int, summary: dict) -> None:
    ref = beta_reference(n_cal, ALPHA)
    fig, ax = plt.subplots(figsize=(7.2, 3.8), dpi=150)
    bins = np.linspace(cov.min() - 0.004, cov.max() + 0.004, 18)
    ax.hist(
        cov,
        bins=bins,
        density=True,
        color=BLUE,
        edgecolor="white",
        linewidth=2,
        label=f"{len(cov)} tirages (couverture observée)",
    )
    xs = np.linspace(bins[0], bins[-1], 400)
    ax.plot(
        xs,
        stats.beta(ref["a"], ref["b"]).pdf(xs),
        color=ORANGE,
        linewidth=2,
        label=f"Beta({ref['a']:.0f}, {ref['b']:.0f}) théorique",
    )
    ax.axvline(1 - ALPHA, color=INK2, linewidth=1, linestyle="--")
    ax.text(
        1 - ALPHA,
        ax.get_ylim()[1] * 0.98,
        "1 − α = 0,90  ",
        color=INK2,
        va="top",
        ha="right",
        fontsize=8,
    )
    ax.set_xlabel("Couverture empirique sur la partie test d'août", color=INK)
    ax.set_ylabel("Densité", color=INK)

    def fr(v: float, d: int) -> str:
        return f"{v:.{d}f}".replace(".", ",")

    ax.set_title(
        f"CQR, n = {n_cal} points de calibration : moyenne {fr(summary['observed_mean'], 3)} "
        f"(théorie {fr(ref['mean'], 3)}), écart-type {fr(summary['observed_sd'], 4)}",
        fontsize=9,
        color=INK,
        loc="left",
    )
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#cccccc")
    ax.tick_params(colors=INK2, labelsize=8)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: fr(v, 3)))
    ax.legend(frameon=False, fontsize=8, labelcolor=INK)
    fig.tight_layout()
    FIG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG)


def main() -> None:
    paths = Paths()
    _, cal, val = temporal_split(load_trips(paths.data_dir))
    bundle = joblib.load(paths.models_file)
    primary = joblib.load(paths.calib_file)["primary"]
    model = bundle["models"][primary]
    lo_c, hi_c, q50_c = quantiles(model, cal)
    lo_v, hi_v, q50_v = quantiles(model, val)
    y_c, y_v = cal[TARGET].to_numpy(float), val[TARGET].to_numpy(float)

    result: dict = {"model": primary, "alpha": ALPHA, "validity": {}, "mapie": {}}
    draws = {}
    for n_cal in N_CAL:
        cov = validity_draws(y_c, lo_c, hi_c, n_cal=n_cal, alpha=ALPHA, n_draws=N_DRAWS, seed=n_cal)
        draws[n_cal] = cov
        result["validity"][str(n_cal)] = summarize_draws(cov, n_cal, len(y_c) - n_cal, ALPHA)
        print(f"[validité] n={n_cal}: {json.dumps(result['validity'][str(n_cal)], indent=1)}")
    figure(draws[N_CAL[-1]], N_CAL[-1], result["validity"][str(N_CAL[-1])])

    # MAPIE : calibration sur août, test sur septembre (découpage temporel du projet).
    result["mapie"] = mapie_comparison(y_c, lo_c, hi_c, q50_c, y_v, lo_v, hi_v, q50_v, ALPHA)
    print(f"[MAPIE] {json.dumps(result['mapie'], indent=1)}")
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"-> {OUT}, {FIG}")


if __name__ == "__main__":
    main()
