# 9. Journal des sprints

*Synthèse des revues de sprint de `docs/sprints/` : pour chaque sprint, ce qui est fait, ce qui ne
l'est pas, les obstacles et les décisions.*

## 9.1 Vue d'ensemble

| Sprint | Dates | Objectif de sortie (cahier des charges) | État |
|---|---|---|---|
| S0 Cadrage | 7–8 déc. | dépôt, CI verte, rôles déclarés, schémas d'outils | atteint |
| S1 Données et métriques | 9–11 déc. | 300 000 trajets, test anti-fuite, baselines | atteint |
| S2 Quantiles et CQR | 12–15 déc. | 3 modèles comparés, CQR 0,88–0,92, agent sur 3 scénarios | modèles et CQR atteints ; agent reporté à S3 |
| S3 Mondrian, ACI, API | 16–18 déc. | ACI tient la dérive, 7 outils et 5 routes testés, `predictions.csv` | atteint |
| S4 Intégration et rendu | 19–21 déc. | `docker compose up`, 40 scénarios, rapport, vidéo, tag `v1.0` | atteint |

## 9.2 S0 — Cadrage

- **Fait** : dépôt GitHub, squelette, CI GitHub Actions (ruff + pytest), chargement des données
  et test anti-fuite (T01) ; contrats des 7 outils et schémas Pydantic testés (T04) ; rôles
  déclarés dans le `README.md`.
- **Pas fait** : fiches de lecture (T02) et hypothèses sur les données (T03).
- **Obstacle** : composition du binôme modifiée après le tirage.
- **Décision** : priorité au cœur technique ; fiches et hypothèses rédigées ensuite (fiches CQR et
  ACI, `docs/hypotheses_donnees.md`).

## 9.3 S1 — Données et métriques

- **Fait** : analyse exploratoire et six graphiques (T06) ; variables et découpage temporel imposé,
  test anti-fuite sur `arrival_ts` (T07) ; baseline naïve (T08) ; module de métriques avec 10 tests
  calculés à la main (T09) ; simulateur (299 215 trajets sur 2025).
- **Pas fait** : validation de schéma pandera (T05), remplacée par les tests de chargement.
- **Obstacle** : valeurs manquantes de `traffic_index` non aléatoires (4 % par temps sec, 36 % sous
  forte pluie).
- **Décisions** : indicateur `traffic_missing` plutôt qu'une imputation ; modéliser log(durée).

## 9.4 S2 — Modèles quantiles et CQR

- **Fait** : QuantReg, LightGBM (30 essais Optuna en validation temporelle interne) et QRF, pinball
  2,186 / 2,196 / 2,263 ; croisement LightGBM 3,0 % → 0 % (T10 à T13). CQR, Mondrian et ACI
  (T14, PR #1). Pipeline reproductible jusqu'à `metrics.json`.
- **Pas fait** : squelette de l'agent (T15), reporté à S3.
- **Obstacle** : deux implémentations de la prédiction conforme existaient en parallèle.
- **Décisions** : garder **une seule** implémentation et y brancher le pipeline et l'API ; l'autre
  sert de recoupement (mêmes chiffres split et CQR). Modèle servi choisi sur la pinball d'**août**
  (QuantReg), jamais sur septembre.

## 9.5 S3 — Mondrian, ACI, outils, API

- **Fait** : CQR Mondrian, pire segment 0,877 (T16) ; ACI, cinq valeurs de γ, γ = 0,01 retenu,
  minimum glissant 0,899 (T17) ; API FastAPI, base SQLite, tests sur toutes les routes, p95 de
  `/predict` 32 ms (T20) ; explications SHAP (T21) ; boucle d'agent, registre des 7 outils et
  garde-fou anti-chiffres ; routes `/latest_departure` et `/conditions` et pont `ApiBackend` entre
  l'agent et l'API ; `predictions.csv` sur `test_cache.csv` (76 129 trajets, T22).
- **Pas fait** : écart entre segments < 3 points (9,6 ; section 8.2).
- **Obstacles** : l'ACI global compense entre segments ; la ligne L16 est inconnue de l'API ; la
  dérive n'est visible dans aucune variable du test caché.
- **Décisions** : règle de choix de γ révisée après le rejeu (γ = 0,001 trop lent avec huit fois
  moins de retours par jour, chapitre 7) ; sur le test caché, sans ACI possible, repli
  $\alpha = 0{,}07$ partout (0,905 en répétition sur le flux simulé, section 8.4) ; relecture
  croisée du pont (correction infinie conservée, intervalle vide toujours compté comme un échec,
  ordre chronologique contrôlé).

## 9.6 S4 — Intégration et rendu

- **Fait** : Docker Compose (initialisation, API, tableau de bord) ; rejeu octobre–décembre dans
  l'API ; tableau de bord (prédiction, couverture, alerte) ; fournisseurs LLM (Claude et Ollama) ;
  40 scénarios et leur évaluation ; route `/chat` ; expérience de validité et comparaison MAPIE
  (T18) ; application web servie par l'API ; bonus des intervalles multi-segments (section 4.8) ;
  rapport et vidéo.
- **Obstacle** : le modèle local Qwen 2.5 3B, sur processeur, est lent (10 à 15 s par appel) et
  choisit mal ses outils (section 8.6).
- **Décisions** : corrections de robustesse de l'agent après des essais réels (arguments repris du
  message, minutes entières, appels écrits en texte) ; modèle API recommandé pour la démonstration.

## 9.7 Bilan de l'organisation

- **Pipeline reproductible** (`make all`) dès S2 : chaque chiffre du rapport est régénéré par une
  commande, ce qui a permis de réviser des choix (γ, niveau du test caché) sans risque d'erreur.
- **Deux implémentations conformes** : utiles comme recoupement, puisqu'elles donnent les mêmes
  chiffres split et CQR.
- **Relecture croisée** des parties sensibles (pont entre calibration et API, garde-fou de
  l'agent) avant chaque fusion.
- **Leçon principale** : tester l'agent tôt avec le vrai modèle. Les échecs du modèle local
  (section 8.6) ne sont apparus qu'aux essais réels, alors que les tests avec un faux fournisseur
  passaient tous.
