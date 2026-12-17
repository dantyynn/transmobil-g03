# Revue de sprint S3 — Mondrian, ACI, outils, API (16–18 décembre 2026)

*Rédigée le 17/12. Une seule ligne reste à compléter le 18/12 : livraison de `predictions.csv`.*

## Fait
- T16 (B, PR #1) : CQR Mondrian mode × pointe × météo, regroupement sous 200 points ; pire segment
  0,877 (≥ 0,85).
- T17 (B, PR #1 ; branché par A) : ACI, 5 valeurs de γ sur le flux simulé octobre–décembre ;
  γ = 0,01 : couverture 0,900, minimum glissant 7 j 0,899 (≥ 0,88) ; CQR statique 0,840.
- Relecture du pont par B (PR #10, A) : correction +inf conservée (422 côté API au lieu d'un
  plafonnement silencieux) ; intervalle vide jamais remplacé par un point, toujours un échec pour
  l'ACI ; contrôle des longueurs et de l'ordre chronologique.
- T15/T19 (B) : boucle d'agent, registre des 7 outils avec validation Pydantic, garde-fou
  anti-chiffres, 38 tests (branche `feat/T04-T15-agent`).
- T20/T21 (A) : API FastAPI + SQLite, explications SHAP ; routes `/latest_departure` et
  `/conditions` ajoutées pour les outils de B ; pont `ApiBackend` (interface `Backend` de B →
  API), 7 tests. 147 tests, couverture 85 %.
- T22 (A, PR #9) : `predictions.csv` sans ACI possible → niveau ajusté sur la nouvelle ligne et
  ses 3 concurrentes (α = 0,02), repli α = 0,07 ; répétition sur le flux simulé : 0,905.
- *18/12 : `predictions.csv` produit sur `test_cache.csv` — à compléter.*

## Pas fait
- Écart de couverture entre segments < 3 points : 9,6 points (T16).
- T18 (B) : expérience des 100 tirages + loi Beta, comparaison MAPIE.
- Fournisseurs LLM réels (API et Ollama) : l'agent tourne avec un fournisseur scripté.

## Obstacles
- L'ACI global tient 90 % en compensant : BRT sur-couvert, bus et minibus sous 90 %.
- Le contrat de `latest_departure` n'a pas d'arrêt de départ : le pont prend le dernier arrêt de
  départ de la conversation, ou demande à l'usager.

## Décisions
- Une seule implémentation conforme (B), le pont côté A ne réimplémente rien.
- Test caché : niveau ajusté sur les lignes touchées plutôt que global (le global ne tient pas
  à la fois les cas avec et sans dérive).
