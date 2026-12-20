# 6. Service et supervision

*Rédaction : étudiant A (sauf l'agent, chapitre 5).*

## 6.1 Architecture

Le système sépare un **pipeline hors ligne** (entraînement, calibration, évaluation) d'un **service
en ligne**. L'agent LLM et le tableau de bord n'accèdent jamais aux modèles directement : ils
passent par l'API, qui lit et écrit les prédictions et les retours en base, et chaque durée réelle
remontée met à jour l'ACI.

```
 data/raw ──► features ──► 3 modèles quantiles ──► calibration conforme ──► models/*.joblib
 (parquet)   découpage      QuantReg, LightGBM,     split, CQR, Mondrian       metrics.json
             temporel       QRF, tri des quantiles  (code de B)
                                                          │
 Usager ◄──► tableau de bord ◄──► agent LLM ◄──► API FastAPI ◄──► SQLite
             Streamlit            7 outils       ACI en ligne     prédictions, retours, état ACI
```

## 6.2 Pipeline reproductible

`make train calibrate evaluate` (sans `make` : `python -m transmobil.pipeline all`) :

1. **train** : ajuste QuantReg, LightGBM (paramètres Optuna) et la QRF sur janvier–juillet, plus
   la baseline ; enregistre `models/quantile_models.joblib`.
2. **calibrate** : prédit août, trie les quantiles, ajuste pour chaque modèle le split conformal,
   la CQR et la CQR Mondrian (fonctions de B) ; choisit le modèle servi sur la pinball d'août.
3. **evaluate** : calcule toutes les métriques sur septembre ; rejoue l'ACI sur le flux simulé
   octobre–décembre pour 5 valeurs de γ et retient γ par une règle fixée (section 4) ; lance les
   tests ; écrit `metrics.json` au schéma imposé et le détail dans `docs/metrics_details.json`.

Le pont entre les modèles (tableaux numpy) et le code conforme de B (séquences Python, objets
immuables) est `src/transmobil/intervals.py`. Il ne réimplémente rien : le split conformal y est
obtenu en appliquant la CQR de B à l'intervalle dégénéré $[\hat q_{0{,}5}, \hat q_{0{,}5}]$, dont le
score $\max(\hat q_{0{,}5} - y,\, y - \hat q_{0{,}5})$ vaut exactement $|y - \hat q_{0{,}5}|$.

**Recoupement.** Avant l'intégration, A disposait d'une implémentation indépendante de la CQR.
Sur septembre, les deux implémentations donnent les mêmes couvertures, largeurs et scores de
Winkler à la quatrième décimale près.

**Prédictions du test caché (T22).** `make predict` lit `test_cache.csv`, prédit avec le modèle
servi, applique une CQR Mondrian **recalibrée sur août et septembre** (deux fois plus de points,
plus récents ; la méthode étant figée, septembre n'a plus à servir de validation) et vérifie le
format avant d'écrire `predictions.csv` (colonnes imposées, aucune valeur manquante,
$q_{0{,}05} \le q_{0{,}5} \le q_{0{,}95}$, $0 \le \text{lower} \le \text{upper}$). Répétition à blanc
sur septembre sans sa cible : couverture 0,897, largeur 28,2 min, en 4 secondes.

## 6.3 API FastAPI (EF4.1)

| Route | Rôle | Outil de l'agent |
|---|---|---|
| `GET /health` | état, modèle servi, γ, $\alpha_t$, nombre de retours | |
| `GET /stops` | liste des arrêts | `resolve_stop` |
| `POST /predict` | intervalle conforme d'un trajet (origine, destination, départ, confiance) | `predict_trip` |
| `POST /routes` | 1 à 3 lignes directes classées par borne haute | `compare_routes` |
| `POST /latest_departure` | départ au plus tard pour un risque de retard accepté | `latest_departure` |
| `GET /conditions` | météo, événement, indice de trafic médian | `get_conditions` |
| `GET /explain/{id}` | 5 facteurs principaux de $\hat q_{0{,}5}$ | `explain_prediction` |
| `POST /feedback` | durée réelle → mise à jour de l'ACI | `report_feedback` |
| `GET /coverage` | couverture observée, glissante, par segment, alertes | |
| `POST /chat` | dialogue avec l'agent (B) | |
| `GET /network` | arrêts (coordonnées) et lignes (mode, longueur, séquence) | |
| `POST /journeys` | trajets directs et avec une correspondance (bonus, section 4.8) | |
| `POST /profile` | borne haute du meilleur trajet direct de 5 h à 22 h, toutes les 30 min | |
| `GET /aci_history` | $\alpha_t$ et couverture par jour | |
| `GET /app` | application web (fichiers statiques), `/` y redirige | |

**Validation.** Toutes les entrées passent par des schémas Pydantic : identifiants d'arrêt et de
ligne par expression régulière, niveau de confiance entre 0,50 et 0,99, météo et événement par
énumération, indice de trafic dans [0, 1], durée réelle dans ]0, 600]. Une entrée invalide renvoie
422, un arrêt inconnu 404, un second retour pour la même prédiction 409.

