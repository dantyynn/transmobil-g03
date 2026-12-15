# Hypothèses sur le processus générateur des données — T03

Étudiant A (Danty Thiane NDOUR). Fichier à faire relire par B.
Chiffres mesurés sur les 223 871 trajets de janvier à septembre 2025 (`notebooks/eda.py`,
`notebooks/fit_simulator.py`). Ces hypothèses fondent les choix de modélisation et le simulateur
(`config/simulator.yaml`).

## 1. Structure de la durée : multiplicative
**Hypothèse.** log(durée) = effet de ligne + 0,93·log(distance) + 0,012·n_stops + 0,60·trafic
+ météo + événement − 0,0026·ancienneté du chauffeur + bruit.

- Coefficient de log(distance) proche de 1 : la durée est presque proportionnelle à la distance.
- **Effet propre à chaque ligne** : L02 ≈ 9 % plus rapide que L01 (deux BRT) ; les lignes de bus
  s'étalent de 0,47 à 0,70 en log (de +60 % à +100 % par rapport au BRT L01).
- Météo (par rapport au temps sec) : pluie légère +7 %, forte pluie +17 %.
- L'âge du véhicule n'a aucun effet mesurable ; l'ancienneté du chauffeur, un effet faible (−2,6 % pour 10 ans).
- **L'heure n'agit qu'à travers le trafic** : à trafic égal, les effets horaires sont < 2 %.

**Conséquence.** Modéliser log(durée) puis revenir en minutes par exp (les quantiles se
transportent par une fonction croissante) ; effets multiplicatifs plutôt qu'additifs.

## 2. Bruit hétéroscédastique
Écart-type robuste (1,4826 × MAD) des résidus en log :

| mode | creuse, sec | pointe, sec | creuse, forte pluie |
|---|---|---|---|
| BRT | 0,10 | 0,17 | 0,17 |
| bus | 0,18 | 0,28 | 0,32 |
| minibus | 0,27 | 0,44 | 0,50 |

**Hypothèse.** σ = base(mode) × 1,6 en pointe × 1,24 (pluie légère) ou 1,8 (forte pluie).
Minibus ≈ 2,6 fois plus variables que le BRT.

**Conséquence.** Un intervalle de largeur fixe est inadapté (trop large la nuit, trop étroit à 18 h) :
il faut des quantiles conditionnels (régression quantile) et une calibration par segment (Mondrian).

## 3. Queue droite épaisse
Environ **1,5 % de pannes ou déviations** multipliant la durée par 2 à 4 ; 2,7 % des résidus
dépassent log 2 (pannes + queue du bruit des minibus en pointe). Quantile 99 % de la durée :
126 min pour une médiane de 20,6 min.

**Conséquence.** Pas d'hypothèse gaussienne (l'intervalle ± 1,645 σ est faux) ; perte pinball
robuste aux valeurs extrêmes ; la borne haute à 95 % doit absorber ces cas.

## 4. Valeurs manquantes non aléatoires
`traffic_index` manque dans 6,0 % des trajets : **4 % par temps sec, 15 % sous pluie légère,
36,5 % sous forte pluie** (capteurs en panne sous la pluie), sans lien avec l'heure.

**Conséquence.** Le fait même que la valeur manque est une information (il pleut, donc c'est
plus lent) : variable indicatrice `traffic_missing` plutôt qu'une imputation aveugle.

## 5. Trafic
**Hypothèse.** trafic = 0,22 + profil horaire (+0,43 à 7 h, +0,42 à 18 h) + météo (+0,08 / +0,20)
+ événement (marché +0,10, match +0,15, fête religieuse −0,10) − 0,16 le week-end + bruit (σ = 0,10),
borné à [0, 1].

## 6. Volume et calendrier
- 870 trajets par jour en semaine, 694 le week-end ; service de 5 h à 23 h, profil bimodal
  (pics à 8 h et 18 h).
- Hivernage : la pluie se concentre de juillet à septembre (juillet : 6 jours de forte pluie).
- Événements : marché le dimanche, environ 1,3 match par mois, fêtes religieuses à dates fixes.
- La distance d'un trajet (ligne, origine, destination) est fixe ; n_stops = écart de position
  dans la séquence de la ligne ; les lignes circulent dans les deux sens.

## 7. Fuite de la cible et dérive
- `arrival_ts` = départ + durée : **fuite de la cible**, exclue des variables (test anti-fuite).
- **Dérive attendue à partir d'octobre** (cahier des charges) : une nouvelle ligne BRT rend 3 lignes
  concurrentes 20 % plus rapides et plus variables. Hypothèse retenue pour le simulateur : la
  nouvelle ligne reprend le tracé d'une ligne de bus (L05) et les concurrentes sont les lignes
  non-BRT partageant le plus d'arrêts avec elle (L05, L04, L15).
- **Conséquence.** L'échangeabilité ne tient plus après septembre : calibration figée insuffisante
  → ACI ; découpage strictement temporel.

## Vérification
Les modèles entraînés sur les vraies données couvrent 0,885 des trajets d'un septembre **simulé**
avec ces hypothèses, contre 0,895 sur le vrai septembre : la structure est bien capturée, l'écart
restant venant surtout des longueurs d'inter-arrêts, approximées pour les trajets non observés.
