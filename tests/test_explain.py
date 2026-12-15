"""Explications SHAP de q50 (T21)."""

from test_pipeline import nine_months
from transmobil.data import temporal_split
from transmobil.quantile import BoostedQuantile, LinearQuantile
from transmobil.quantile.explain import Explainer


def test_linear_shap_sums_to_prediction_gap():
    """Additivité : somme des contributions = log q50(x) - log q50 du trajet moyen."""
    train, _, valid = temporal_split(nine_months())
    model = LinearQuantile(backend="numpy", max_iter=50).fit(train)
    ex = Explainer(model, train)
    row = valid.head(1)
    total = ex.contributions(row).sum(axis=1).iloc[0]
    beta = model.coefs_[0.5]
    expected = float(model._design(row)[0] @ beta - ex.mean_ @ beta)
    assert abs(total - expected) < 1e-9


def test_top_factors_for_both_model_kinds():
    train, _, valid = temporal_split(nine_months())
    lin = LinearQuantile(backend="numpy", max_iter=50).fit(train)
    gbm = BoostedQuantile(quantiles=[0.5], rounds={0.5: 20}).fit(train)
    for model in (lin, gbm):
        top = Explainer(model, train).top_factors(valid.head(1), k=5)
        assert len(top) == 5 and {"facteur", "effet_pct", "sens"} <= set(top[0])