**Reconstruction du trajet.** À partir de deux arrêts et d'une heure, l'API retrouve les lignes
directes (les deux arrêts dans la même séquence), le nombre d'inter-arrêts (écart de position),
la distance (observée pour ce tronçon, sinon longueur moyenne d'un inter-arrêt de la ligne ×
écart), la météo et l'événement du calendrier ; l'ancienneté du chauffeur et l'âge du véhicule,
inconnus au moment de la question, prennent la médiane d'entraînement.

**Niveau de confiance.** À 90 % (niveau de calibration), la correction CQR suit le niveau
$\alpha_t$ de l'ACI. À un autre niveau $c$, la correction est le score d'août de rang
$\lceil (n+1)\,c \rceil$ : la garantie de la CQR vaut pour tout $\alpha$.

**Conventions conformes.** Si ce rang dépasse $n$, la correction est $+\infty$, comme dans la
calibration de B : l'API répond alors 422 plutôt que de plafonner l'intervalle en silence (cas
impossible ici, il faudrait $\alpha < 1/(n+1) \approx 4 \cdot 10^{-5}$). Un intervalle **vide**
(correction négative plus grande que la demi-largeur) est marqué `empty_interval` : il est affiché
comme le point milieu, mais compte toujours comme un échec pour l'ACI et la couverture, même si la
durée réelle tombe sur ce point (les durées sont arrondies au dixième de minute). Ces deux règles
viennent de la relecture du pont par B.

**Départ au plus tard.** Pour un risque de retard $r$ accepté, la durée retenue est la borne haute
de l'intervalle conforme au niveau $1 - 2r$ : le risque de la dépasser vaut environ $r$, et au plus
$2r$ (la garantie porte sur l'intervalle bilatéral). Comme la durée dépend de l'heure de départ,
inconnue, l'API cherche le point fixe $d = a - \hat u(d)$ ($a$ : arrivée souhaitée, $\hat u$ :
borne haute) sur chaque ligne directe, et garde le départ le plus tardif.

**Pont vers l'agent.** L'agent de B appelle ses outils à travers une interface `Backend` ; la
classe `ApiBackend` (A) l'implémente en appelant ces routes. L'agent n'a donc accès à aucun chiffre
qui ne vienne de l'API ; une erreur HTTP lui est renvoyée comme erreur d'outil, pour qu'il se
corrige ou interroge l'usager. Pour `latest_departure`, l'arrêt de départ est un argument
facultatif (ajouté pendant l'évaluation de l'agent) ; s'il manque, le pont prend le dernier arrêt de
départ de la conversation, sinon l'agent le reprend dans la question (section 8.6). Les durées
transmises à l'agent sont arrondies à la minute, **borne basse vers le bas et borne haute vers le
haut** : l'intervalle annoncé contient l'intervalle calculé, la garantie est conservée.

**Performances** (CPU portable, 200 requêtes) : `/predict` p50 11 ms, **p95 32 ms** (cible
< 200 ms) ; `/explain` p95 23 ms (cible < 300 ms).

## 6.4 Explications (T21)

`explain_prediction` renvoie les cinq variables qui pèsent le plus sur $\hat q_{0{,}5}$, en valeurs
SHAP. Pour le modèle servi, linéaire sur log(durée), la valeur SHAP de la colonne $j$ est **exacte** :

$$\phi_j(x) = \beta_j\,\big(x_j - \mathbb{E}[X_j]\big),$$

