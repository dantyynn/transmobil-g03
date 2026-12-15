# 3. Régression quantile

*Rédaction : étudiant A.*

## 3.1 Perte pinball

Un quantile conditionnel $q_\tau(x)$ est la valeur sous laquelle tombe une proportion $\tau$ des
durées possibles pour le trajet $x$. Il minimise en espérance la **perte pinball** (Annexe A du
cahier des charges) :

$$L_\tau(y, \hat q) = \max\big(\tau\,(y - \hat q),\; (\tau - 1)\,(y - \hat q)\big).$$

Pour $\tau = 0{,}95$, sous-estimer de 10 min coûte $0{,}95 \times 10 = 9{,}5$ alors que surestimer
de 10 min ne coûte que $0{,}5$ : le modèle est poussé vers le haut, jusqu'au point où 95 % des
observations sont en dessous. Pour $\tau = 0{,}5$, la perte vaut la moitié de l'erreur absolue :
on retrouve la médiane.

Nous produisons les sept quantiles imposés (EF1.6) : 0,05 ; 0,10 ; 0,25 ; 0,50 ; 0,75 ; 0,90 ;
0,95. L'intervalle à 90 % utilise $q_{0{,}05}$ et $q_{0{,}95}$.

## 3.2 Baseline (EF1.1)

Prédiction ponctuelle = moyenne historique de la durée par (ligne × heure de départ), avec repli
sur la moyenne de la ligne puis la moyenne globale pour une cellule jamais vue ; intervalle naïf
$\hat y \pm 1{,}645\,\hat\sigma$ avec $\hat\sigma$ l'écart-type global des résidus. Cet intervalle
suppose des erreurs gaussiennes de variance constante, deux hypothèses fausses ici : en septembre,
il couvre 0,936 des trajets — au prix d'une largeur moyenne de **79,6 min**.

## 3.3 Régression quantile linéaire (EF1.2)

Un modèle linéaire par quantile, estimé par `statsmodels.QuantReg` (algorithme des moindres carrés
repondérés itérés), sur la cible log(durée). Matrice de 48 colonnes :

- **splines cubiques sur l'heure** (6 nœuds, 7 fonctions de base) ;
- **interactions heure × mode** : les splines multipliées par l'indicatrice bus et par
  l'indicatrice minibus (le BRT sert de référence) ;
- indicatrices de ligne (14), de météo (2), d'événement (3) ;
- indice de trafic (médiane d'entraînement si manquant) et indicatrice de trafic manquant ;
- log(distance), nombre d'inter-arrêts, ancienneté du chauffeur, âge du véhicule, week-end.

L'ajustement des 7 quantiles prend environ 2 minutes ; l'algorithme atteint sa limite de 500
itérations sans changement visible de la perte.

## 3.4 Gradient boosting quantile (EF1.3)

LightGBM avec `objective = quantile`, **un modèle par quantile**, sur log(durée), avec les variables
de la section 2.4 (catégorielles natives).

**Réglage.** Optuna (échantillonneur TPE, 30 essais) par **validation temporelle interne** à
l'entraînement : apprentissage sur janvier–mai, évaluation sur juin–juillet, objectif = pinball
moyenne en minutes sur $q_{0{,}05}$, $q_{0{,}5}$, $q_{0{,}95}$, nombre d'arbres fixé par arrêt
précoce (50 tours sans amélioration). Août et septembre ne servent jamais au réglage. Meilleur
essai (`docs/best_params_lgbm.json`) :

| num_leaves | learning_rate | min_child_samples | feature_fraction | bagging_fraction | lambda_l2 |
|---|---|---|---|---|---|
| 16 | 0,045 | 210 | 0,65 | 0,73 | 0,015 |

Les arbres sont peu profonds et les feuilles grandes : le signal est essentiellement additif en log,
ce que confirme la quasi-égalité avec le modèle linéaire. Arbres retenus : 367 ($q_{0{,}05}$), 491
($q_{0{,}5}$), 385 ($q_{0{,}95}$) ; les autres quantiles prennent le nombre du quantile réglé le plus
proche.

## 3.5 Quantile Regression Forest (EF1.4)

Troisième modèle : la forêt de quantiles de Meinshausen (2006), bibliothèque `quantile-forest`.
Une forêt aléatoire classique renvoie la moyenne des feuilles atteintes ; la QRF garde **toutes**
les durées d'entraînement de ces feuilles, pondérées par l'inverse de la taille de la feuille et
moyennées sur les arbres, et lit les quantiles de cette distribution. Un seul ajustement donne tous
les quantiles, qui ne peuvent pas se croiser. Réglages : 100 arbres, 40 trajets minimum par
feuille, la moitié des variables tirée à chaque nœud, cible log(durée).

## 3.6 Croisement des quantiles (EF1.5)

Chaque quantile du boosting est appris par un modèle séparé : rien n'empêche $\hat q_{0{,}90}(x) <
\hat q_{0{,}75}(x)$, ce qui n'a pas de sens. Nous mesurons le **taux de croisement** (part des
trajets où au moins une paire de quantiles voisins est inversée) puis **trions** les quantiles de
chaque trajet. Ce tri est le réarrangement monotone de Chernozhukov, Fernández-Val et Galichon
(2010), qui ne peut jamais augmenter la perte pinball (test `tests/test_crossing.py`).

| Modèle | Croisement avant | après tri |
|---|---|---|
| QuantReg | 0 % | 0 % |
| LightGBM | **3,0 %** | 0 % |
| QRF | 0 % (par construction) | 0 % |

## 3.7 Comparaison

Pinball moyenne sur septembre, après tri (en minutes ; plus bas = meilleur) :

| Quantile | 0,05 | 0,10 | 0,25 | 0,50 | 0,75 | 0,90 | 0,95 | **moyenne** |
|---|---|---|---|---|---|---|---|---|
| QuantReg | 0,687 | 1,235 | 2,466 | 3,533 | 3,360 | 2,345 | 1,678 | **2,186** |
| LightGBM | 0,691 | 1,236 | 2,472 | 3,539 | 3,369 | 2,362 | 1,703 | 2,196 |
| QRF | 0,711 | 1,266 | 2,520 | 3,617 | 3,473 | 2,467 | 1,787 | 2,263 |

Intervalle brut $[\hat q_{0{,}05}, \hat q_{0{,}95}]$, sans calibration :

| Modèle | Couverture | Largeur moyenne | Winkler |
|---|---|---|---|
| QuantReg | 0,896 | 28,1 min | 47,3 |
| LightGBM | 0,884 | 27,2 min | 47,9 |
| QRF | 0,900 | 30,1 min | 50,0 |

**Lecture.** Le modèle linéaire, bien spécifié (log, splines, interactions), fait jeu égal avec
LightGBM : le processus générateur est presque additif en log (chapitre 2), il y a peu
d'interactions complexes à découvrir. La QRF est un peu moins précise : ses intervalles sont plus
larges. LightGBM est le plus étroit mais sous-couvre légèrement, ce que la calibration conforme
corrigera.

**Choix du modèle servi.** Le pipeline choisit le modèle de plus petite pinball moyenne **sur
août** (calibration), jamais sur septembre, pour que les chiffres de septembre restent une
évaluation honnête : QuantReg (2,104) devant LightGBM (2,105) et la QRF (2,169). L'écart entre les
deux premiers est négligeable ; QuantReg a en plus l'avantage d'explications SHAP exactes
(section 6.4) et d'une prédiction très rapide.
