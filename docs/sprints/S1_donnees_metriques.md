# Revue de sprint S1 — Données et métriques (9–11 décembre 2026)

*Rédigée a posteriori le 15/12. Travail de A réalisé en retard (13/12), hors du dépôt.*

## Fait
- T06 (A) : analyse exploratoire `notebooks/eda.py`, 6 graphiques (`docs/figures/eda_6_graphiques.png`) :
  variance par heure et par mode, queue droite, valeurs manquantes de `traffic_index`.
- T07 (A) : pipeline de features et découpage temporel imposé (janv.–juil. / août / sept.),
  test anti-fuite `tests/test_no_leak.py` qui échoue si `arrival_ts` est utilisé.
- T08 (prévu B, réalisé par A — répartition à confirmer) : baseline EF1.1 (moyenne ligne × heure, ± 1,645 σ) : couverture 0,936, largeur 79,6 min
  en septembre — trop large car σ global.
- T09 (prévu B, réalisé par A — répartition à confirmer) : module de métriques (couverture, largeur, Winkler, pinball, couverture par segment,
  couverture glissante), 10 tests unitaires calculés à la main.

## Pas fait
- T05 (A) : validation de schéma pandera non faite. Le simulateur et les 3 scénarios de stress
  (pluie extrême, grève, sans dérive) ont été livrés plus tard, le 15/12 (voir S3).
- « 300 000 trajets générés » : atteint le 15/12 (299 215 trajets simulés sur 2025).

## Obstacle
- Valeurs manquantes de `traffic_index` non aléatoires : 4 % par temps sec, 15 % sous pluie légère,
  36 % sous forte pluie.

## Décision
- Pas d'imputation aveugle : indicateur `traffic_missing` ajouté comme variable explicative.
- Modéliser log(durée) : effets multiplicatifs, queue droite atténuée.