l'espérance étant prise sur 20 000 trajets d'entraînement. Les colonnes issues d'une même variable
(les 21 splines et interactions de l'heure, les 14 indicatrices de ligne…) sont additionnées. Les
contributions étant en log, $e^{\phi} - 1$ se lit comme un effet en pourcentage par rapport à un
trajet moyen (« forte pluie : +20 % »). Un test vérifie l'additivité : la somme des contributions
égale l'écart entre la prédiction et celle du trajet moyen. Pour LightGBM, nous utilisons le
TreeSHAP natif (`pred_contrib=True`).

## 6.5 Stockage (EF4.2)

SQLite (`data/transmobil.db`), trois tables :

```sql
CREATE TABLE predictions (
    prediction_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
    origin_stop TEXT NOT NULL, dest_stop TEXT NOT NULL, line_id TEXT NOT NULL,
    mode TEXT NOT NULL, departure_ts TEXT NOT NULL, weather TEXT NOT NULL,
    event TEXT NOT NULL, traffic_index REAL, confidence REAL NOT NULL,
    q05 REAL NOT NULL, q50 REAL NOT NULL, q95 REAL NOT NULL,
    lower REAL NOT NULL, upper REAL NOT NULL,
    empty_interval INTEGER NOT NULL,  -- intervalle vide : toujours un échec
    method TEXT NOT NULL,      -- 'cqr+aci' à 90 %, 'cqr' à un autre niveau
    alpha_t REAL NOT NULL,     -- niveau ACI au moment de la prédiction
    segment TEXT NOT NULL      -- mode|pointe|météo
);
CREATE TABLE feedback (
    feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
    prediction_id TEXT NOT NULL REFERENCES predictions(prediction_id),
    actual_duration REAL NOT NULL, covered INTEGER NOT NULL,
    alpha_t_after REAL NOT NULL, received_at TEXT NOT NULL
);
CREATE TABLE aci_state (id INTEGER PRIMARY KEY CHECK (id = 1),
                        alpha_t REAL NOT NULL, n_updates INTEGER NOT NULL);
```

Chaque prédiction est tracée avec son identifiant, que l'agent doit citer dans ses réponses
(exigence de traçabilité). L'état de l'ACI est restauré au redémarrage du service.

## 6.6 Tableau de bord (EF4.3)

Streamlit (`dashboard/app.py`), qui n'appelle que l'API :

- **Prédire un trajet** : formulaire (arrêts par nom, jour, heure, niveau de confiance, conditions
  facultatives), promesse affichée en clair (« Entre 4 et 11 min »), intervalle tracé sur un axe en
  minutes, cinq facteurs SHAP, lignes alternatives, envoi de la durée réelle.
- **Couverture** : couverture sur 7 jours, depuis le début, $\alpha_t$, nombre de retours ;
  **alerte** dès qu'un segment d'au moins 30 retours passe sous 85 % ; couverture glissante par
  mode, par heure (pointe/creuse), par météo ou tableau des 18 segments.
- **Assistant** : onglet de dialogue (partie B), branché sur `/chat`.

Les couleurs des séries suivent une palette catégorielle validée (contraste, séparation pour les
daltoniens) ; chaque courbe porte une étiquette directe et une vue tableau est disponible.

**Application web (au-delà du cahier des charges).** Le tableau Streamlit répond à EF4.3 ; pour
l'usager, l'API sert aussi une application web (`web/`, HTML, CSS et JavaScript sans framework),
à l'adresse `/app` du même service, sans compte ni identifiant. Elle n'utilise que les routes de
l'API et ne stocke rien hors de la base :

- **Itinéraire** : choix des arrêts avec suggestions, « partir à » ou « arriver avant », fiabilité
  80, 90 ou 95 %, conditions ; cartes des trajets classés par borne haute, frise de l'arrivée
  (au plus tôt, probable, au plus tard), étapes, cinq facteurs SHAP, courbe « à quelle heure
  partir ? » (`/profile`) et envoi de la durée réelle ; trajets avec correspondance (bonus) ;
- **Assistant** : dialogue avec l'agent, outils appelés et `prediction_id` cités sous chaque réponse ;
- **Réseau** : carte des 15 lignes et des 120 arrêts, correspondances par arrêt ;
- **Supervision** : fenêtres de 1 à 30 jours, couverture par mode, pointe ou météo, alerte sous
  85 %, carte de chaleur des 18 segments, évolution de $\alpha_t$ (`/aci_history`) ;
- **Comment ça marche** : explication de l'intervalle, de la CQR, de Bonferroni et de l'ACI.

La carte utilise Leaflet et les tuiles OpenStreetMap (justification en 11.3). Thèmes sombre et
clair, écran d'ouverture, mise en page adaptée au mobile.

## 6.7 Rejeu et Docker

**Rejeu (EF4.4).** `make replay` injecte le flux simulé d'octobre à décembre dans l'API, jour par
jour : 100 trajets tirés par jour, `/predict` puis `/feedback` avec la vraie durée, `/coverage` en
fin de journée. Pour les mêmes trajets, il calcule l'intervalle CQR **statique**, jamais mis à jour.
Résultats au chapitre 7 et figure `docs/figures/replay_aci.png`.

**Docker (T24).** `docker compose up` lance trois services : `init` (génère le flux simulé et
entraîne les modèles s'ils manquent, environ 5 minutes la première fois), `api` (port 8000, avec
contrôle de santé) puis `dashboard` (port 8501). Les versions des bibliothèques sont figées dans
`requirements.txt` pour que les modèles enregistrés se rechargent à l'identique ; aucune GPU
requise. Vérifié en local : les prédictions servies dans le conteneur sont identiques à celles de
la machine hôte.

## 6.8 Qualité

- Tests unitaires sur données factices (aucune donnée réelle requise en CI) : métriques calculées
  à la main, anti-fuite, découpage, modèles, croisement, pont conforme, pipeline de bout en bout,
  toutes les routes de l'API (httpx), pont vers l'agent, simulateur, rejeu : 147 tests,
  couverture de code 85 %.
- CI GitHub Actions (Python 3.12) : `ruff check`, `ruff format --check`, `pytest`.
- Toute modification passe par une pull request relue par l'autre membre du binôme.
