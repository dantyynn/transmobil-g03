"""Pipeline hors ligne reproductible : train -> calibrate -> evaluate -> metrics.json.

    python -m transmobil.pipeline train       # ajuste les 3 modèles quantiles (janvier-juillet)
    python -m transmobil.pipeline calibrate   # split, CQR, Mondrian, scores ACI (août)
    python -m transmobil.pipeline evaluate    # métriques sur septembre -> metrics.json
    python -m transmobil.pipeline all         # les trois à la suite

Ce sont les cibles `make train calibrate evaluate` du Makefile.

Règles respectées :
  - découpage TEMPOREL (train <= juillet, calibration = août, validation = septembre) ;
  - le modèle « principal » (celui que l'API sert) est choisi sur AOÛT (pinball moyenne), jamais
    sur septembre, pour que les chiffres de septembre restent une évaluation honnête ;
  - tous les quantiles sont triés (réarrangement monotone) avant usage : croisement = 0.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from transmobil.conformal import calibrate_cqr, calibrate_mondrian_cqr
from transmobil.data import TARGET, load_trips, temporal_split
from transmobil.data.segments import segment_labels
from transmobil.intervals import aci_stream, cqr_bounds, mondrian_bounds, split_bounds
from transmobil.metrics import (
    coverage,
    coverage_by_segment,
    mean_width,
    pinball,
    rolling_coverage,
    winkler,
)
from transmobil.quantile import (
    QUANTILES,
    BoostedQuantile,
    ForestQuantile,
    LinearQuantile,
    crossing_rate,
    sort_quantiles,
)
from transmobil.quantile.baseline import Baseline

ALPHA = 0.10
LO_Q, HI_Q = ALPHA / 2, 1 - ALPHA / 2  # 0.05 et 0.95
TEAM = ["Danty Thiane NDOUR", "Mouhamadou Gueram DIAGNE"]
MODEL_NAMES = ["quantreg", "lgbm", "qrf"]
GAMMAS = (0.001, 0.005, 0.01, 0.02, 0.05)  # pas d'apprentissage ACI testés (EF2.4 : >= 3)
MIN_SEGMENT_EVAL = 100  # taille minimale d'un segment pour le « pire segment »


@dataclass
class Paths:
    data_dir: Path = Path("data/raw")
    models_dir: Path = Path("models")
    metrics: Path = Path("metrics.json")
    details: Path = Path("docs/metrics_details.json")
    lgbm_params: Path = Path("docs/best_params_lgbm.json")
    agent_eval: Path = Path("docs/agent_eval.json")
    sim_trips: Path = Path("data/sim/trips_2025.parquet")  # simulateur (mois 10-12 avec dérive)

    @property
    def models_file(self) -> Path:
        return self.models_dir / "quantile_models.joblib"

    @property
    def calib_file(self) -> Path:
        return self.models_dir / "calibration.joblib"


@dataclass
class ModelConfig:
    """Réglages des modèles. `fast()` sert aux tests (petits modèles, quelques secondes)."""

    linear: dict = field(default_factory=dict)
    lgbm: dict = field(default_factory=dict)
    qrf: dict = field(default_factory=dict)

    @classmethod
    def fast(cls) -> ModelConfig:
        return cls(
            linear={"backend": "numpy", "max_iter": 50},
            lgbm={"rounds": {0.05: 30, 0.5: 30, 0.95: 30}},
            qrf={"n_estimators": 10},
        )


# ---------------------------------------------------------------------------------------------
# Utilitaires
# ---------------------------------------------------------------------------------------------
def _lgbm_kwargs(paths: Paths) -> dict:
    """Meilleurs hyperparamètres Optuna (T11) s'ils ont été journalisés."""
    if not paths.lgbm_params.exists():
        return {}
    saved = json.loads(paths.lgbm_params.read_text(encoding="utf-8"))
    return {"params": saved["params"], "rounds": {float(k): v for k, v in saved["rounds"].items()}}


def predict_sorted(model, df: pd.DataFrame) -> tuple[pd.DataFrame, float]:
    """Prédit les 7 quantiles, puis trie.

    Renvoie (quantiles triés, taux de croisement AVANT tri)."""
    raw = model.predict(df)
    raw = raw[sorted(raw.columns)]
    return sort_quantiles(raw), crossing_rate(raw)


