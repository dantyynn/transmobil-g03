# 2. Données

*Rédaction : étudiant A.*

## 2.1 Jeu fourni

Le jeu synthétique `transmobil_dataset` contient **223 871 trajets** de janvier à septembre 2025
sur le réseau fictif TransMobil SA (Dakar et banlieue) :

- **15 lignes** : 2 BRT (L01, L02), 10 lignes de bus (L03 à L12), 3 lignes de minibus « Tata »
  (L13 à L15) ; chaque ligne est une séquence ordonnée d'arrêts parcourue dans les deux sens ;
- **120 arrêts** (nom, commune, coordonnées) ;
- un **calendrier** de 273 jours (météo et événement de chaque jour).

Chaque trajet décrit la ligne, les arrêts de montée et de descente, le nombre d'inter-arrêts
parcourus, la distance, l'horodatage de départ, la météo, l'événement du jour, un indice de trafic
mesuré par capteur, l'ancienneté du chauffeur, l'âge du véhicule et la **cible** : la durée réelle
`duration_min`.

**Fuite de la cible.** La variable `arrival_ts` vaut exactement départ + durée : l'utiliser
reviendrait à donner la réponse au modèle. Elle est exclue par construction
(`data/features.py`, ensemble `LEAKY_COLUMNS`) et un test (`tests/test_no_leak.py`) échoue si elle
réapparaît parmi les variables explicatives.

## 2.2 Découpage temporel

Imposé par le cahier des charges et appliqué par `data/split.py`, qui vérifie aussi que chaque
période se termine avant le début de la suivante :

| Période | Rôle | Trajets |
|---|---|---|
| janvier – juillet | entraînement des modèles quantiles | 174 492 |
| août | calibration conforme | 25 040 |
| septembre | validation (chiffres de `metrics.json`) | 24 339 |
| octobre – décembre | test caché (cible inconnue) | publié le 18/12 |

Un découpage aléatoire mélangerait passé et futur : les scores de calibration seraient trop
optimistes et la dérive d'octobre invisible.

## 2.3 Propriétés mises en évidence

L'analyse exploratoire (`notebooks/eda.py`, figure 2.1) puis une régression quantile médiane sur
log(durée) (`notebooks/fit_simulator.py`) ont permis de chiffrer les propriétés suivantes. Le
détail des hypothèses figure dans `docs/hypotheses_donnees.md`.

![Figure 2.1 — Analyse exploratoire : (1) durée en échelle log, (2) durée par heure, (3) minutes par km selon le mode, (4) selon la météo, (5) part de traffic_index manquant par météo, (6) médiane min/km par mois.](../figures/eda_6_graphiques.png)

**Structure multiplicative.** La durée est presque proportionnelle à la distance (coefficient
0,93 sur log(distance)) et les autres facteurs agissent en pourcentage : forte pluie +17 %, pluie
légère +7 % ; chaque ligne a sa propre vitesse (L02 environ 9 % plus rapide que L01 ; les lignes de
bus de +60 % à +100 % par rapport à L01). À indice de trafic égal, l'heure de départ n'a presque
plus d'effet (< 2 %) : la pointe agit à travers le trafic.

**Hétéroscédasticité.** L'écart-type robuste des résidus en log dépend du mode, de l'heure et de
la météo :

| | creuse, sec | pointe, sec | creuse, forte pluie |
|---|---|---|---|
| BRT | 0,10 | 0,17 | 0,17 |
| bus | 0,18 | 0,28 | 0,32 |
| minibus | 0,27 | 0,44 | 0,50 |

Les minibus sont environ 2,6 fois plus variables que le BRT ; la pointe multiplie la dispersion
par 1,6 et la forte pluie par 1,8. Un intervalle de largeur fixe serait donc trop large la nuit et
trop étroit à 18 h.

**Queue droite épaisse.** Environ 1,5 % de trajets subissent une panne ou une déviation (durée
multipliée par 2 à 4). Le quantile à 99 % de la durée vaut 126 min pour une médiane de 20,6 min :
la loi n'est pas gaussienne, ce qui disqualifie l'intervalle ± 1,645 σ.

