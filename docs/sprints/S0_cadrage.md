# Revue de sprint S0 — Cadrage (7–8 décembre 2026)

*Rédigée a posteriori le 15/12 d'après l'historique Git. Parties de Gueram (B) à confirmer par lui.*

## Fait
- Dépôt GitHub `transmobil-g03` créé le 08/12.
- T01 (B, 11/12) : squelette du dépôt, CI GitHub Actions (ruff + pytest), chargement des données,
  test anti-fuite.
- T04 (B, 11/12) : contrats des 7 outils (`docs/tool_contracts.md`) et schémas Pydantic
  (`src/schemas/tools.py`, testés par `tests/test_tool_schemas.py`).
- Rôles déclarés dans le `README.md` : A = Danty Thiane NDOUR (modélisation et service),
  B = Mouhamadou Gueram DIAGNE (calibration et agent).

## Pas fait
- Tableau Kanban (T01).
- T02 : fiches de lecture CQR (A) et ACI (B) absentes de `docs/`.
- T03 (A) : hypothèses écrites sur le processus générateur — en partie couvertes par
  `notebooks/fit_simulator.py` et `config/simulator.yaml`, fiche à rédiger.

## Obstacle
- Changement de composition du binôme après le tirage ; squelette poussé le 11/12 seulement.
- Le travail de A (à partir du 13/12) a été mené hors du dépôt, dans un dossier local : il doit
  être intégré par pull requests.

## Décision
- Priorité au cœur technique pour rattraper le planning ; fiches de lecture et hypothèses
  reportées à S4 avec le rapport.
