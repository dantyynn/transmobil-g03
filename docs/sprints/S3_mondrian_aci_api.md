# Revue de sprint S3 — Mondrian, ACI, outils, API (16–18 décembre 2026)

*BROUILLON au 15/12 : une partie de S3 (et de S4) a été faite en avance. À finaliser le 18/12.*

## Fait
- T16 (B, PR #1 ; chiffres issus de l'implémentation A) : CQR Mondrian (mode × pointe × météo, regroupement < 200 points) : pire segment 0,877 (≥ 0,85).
- T17 (B) : ACI (code de B, branché par A), 5 valeurs de γ testées sur le flux simulé
  octobre–décembre (avec dérive) : γ = 0,01, couverture 0,900, minimum glissant 7 j 0,899
  (critère ≥ 0,88 ✓) ; la CQR statique tombe à 0,840 (minimum 0,828).
- T20 (A) : API FastAPI (`/predict`, `/routes`, `/explain`, `/feedback`, `/coverage`, `/chat`,
  `/health`, `/stops`) + SQLite ; tests httpx sur toutes les routes ; p95 de `/predict` = 32 ms.
- T21 (A) : `explain_prediction` : 5 facteurs SHAP (exacts pour le modèle linéaire), p95 23 ms.
- T22 (A) : script `make predict` prêt et testé à blanc (septembre : couverture 0,897).
- En avance sur S4 (A) : simulateur, rejeu (ACI 0,900, minimum glissant 0,889, contre 0,822 et
  0,798 en statique), Docker Compose
  (vérifié : `docker compose up` démarre init, API et tableau de bord), tableau de bord (T25, partie A).

## Pas fait
- T16 : critère « écart de couverture entre segments < 3 points » NON atteint : 8,7 points
  (0,877 à 0,964).
- T18 (B) : expérience 100 tirages + loi Beta, comparaison MAPIE.
- T19 (B) : 5 outils restants de l'agent ; `/chat` renvoie 501.
- T22 : `predictions.csv` attend `test_cache.csv` (18/12).

## Obstacles
- L'ACI global tient 90 % en moyenne en compensant : BRT sur-couvert (~96 %), bus et minibus
  autour de 88 %, parfois sous 85 %.
- La nouvelle ligne L16 est inconnue de l'API : 812 trajets ignorés au rejeu.

- Intégration (15/12) : une seule implémentation conforme, celle de B (PR #1) ; le pipeline et
  l'API de A l'utilisent via `src/transmobil/intervals.py` ; mêmes chiffres split/CQR que la
  version indépendante de A (recoupement).
- Règle de choix de γ révisée : γ = 0,001 (plus petit Winkler) était trop lent pour l'API
  (rejeu : minimum glissant 0,848) ; Winkler à 1 % près puis meilleure couverture glissante.

## Décisions (à valider en binôme)
- ACI par mode (ou par segment Mondrian) pour réduire l'écart entre segments.
- Le 18/12 : recalibration Mondrian sur août + septembre pour `predictions.csv`.
