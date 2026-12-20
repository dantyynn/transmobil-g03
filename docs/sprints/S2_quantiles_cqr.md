# Revue de sprint S2 — Modèles quantiles et CQR (12–15 décembre 2026)

*Rédigée le 15/12. Les chiffres sont ceux de `metrics.json` (validation = septembre).*

## Fait
- T10 (A) : régression quantile linéaire (splines sur l'heure, interactions heure × mode),
  7 quantiles, pinball par quantile dans `docs/metrics_details.json`. Pinball moyenne 2,186.
- T11 (A) : LightGBM quantile, 30 essais Optuna en validation temporelle interne
  (janv.–mai / juin–juil.), meilleurs paramètres dans `docs/best_params_lgbm.json`. Pinball 2,196.
- T12 (A) : Quantile Regression Forest, pinball 2,263 ; comparée aux deux autres.
- T13 (A) : croisement corrigé par tri (réarrangement de Chernozhukov) : LightGBM 3,0 % → 0 %.
- T14 (B) : CQR, Mondrian et ACI codés par Gueram le 11/12 (pull request #1, non fusionnée).
  Une seconde implémentation existe côté A ; c'est elle qui donne ici : CQR 0,896 de couverture (critère 0,88–0,92 ✓),
  largeur 28,1 min contre 79,6 pour la baseline.
- En plus : pipeline reproductible `make train calibrate evaluate` → `metrics.json` (48 puis 72 tests).

## Pas fait
- T15 (B) : squelette d'agent (boucle function calling, `resolve_stop`, `predict_trip`) — `src/transmobil/agent/` vide au 15/12.
- T26 : revues croisées — la PR #1 attend toujours une relecture de A.

## Obstacle
- QuantReg (statsmodels) atteint la limite de 500 itérations ; ajustement ~2 min.

## Décisions
- À prendre en binôme : garder UNE implémentation conforme (celle de B, PR #1, de préférence)
  et y brancher le pipeline et l'API de A.
- Modèle servi = QuantReg, choisi sur la pinball d'AOÛT (2,104 contre 2,105 pour LightGBM),
  jamais sur septembre, pour garder une évaluation honnête.
