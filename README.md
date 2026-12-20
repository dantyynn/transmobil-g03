# transmobil-g03

Prédiction d'intervalles à 90 % (régression quantile + prédiction conforme) de la durée des
trajets TransMobil SA, avec agent LLM à function calling.

## Rôles
- Étudiant A (modélisation et service) : Danty Thiane NDOUR
- Étudiant B (calibration et agent) : Mouhamadou Gueram DIAGNE

Composition modifiée par rapport au tirage du 7 décembre (binôme initial : Badarou ROFFICK).

## Installation
```
python -m venv .venv && source .venv/bin/activate     # Windows : .venv\Scripts\activate
pip install -e ".[dev]"                               # ou : pip install -r requirements.txt (versions figées)
```
Placer les fichiers de données fournis dans `data/raw/` (non versionnés). Copier `.env.example` en
`.env` (ignoré par Git) pour les clés de l'agent : aucune clé n'est versionnée.

## Organisation du code
| Dossier | Contenu | Responsable |
| --- | --- | --- |
| `src/transmobil/data/` | chargement, features, découpage temporel, segments, simulateur | A |
| `src/transmobil/quantile/` | baseline, QuantReg, LightGBM, QRF, croisement, SHAP | A |
| `src/transmobil/metrics/` | couverture, largeur, Winkler, pinball, couverture glissante | A |
| `src/transmobil/conformal/` | CQR, Mondrian, ACI (implémentation maison) | B |
| `src/transmobil/intervals.py` | pont modèles quantiles <-> calibration conforme (split, CQR, Mondrian, ACI) | A |
| `src/transmobil/pipeline.py`, `predict_test.py`, `replay.py` | pipeline hors ligne, `predictions.csv`, rejeu | A |
| `src/transmobil/api/`, `dashboard/`, `docker/` | service FastAPI + SQLite, tableau de bord, conteneurs | A (onglet chat : B) |
| `src/transmobil/agent/`, `docs/tool_contracts.md` | schémas des 7 outils, registre, boucle d'agent, garde-fou anti-chiffres | B |
| `docs/rapport/` | rapport technique, un fichier par chapitre (`make rapport` -> `docs/rapport.pdf`) | A + B |

## Commandes
- `make data` : taille des jeux entraînement / calibration / validation
- `make simulate` : simulateur -> `data/sim/trips_2025.parquet` (~300 000 trajets, dérive BRT dès octobre)
- `make train calibrate evaluate` : pipeline complet -> `metrics.json` (+ `docs/metrics_details.json`)
  (sans make : `python -m transmobil.pipeline all`, avec `PYTHONPATH=src`)
- `make predict` : `data/raw/test_cache.csv` -> `predictions.csv` (format vérifié avant écriture) ;
  voir « Prédictions du test caché » ci-dessous
- `make serve` : API FastAPI sur http://localhost:8000 (documentation interactive : `/docs`)
- `make dashboard` : tableau de bord Streamlit (http://localhost:8501) — prédiction + explication,
  couverture glissante par mode / heure / météo / segment, alerte < 85 %, onglet assistant
- `make replay` : rejoue octobre-décembre dans l'API jour par jour -> `docs/figures/replay_aci.png`
- `make test` / `make cov` : tests unitaires / couverture de code
- `make lint` : ruff
- `make rapport` : assemble `docs/rapport/*.md` en `docs/rapport.pdf` (pandoc via `pypandoc_binary`,
  puis Edge ou Chrome sans interface)

## API (EF4.1)
| Route | Rôle |
| --- | --- |
| `GET /health` | état du service, modèle principal, gamma et alpha_t de l'ACI |
| `POST /predict` | intervalle conforme pour un trajet (origine, destination, départ, confiance) |
| `POST /routes` | 1 à 3 lignes directes classées par borne haute (outil `compare_routes`) |
| `POST /latest_departure` | départ au plus tard pour arriver à l'heure avec un risque accepté (outil `latest_departure`) |
| `GET /conditions` | météo, événement (calendrier) et indice de trafic médian (outil `get_conditions`) |
| `GET /stops` | arrêts du réseau (outil `resolve_stop`) |
| `GET /explain/{prediction_id}` | 5 facteurs principaux de q50 (SHAP exact du modèle linéaire) |
| `POST /feedback` | durée réelle d'une prédiction -> mise à jour de l'ACI |
| `GET /coverage` | couverture observée, fenêtre glissante par segment, alertes < 85 % |
| `POST /chat` | agent LLM (`transmobil.agent.chat(message, session_id)`, étudiant B) |

Conventions conformes : un intervalle vide est signalé par `empty_interval: true` (affiché comme
le point milieu, toujours compté comme un échec par l'ACI et `/coverage`) ; un niveau qui
exigerait une correction infinie renvoie 422 au lieu d'un intervalle plafonné.

L'agent n'accède au service que par `transmobil.api.agent_backend.ApiBackend`, qui implémente
l'interface `Backend` de l'agent en appelant ces routes.

Les prédictions et retours sont stockés dans SQLite (`data/transmobil.db`, schéma dans
`src/transmobil/api/db.py`).

## Prédictions du test caché
Le test n'a pas de durées réelles : l'ACI ne peut pas s'y adapter. `predict_test.py` applique une
CQR Mondrian calibrée sur août + septembre et ajuste le niveau sans cible : la ligne absente de
`lines.csv` (nouvelle ligne) et ses 3 concurrentes (arrêts partagés) reçoivent alpha = 0,02, les
autres 0,10 ; s'il n'y a pas de ligne nouvelle, alpha = 0,07 partout. Sur le flux simulé
octobre-décembre : 0,905 de couverture avec dérive, 0,890 sans (`notebooks/derive_test_cache.py`).

## Lancement complet avec Docker
```
docker compose up --build
```
Le service `init` génère le flux simulé et entraîne les modèles s'ils manquent (~5 min la première
fois, rien ensuite), puis l'API démarre sur http://localhost:8000 et le tableau de bord sur
http://localhost:8501. Les données fournies doivent être dans `data/raw/`. Aucune GPU requise.

## Simulateur (`config/simulator.yaml`, `src/transmobil/data/simulator.py`)
Paramètres estimés sur janvier-septembre (`notebooks/fit_simulator.py`) : effets de ligne, distance,
trafic, météo ; bruit hétéroscédastique (mode x pointe x météo) ; 1,5 % de pannes (x2 à x4) ;
indice de trafic manquant surtout sous la pluie. Dérive à partir du 1er octobre : nouvelle ligne
BRT L16, les 3 lignes concurrentes deviennent 20 % plus rapides et 1,5 fois plus variables.
Scénarios de stress : `--scenario pluie_extreme`, `--scenario greve`, `--scenario sans_derive`.

## Assistants IA
Assistants de code utilisés et déclarés conformément au cahier des charges (commits co-signés
« Claude ») ; le détail figure dans le rapport.
