# Revue de sprint S4 — Intégration et rendu (19–21 décembre 2026)

*Rédigée le 17/12 : une grande partie de S4 a été faite en avance. À finaliser le 21/12.*

## Fait (en avance)
- T23 (A) : simulateur et 3 scénarios de stress ; rejeu octobre–décembre dans l'API (ACI 0,900,
  minimum glissant 0,889 contre 0,822 et 0,798 en statique).
- T24 (A) : Docker Compose (init, API, tableau de bord), sans GPU, vérifié.
- T25 (A) : tableau de bord — prédiction et explication, couverture glissante par groupe,
  alerte sous 85 %.
- T27 : rapport assemblé par `make rapport` ; chapitres A rédigés, 18 pages au 17/12.
- Intégration agent ↔ API : `ApiBackend` et routes des outils (A) ; fusion testée avec la
  branche de B : 165 tests verts.

## Reste à faire
- B : fournisseurs LLM (API + Ollama) et comparaison ; `tests/agent_scenarios.jsonl` (40
  scénarios dont 10 pièges) et leur évaluation ; route `/chat` et onglet chat ; chapitres 4 et 5
  du rapport, 7.5, 8.6, 10.2.
- A + B : relectures croisées et fusion des PR #2 à #10 ; vidéo de 5 min ; tag `v1.0` (après
  `predictions.csv`, tout commit postérieur au tag est ignoré).

## Obstacle
- Relectures croisées en retard : les PR de A sont empilées et attendent l'approbation de B.

## Décision
- Fin de l'intégration le 17/12 au soir ; 19–21/12 réservés à la soutenance.