def mean_pinball(y, P: pd.DataFrame) -> float:
    return float(np.mean([pinball(y, P[t], t) for t in P.columns]))


def interval_metrics(y, lo, hi, centre=None) -> dict:
    """Couverture, largeur, Winkler. `centre` (milieu de l'intervalle du modèle) sert au score
    de Winkler des intervalles vides éventuels (voir `transmobil.metrics`)."""
    return {
        "coverage": round(coverage(y, lo, hi), 4),
        "mean_width": round(mean_width(lo, hi), 4),
        "winkler": round(winkler(y, lo, hi, ALPHA, centre=centre), 4),
    }


def _load_split(paths: Paths):
    return temporal_split(load_trips(paths.data_dir))


# ---------------------------------------------------------------------------------------------
# Étape 1 : entraînement
# ---------------------------------------------------------------------------------------------
def train(paths: Paths | None = None, config: ModelConfig | None = None, split=None) -> dict:
    paths, config = paths or Paths(), config or ModelConfig()
    tr, _, _ = split or _load_split(paths)
    lgbm_kw = {**_lgbm_kwargs(paths), **config.lgbm}
    models = {
        "quantreg": LinearQuantile(quantiles=QUANTILES, **config.linear),
        "lgbm": BoostedQuantile(quantiles=QUANTILES, **lgbm_kw),
        "qrf": ForestQuantile(quantiles=QUANTILES, **config.qrf),
    }
    for name, model in models.items():
        print(f"[train] {name} ...", flush=True)
        model.fit(tr)
    baseline = Baseline().fit(tr)
    paths.models_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump({"models": models, "baseline": baseline, "quantiles": QUANTILES}, paths.models_file)
    print(f"[train] modèles enregistrés dans {paths.models_file}")
    return models


# ---------------------------------------------------------------------------------------------
# Étape 2 : calibration (août)
# ---------------------------------------------------------------------------------------------
def calibrate(paths: Paths | None = None, split=None) -> dict:
    paths = paths or Paths()
    _, cal, _ = split or _load_split(paths)
    bundle = joblib.load(paths.models_file)
    y = cal[TARGET].to_numpy()
    groups = segment_labels(cal).tolist()
    per_model, cal_pinball = {}, {}
    for name, model in bundle["models"].items():
        P, _ = predict_sorted(model, cal)
        lo, hi, q50 = (P[q].to_numpy().tolist() for q in (LO_Q, HI_Q, 0.5))
        y_l = y.tolist()
        per_model[name] = {
            # split conformal = CQR sur l'intervalle dégénéré [q50, q50] : score |y - q50|
            "split": calibrate_cqr(y_l, q50, q50, ALPHA),
            "cqr": calibrate_cqr(y_l, lo, hi, ALPHA),
            "mondrian": calibrate_mondrian_cqr(
                y_l, lo, hi, groups, alpha=ALPHA, min_group_size=200
            ),
        }
        cal_pinball[name] = mean_pinball(y, P)
    primary = min(cal_pinball, key=cal_pinball.get)  # choix fait sur AOÛT uniquement
    calib = {
        "alpha": ALPHA,
        "primary": primary,
        "calibration_pinball": cal_pinball,
        "per_model": per_model,
        "gamma": None,
    }
    joblib.dump(calib, paths.calib_file)
    print(f"[calibrate] modèle principal : {primary} (pinball août {cal_pinball[primary]:.3f})")
    return calib


# ---------------------------------------------------------------------------------------------
# Étape 3 : évaluation (septembre) -> metrics.json
# ---------------------------------------------------------------------------------------------
def choose_gamma(results: dict) -> float:
    """Règle de choix du gamma ACI.

    Parmi les gammas dont la couverture glissante 7 j ne descend jamais sous 0,88, on garde ceux
    dont le Winkler est à moins de 1 % du meilleur (en dessous, la différence est du bruit), puis
    on prend la meilleure couverture glissante minimale : c'est elle qui déclenche les alertes.
    Si aucun ne tient 0,88, on prend la meilleure couverture glissante minimale.

    Règle révisée le 15/12 : la version « plus petit Winkler » retenait gamma = 0,001, trop lent
    pour l'API qui reçoit beaucoup moins de retours par jour que le flux d'évaluation (le rejeu
    descendait à 0,848 de couverture glissante minimale).
    """
    ok = {g: r for g, r in results.items() if r["rolling_7d_min_coverage"] >= 0.88}
    if not ok:
        return max(results, key=lambda g: results[g]["rolling_7d_min_coverage"])
    best = min(r["winkler"] for r in ok.values())
    near = {g: r for g, r in ok.items() if r["winkler"] <= best * 1.01}
    return max(near, key=lambda g: (near[g]["rolling_7d_min_coverage"], -g))


