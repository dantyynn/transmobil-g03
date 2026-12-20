# 9. Journal des sprints

*Synthèse des revues de sprint de `docs/sprints/` (une demi-page par sprint : fait, pas fait,
obstacle, décision).*

## 9.1 Vue d'ensemble

| Sprint | Dates | Objectif de sortie (cahier des charges) | État |
|---|---|---|---|
| S0 Cadrage | 7–8 déc. | dépôt, CI verte, rôles déclarés, schémas d'outils | atteint le 11/12 (retard) |
| S1 Données et métriques | 9–11 déc. | 300 000 trajets, test anti-fuite, baselines | atteint le 15/12 (retard) |
| S2 Quantiles et CQR | 12–15 déc. | 3 modèles comparés, CQR 0,88–0,92, agent sur 3 scénarios | modèles et CQR atteints ; agent non |
| S3 Mondrian, ACI, API | 16–18 déc. | ACI tient la dérive, 7 outils et 5 routes testés, `predictions.csv` | ACI, API, 7 routes et pont vers l'agent atteints ; `predictions.csv` le 18/12 |
| S4 Intégration et rendu | 19–21 déc. | `docker compose up`, 40 scénarios, rapport, vidéo, tag `v1.0` | Docker, rejeu, tableau de bord, application web, 40 scénarios évalués (modèle local), rapport ; évaluation du modèle API en attente de clé |

## 9.2 S0 — Cadrage

- **Fait** : dépôt GitHub créé le 08/12 ; squelette, CI GitHub Actions (ruff + pytest), chargement
  des données et test anti-fuite (T01, B) ; contrats des 7 outils et schémas Pydantic testés
  (T04, B) ; rôles déclarés dans le `README.md`.
- **Pas fait** : tableau Kanban ; fiches de lecture (T02) et hypothèses sur les données (T03).
- **Obstacle** : la composition du binôme a changé après le tirage ; le squelette n'a été poussé
  que le 11/12.
- **Décision** : priorité au cœur technique ; fiches et hypothèses reportées à S4 (rédigées le
  15/12 : fiche CQR, `docs/hypotheses_donnees.md`).

## 9.3 S1 — Données et métriques

- **Fait** (A, le 13/12) : analyse exploratoire et six graphiques (T06) ; variables et découpage
  temporel imposé, test anti-fuite sur `arrival_ts` (T07) ; baseline naïve (T08) ; module de
  métriques avec 10 tests calculés à la main (T09).
- **Pas fait** : validation de schéma pandera (T05) ; le simulateur (299 215 trajets sur 2025) n'a
  été livré que le 15/12.
- **Obstacle** : valeurs manquantes de `traffic_index` non aléatoires (4 % par temps sec, 36 % sous
  forte pluie).
- **Décisions** : indicateur `traffic_missing` plutôt qu'une imputation ; modéliser log(durée).

## 9.4 S2 — Modèles quantiles et CQR

- **Fait** : QuantReg, LightGBM (30 essais Optuna en validation temporelle interne) et QRF, pinball
  2,186 / 2,196 / 2,263 ; croisement LightGBM 3,0 % → 0 % (T10 à T13, A). CQR, Mondrian et ACI
  codés par B (T14, PR #1). Pipeline reproductible jusqu'à `metrics.json`.
- **Pas fait** : squelette de l'agent (T15, B) ; revue croisée de la PR #1 (T26).
- **Obstacle** : deux implémentations conformes existaient en parallèle (A et B).
- **Décisions** : garder **une seule** implémentation, celle de B, et y brancher le pipeline et
  l'API de A ; modèle servi choisi sur la pinball d'**août** (QuantReg), jamais sur septembre.

## 9.5 S3 — Mondrian, ACI, outils, API

- **Fait** : CQR Mondrian, pire segment 0,877 (T16) ; ACI, cinq valeurs de γ, γ = 0,01 retenu,
  minimum glissant 0,899 (T17) ; API FastAPI, base SQLite, tests sur toutes les routes, p95 de
  `/predict` 32 ms (T20) ; explications SHAP (T21) ; script de prédiction testé à blanc (T22).
- **Pas fait** : écart entre segments < 3 points (9,6) ; expérience des 100 tirages et MAPIE (T18,
  B) ; cinq outils de l'agent (T19, B) ; `predictions.csv` (attend `test_cache.csv`).
- **Obstacles** : l'ACI global compense entre segments ; la ligne L16 est inconnue de l'API.
- **Décision** : règle de choix de γ révisée après le rejeu (γ = 0,001 trop lent avec huit fois
  moins de retours par jour, chapitre 7).
- **Décision (16/12, après relecture de B)** : sans ACI possible sur le test, niveau ajusté sur
  la nouvelle ligne et ses concurrentes ($\alpha_d = 0{,}02$), repli $\alpha = 0{,}07$ ; 0,905 en
  répétition sur le flux simulé (section 8.4). Il ne reste qu'à lancer le script le 18/12.
- **Fait (16–17/12)** : relecture du pont par B, corrigée (correction infinie conservée,
  intervalle vide toujours un échec, ordre chronologique contrôlé) ; boucle d'agent, registre des
  7 outils et garde-fou anti-chiffres (B, 38 tests) ; routes `/latest_departure` et `/conditions`
  et pont `ApiBackend` entre l'agent et l'API (A). 147 tests, couverture 85 %.
- **Fait (18/12)** : `predictions.csv` produit sur `test_cache.csv` (76 129 trajets). Aucune
  ligne nouvelle ni dérive visible dans les variables : repli $\alpha = 0{,}07$ partout appliqué
  (section 8.4).

## 9.6 S4 — Intégration et rendu

- **Fait en avance (A)** : simulateur et scénarios de stress, rejeu octobre–décembre dans l'API,
  Docker Compose (init, API, tableau de bord), tableau de bord (prédiction, couverture, alerte).
- **Fait (19–20/12)** : fournisseurs LLM (Claude et Ollama), 40 scénarios et leur évaluation, route
  `/chat` et onglet chat, fiche ACI (partie B reprise par A, section 10) ; application web servie
  par l'API et bonus des intervalles multi-segments (section 4.8) ; corrections de l'agent après
  des essais réels avec le modèle local (section 8.6).
- **Obstacle** : le modèle local Qwen 2.5 3B, sur processeur, est lent (10 à 15 s par appel) et
  choisit mal ses outils ; l'évaluation avec Claude dépend d'une clé d'API de B.
- **Reste (A + B)** : évaluation avec Claude, relectures et fusion des PR dans `main`, vidéo,
  tag `v1.0`.

## 9.7 Bilan de l'organisation

- **Démarrage tardif**, dû au changement de binôme : S0 et S1 ont fini avec 3 à 4 jours de
  retard, rattrapés en S2 et S3 grâce au pipeline reproductible (`make all`).
- **Travail de A mené d'abord hors du dépôt**, puis intégré par pull requests empilées : la
  relecture croisée en a souffert, car des PR longues sont plus difficiles à relire.
- **Deux implémentations conformes** (celle de A pour le service, celle de B en référence) : utiles
  comme recoupement, puisqu'elles donnent les mêmes chiffres split et CQR, mais coûteuses en temps.
- **Partie B reprise par A** le 19/12 faute de temps, en accord avec B (section 10) ; B relit et
  doit pouvoir expliquer ce travail à l'oral.
- **Leçon principale** : tester l'agent tôt avec le vrai modèle. Les échecs du modèle local
  (section 8.6) ne sont apparus qu'aux essais réels du 20/12, alors que les tests avec un faux
  fournisseur passaient tous.