**Manquants non aléatoires.** `traffic_index` manque dans 6,0 % des cas : 4 % par temps sec,
15 % sous pluie légère, 36,5 % sous forte pluie (capteurs noyés). L'absence de mesure est donc une
information — il pleut, le trajet sera plus long — et nous la conservons sous forme d'une
indicatrice `traffic_missing` plutôt que d'imputer aveuglément.

**Dérive annoncée.** À partir d'octobre, une nouvelle ligne BRT rend trois lignes concurrentes
20 % plus rapides et plus variables : l'hypothèse d'échangeabilité qui fonde la prédiction
conforme ne tient plus entre août et le test.

## 2.4 Variables explicatives

Construites par `data/features.py` uniquement à partir d'informations connues **avant** le départ :

- catégorielles : ligne, mode, arrêt de départ, arrêt d'arrivée, météo, événement ;
- numériques : nombre d'inter-arrêts, distance, indice de trafic, ancienneté du chauffeur, âge du
  véhicule ;
- dérivées de l'heure de départ : heure, minute de la journée, jour de la semaine, week-end ;
- indicatrice de trafic manquant.

Les modèles prédisent **log(durée)** : les quantiles se transportent par une fonction croissante,
$q_\tau(\log Y) = \log q_\tau(Y)$, et on revient en minutes par l'exponentielle. Ce choix rend les
effets multiplicatifs et atténue la queue droite.

## 2.5 Simulateur

Le cahier des charges attribue à l'étudiant A un simulateur paramétré
(`config/simulator.yaml`, `src/transmobil/data/simulator.py`). Il sert à trois choses : produire
un flux octobre–décembre **avec sa cible**, pour mesurer l'ACI face à la dérive (le test caché n'a
pas de cible) ; alimenter le script de rejeu de l'API ; tester des scénarios de stress.

**Processus générateur.** Pour chaque jour : un nombre de trajets (870 en semaine, 694 le
week-end) ; pour chaque trajet, une heure selon le profil bimodal de la journée, une ligne, un
tronçon de longueur tirée selon la distribution observée, dans un sens au hasard ; la météo et
l'événement du jour (calendrier réel quand il existe) ; un indice de trafic fonction de l'heure,
de la météo, de l'événement et du week-end, manquant avec une probabilité qui dépend de la
météo ; enfin

$$\log Y = \beta_{\text{ligne}} + 0{,}93\,\log d + 0{,}012\,n + 0{,}60\,T + \beta_{\text{météo}} + \beta_{\text{évén.}} - 0{,}0026\,A + \sigma(\text{mode}, \text{pointe}, \text{météo})\,\varepsilon,$$

avec $\varepsilon \sim \mathcal{N}(0,1)$, puis 1,5 % de pannes multipliant la durée par un facteur
uniforme entre 2 et 4. Tous les coefficients sont estimés sur janvier–septembre.

**Dérive.** À partir du 1er octobre, une ligne BRT L16 reprend le tracé de la ligne de bus L05 ;
les trois lignes non-BRT partageant le plus d'arrêts avec elle (L05, L04, L15) deviennent 20 % plus
rapides et leur bruit est multiplié par 1,5.

**Scénarios de stress** (`--scenario`) : `pluie_extreme` (trois jours de forte pluie : médiane
26,5 min au lieu de 18 et 38 % de trafic manquant), `greve` (volume −37 %, durées +25 %, plus de
bruit), `sans_derive`.

**Validation.** Le simulateur produit 299 215 trajets sur 2025 ; sur janvier–septembre, il
reproduit la médiane (20,8 contre 20,6 min), le taux de trafic manquant (6,1 % contre 6,0 %) et la
dispersion par mode. Test plus exigeant : les modèles **entraînés sur les vraies données** couvrent
0,885 des trajets d'un septembre simulé, contre 0,895 du vrai septembre. L'écart résiduel vient
surtout des longueurs d'inter-arrêts, approximées pour les trajets jamais observés.