def run_tests() -> dict:
    """Lance pytest et compte les tests (champ `tests` de metrics.json)."""
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "junit.xml"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                f"--junitxml={report}",
            ],
            capture_output=True,
            check=False,
        )
        if not report.exists():
            return {"passed": 0, "total": 0}
        root = ET.parse(report).getroot()
        suite = root if root.tag == "testsuite" else root.find("testsuite")
        total = int(suite.get("tests", 0))
        bad = sum(int(suite.get(k, 0)) for k in ("failures", "errors", "skipped"))
        return {"passed": total - bad, "total": total}


def agent_block(paths: Paths) -> dict:
    """Résultats de l'agent (T23, étudiant B) s'ils existent, sinon des zéros explicites."""
    default = {
        "providers": ["api_model", "ollama_model"],
        "tool_selection_accuracy": {"api_model": 0.0, "ollama_model": 0.0},
        "argument_accuracy": {"api_model": 0.0, "ollama_model": 0.0},
        "hallucinated_numbers": 0,
        "traps_handled": 0,
    }
    if paths.agent_eval.exists():
        default.update(json.loads(paths.agent_eval.read_text(encoding="utf-8")))
    return default


def evaluate(paths: Paths | None = None, split=None, with_tests: bool = True) -> dict:
    paths = paths or Paths()
    _, _, val = split or _load_split(paths)
    bundle = joblib.load(paths.models_file)
    calib = joblib.load(paths.calib_file)
    y = val[TARGET].to_numpy()
    ts = val["departure_ts"].to_numpy()
    labels = pd.Series(segment_labels(val), index=val.index)
    details: dict = {
        "primary_model": calib["primary"],
        "calibration_pinball": calib["calibration_pinball"],
        "models": {},
    }

    # ---- EF1 : modèles quantiles ----
    quantile_models, preds = {}, {}
    for name, model in bundle["models"].items():
        raw = model.predict(val)
        raw = raw[sorted(raw.columns)]
        P = sort_quantiles(raw)
        preds[name] = P
        pm = calib["per_model"][name]
        lo_c, hi_c = cqr_bounds(pm["cqr"], P[LO_Q], P[HI_Q])
        details["models"][name] = {
            "pinball_by_quantile": {str(t): round(pinball(y, P[t], t), 4) for t in P.columns},
            "raw_interval": interval_metrics(y, P[LO_Q], P[HI_Q]),
            "cqr": {
                **interval_metrics(y, lo_c, hi_c, (P[LO_Q] + P[HI_Q]) / 2),
                "qhat": round(pm["cqr"].correction, 4),
            },
        }
        quantile_models[name] = {
            "pinball_mean": round(mean_pinball(y, P), 4),
            "crossing_rate_before": round(crossing_rate(raw), 4),
            "crossing_rate_after": round(crossing_rate(P), 4),
        }
    quantile_models["third"] = {"name": "qrf", **quantile_models.pop("qrf")}

    # ---- EF2 : intervalles, sur le modèle principal ----
    primary = calib["primary"]
    P, pm = preds[primary], calib["per_model"][primary]
    lo_q, hi_q = P[LO_Q].to_numpy(), P[HI_Q].to_numpy()

    _, b_lo, b_hi = bundle["baseline"].predict(val)
    intervals = {"naive": interval_metrics(y, b_lo, b_hi)}
    mid_q = (lo_q + hi_q) / 2
    intervals["split"] = interval_metrics(y, *split_bounds(pm["split"], P[0.5]), P[0.5])
    intervals["cqr"] = interval_metrics(y, *cqr_bounds(pm["cqr"], lo_q, hi_q), mid_q)

    m_lo, m_hi = mondrian_bounds(pm["mondrian"], lo_q, hi_q, labels)
    by_seg = coverage_by_segment(y, m_lo, m_hi, labels)
    counts = labels.value_counts()
    big = by_seg[counts[by_seg.index] >= MIN_SEGMENT_EVAL]
    worst = float(big.min()) if len(big) else float(by_seg.min())
    intervals["mondrian"] = {
        **interval_metrics(y, m_lo, m_hi, mid_q),
        "worst_segment_coverage": round(worst, 4),
    }
    details["mondrian_segments"] = {
        k: {"coverage": round(float(v), 4), "n": int(counts[k])} for k, v in by_seg.items()
    }
    mon = pm["mondrian"]
    details["mondrian_pooled_segments"] = [
        {"segment": g, "n_calibration": mon.group_counts[g]} for g in mon.fallback_groups
    ]

    # ---- ACI : flux de test ordonné dans le temps ----
    # Flux = mois 10-12 du simulateur (avec la dérive BRT) s'il a été généré, sinon septembre.
    s_y, s_lo, s_hi, s_ts = y, lo_q, hi_q, ts
    details["aci_stream"] = "septembre (réel, sans dérive)"
    if paths.sim_trips.exists():
        sim = pd.read_parquet(paths.sim_trips)
        sim = sim[sim["departure_ts"].dt.month >= 10].sort_values("departure_ts")
        if len(sim):
            P_s, _ = predict_sorted(bundle["models"][primary], sim)
            s_y, s_ts = sim[TARGET].to_numpy(), sim["departure_ts"].to_numpy()
            s_lo, s_hi = P_s[LO_Q].to_numpy(), P_s[HI_Q].to_numpy()
            details["aci_stream"] = f"simulateur octobre-décembre avec dérive ({len(sim)} trajets)"
            st_lo, st_hi = cqr_bounds(pm["cqr"], s_lo, s_hi)
            details["cqr_static_on_aci_stream"] = {
                **interval_metrics(s_y, st_lo, st_hi, (s_lo + s_hi) / 2),
                "rolling_7d_min_coverage": round(
                    float(rolling_coverage(s_y, st_lo, st_hi, s_ts).min()), 4
                ),
            }
    aci_results = {}
    for g in GAMMAS:
        a_lo, a_hi, alphas = aci_stream(s_y, s_lo, s_hi, pm["cqr"], ALPHA, g, timestamps=s_ts)
        r7 = rolling_coverage(s_y, a_lo, a_hi, s_ts)
        aci_results[g] = {
            **interval_metrics(s_y, a_lo, a_hi, (s_lo + s_hi) / 2),
            "n_empty_intervals": int(np.isnan(a_lo).sum()),
            "rolling_7d_min_coverage": round(float(r7.min()), 4),
            "alpha_t_final": round(float(alphas[-1]), 4),
        }
    gamma = choose_gamma(aci_results)
    details["aci_by_gamma"] = {str(g): r for g, r in aci_results.items()}
    best = aci_results[gamma]
    intervals["aci"] = {
        "coverage": best["coverage"],
        "mean_width": best["mean_width"],
        "gamma": gamma,
        "rolling_7d_min_coverage": best["rolling_7d_min_coverage"],
    }
    calib["gamma"] = gamma
    joblib.dump(calib, paths.calib_file)  # l'API reprend ce gamma

    metrics = {
        "team": TEAM,
        "alpha": ALPHA,
        "quantile_models": quantile_models,
        "intervals": intervals,
        "agent": agent_block(paths),
        "tests": run_tests() if with_tests else {"passed": 0, "total": 0},
    }
    paths.metrics.write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    paths.details.parent.mkdir(parents=True, exist_ok=True)
    paths.details.write_text(json.dumps(details, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(metrics, indent=2, ensure_ascii=False))
    return metrics


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=["train", "calibrate", "evaluate", "all"])
    parser.add_argument(
        "--no-tests", action="store_true", help="ne pas lancer pytest dans evaluate"
    )
    args = parser.parse_args(argv)
    paths = Paths()
    split = _load_split(paths) if args.step == "all" else None
    if args.step in ("train", "all"):
        train(paths, split=split)
    if args.step in ("calibrate", "all"):
        calibrate(paths, split=split)
    if args.step in ("evaluate", "all"):
        evaluate(paths, split=split, with_tests=not args.no_tests)


if __name__ == "__main__":
    main()
