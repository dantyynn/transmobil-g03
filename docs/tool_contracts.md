# Contrats des outils — TransMobil SA

Version : 0.1  
Responsable : Partie B — Calibration conforme et agent LLM

Ce document définit une première proposition de contrats d'entrée et de sortie
pour les sept outils de l'agent conversationnel. Les interfaces doivent être
validées avec la Partie A avant l'intégration.

## 1. resolve_stop

**Entrée**
- `query` : chaîne non vide, nom ou description libre d'un arrêt.

**Sortie proposée**
- `status` : `resolved`, `ambiguous` ou `not_found`.
- `candidates` : liste d'arrêts candidats.
  - `stop_id` : identifiant de l'arrêt.
  - `stop_name` : nom de l'arrêt.
  - `similarity` : score de similarité entre 0 et 1.

**Règle :** ne jamais choisir arbitrairement entre plusieurs arrêts plausibles.

## 2. get_conditions

**Entrée**
- `departure_ts` : date et heure de départ avec fuseau horaire.

**Sortie proposée**
- `weather` : conditions météorologiques.
- `event` : événement éventuel.
- `traffic_index` : indice de trafic entre 0 et 1.

## 3. predict_trip

**Entrée**
- `origin_stop` : identifiant ou nom validé de l'arrêt de départ.
- `dest_stop` : identifiant ou nom validé de l'arrêt d'arrivée.
- `departure_ts` : date et heure avec fuseau horaire.
- `confidence_level` : niveau de confiance entre 0 et 1.

**Sortie proposée**
- `prediction_id` : identifiant unique de la prédiction.
- `q50_min` : durée médiane estimée en minutes.
- `lower_bound_min` : borne inférieure de l'intervalle.
- `upper_bound_min` : borne supérieure de l'intervalle.
- `confidence_level` : niveau de confiance obtenu.
- `method` : méthode de calibration utilisée.

## 4. compare_routes

**Entrée**
- `origin_stop` : arrêt de départ.
- `dest_stop` : arrêt d'arrivée.
- `departure_ts` : date et heure avec fuseau horaire.

**Sortie proposée**
- `routes` : liste de 2 à 3 itinéraires comparés.
  - `route_id` : identifiant de l'itinéraire.
  - `q50_min` : durée médiane estimée.
  - `lower_bound_min` : borne inférieure.
  - `upper_bound_min` : borne supérieure.
  - `rank` : classement selon la borne supérieure.

## 5. latest_departure

**Entrée**
- `destination` : destination souhaitée.
- `desired_arrival_ts` : heure d'arrivée souhaitée avec fuseau horaire.
- `accepted_risk` : risque accepté entre 0 et 1.

**Sortie proposée**
- `latest_departure_ts` : heure de départ recommandée.
- `predicted_duration_min` : durée estimée.
- `selected_quantile` : quantile utilisé.
- `accepted_risk` : risque pris en compte.

## 6. explain_prediction

**Entrée**
- `trip_id` : identifiant de la prédiction à expliquer.

**Sortie proposée**
- `prediction_id` : identifiant de la prédiction.
- `main_factors` : cinq facteurs principaux.
  - `feature` : nom du facteur.
  - `contribution` : contribution estimée.
  - `direction` : effet positif ou négatif sur la durée.

## 7. report_feedback

**Entrée**
- `trip_id` : identifiant de la prédiction concernée.
- `actual_duration_min` : durée réellement observée, strictement positive.

**Sortie proposée**
- `status` : statut de prise en compte du feedback.
- `trip_id` : identifiant de la prédiction.
- `aci_updated` : indique si la mise à jour ACI a été effectuée.
- `message` : confirmation ou explication.

## Règles communes

- Les champs obligatoires doivent être validés avec Pydantic.
- Les champs supplémentaires non prévus sont refusés.
- Les dates doivent contenir un fuseau horaire.
- Les probabilités doivent être comprises entre 0 et 1.
- Aucune valeur de prédiction ne doit être inventée par le LLM.
- Les réponses de l'agent doivent pouvoir être reliées à un identifiant de prédiction.
- Les erreurs de validation doivent être exploitables par l'agent pour corriger son appel.

## Points à valider avec la Partie A

1. Convention commune pour `trip_id` et `prediction_id`.
2. Structure exacte des intervalles conformels.
3. Format des itinéraires comparés.
4. Format des contributions SHAP.
5. Comportement et format du retour ACI.
6. Identifiants des arrêts : noms, IDs ou les deux.

**Statut :** proposition initiale, en attente de validation croisée.
