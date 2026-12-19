# 1. Introduction

*Brouillon A, à relire par B.*

## 1.1 Contexte

TransMobil SA exploite des lignes de bus, de BRT et de minibus à Dakar et dans sa banlieue. Elle
annonce aujourd'hui une durée moyenne par trajet, souvent fausse de 15 à 40 minutes aux heures de
pointe : les usagers ratent leurs correspondances et le service client est saturé.

La direction veut remplacer « 35 min » par « entre 28 et 52 min, avec 90 % de confiance », et que
cette promesse soit **tenue** : sur 100 trajets réels, au moins 90 doivent tomber dans l'intervalle
annoncé, y compris en pointe, sous la pluie et sur les lignes les moins fiables. Les agents du centre
d'appels et les usagers doivent pouvoir poser leurs questions en français libre à un assistant qui
ne donne jamais un chiffre qu'il n'a pas obtenu d'un outil.

## 1.2 Trois difficultés

1. **Hétéroscédasticité** : la variabilité de la durée change fortement avec le mode, l'heure et
   la météo ; un intervalle de largeur fixe est inadapté.
2. **Garantie statistique** : un modèle quantile seul n'est pas calibré hors échantillon ; la
   prédiction conforme apporte une garantie de couverture sans hypothèse sur la loi des durées, à
   condition que les données soient échangeables.
3. **Dérive temporelle** : l'ouverture d'une ligne BRT en octobre casse l'échangeabilité ; le
   système doit s'adapter en ligne à partir des durées réelles observées.

## 1.3 Démarche

- Régression quantile : trois familles de modèles (linéaire, boosting, forêt) entraînées avec la
  perte pinball, croisement des quantiles corrigé (chapitre 3).
- Prédiction conforme : split, CQR, CQR Mondrian par segment et ACI pour la dérive, implémentées
  à la main (chapitre 4).
- Agent LLM à function calling : sept outils qui interrogent l'API (chapitre 5).
- Service : pipeline reproductible, API FastAPI testée, base SQLite, tableau de bord, Docker,
  rejeu de la dérive (chapitre 6).

## 1.4 Organisation du binôme

| | Étudiant A — Danty Thiane NDOUR | Étudiant B — Mouhamadou Gueram DIAGNE |
|---|---|---|
| Cœur technique | données, simulateur, 3 modèles quantiles, croisement | split, CQR, Mondrian, ACI, validité |
| Ingénierie | pipeline, API, base, Docker, rejeu | agent LLM, 7 outils, fournisseurs, 40 scénarios |
| Interface | tableau de bord : prédiction, couverture | tableau de bord : onglet chat |

Le travail est organisé en cinq sprints du 7 au 21 décembre 2026 (chapitre 9). Toute modification
passe par une pull request relue par l'autre membre.
