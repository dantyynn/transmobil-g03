# Fiche de lecture — Conformalized Quantile Regression (CQR)

**Romano, Patterson, Candès (2019).** *Conformalized Quantile Regression.* NeurIPS 32.
Fiche rédigée par l'étudiant A (Danty Thiane NDOUR) — tâche T02.

## Le problème
Deux familles d'intervalles de prédiction, chacune avec un défaut :

| | Régression quantile seule | Split conformal (résidus autour de la médiane) |
|---|---|---|
| Largeur | s'adapte à x (étroit la nuit, large à 18 h) | **constante** partout |
| Garantie de couverture | **aucune** hors échantillon | oui, en échantillon fini, sans hypothèse de loi |

La CQR garde l'adaptativité de la première et la garantie de la seconde.

## La méthode
1. Découper les données en deux : un jeu d'**entraînement** et un jeu de **calibration** (n points) que le modèle ne voit pas.
2. Sur l'entraînement, apprendre deux quantiles conditionnels : q̂_lo = q̂_{α/2}(x) et q̂_hi = q̂_{1−α/2}(x) (perte pinball).
3. Sur la calibration, calculer un **score de non-conformité** pour chaque point :
   E_i = max( q̂_lo(X_i) − Y_i , Y_i − q̂_hi(X_i) ).
   E_i < 0 : le point est dans l'intervalle (de |E_i| minutes de marge) ; E_i > 0 : il en sort de E_i.
4. Prendre Q̂ = la ⌈(n+1)(1−α)⌉-ième plus petite valeur des E_i.
5. Intervalle final pour un nouveau x : **C(x) = [ q̂_lo(x) − Q̂ , q̂_hi(x) + Q̂ ]**.

Q̂ > 0 : le modèle sous-couvre, on élargit partout de Q̂. Q̂ < 0 : il sur-couvre, on resserre.
La largeur reste celle du modèle quantile (± une constante) : **l'adaptativité est conservée**.

## La garantie
Si les points de calibration et le nouveau point sont **échangeables** (en particulier i.i.d.) :

  1 − α ≤ P( Y ∈ C(X) ) ≤ 1 − α + 1/(n+1)   (borne haute si les scores n'ont pas d'ex æquo).

- Vraie **quel que soit le modèle** quantile, même mauvais : un mauvais modèle donne des intervalles larges, pas une couverture fausse.
- Le « n+1 » vient de ce que le nouveau point est le (n+1)-ième d'un ensemble échangeable : son score a la même chance d'occuper chaque rang.
- Garantie **marginale** (en moyenne sur tous les x), pas conditionnelle : on peut couvrir 96 % des BRT et 85 % des minibus et respecter quand même 90 % en moyenne.
- Variante asymétrique du papier : une correction pour chaque borne (niveau α/2 chacune), utile si les erreurs sont dissymétriques ; garantie 1 − α, intervalles un peu plus larges.

Résultat empirique du papier : sur plusieurs jeux de données réels, la CQR atteint la couverture visée avec des intervalles plus courts que le split conformal et sa variante localement adaptative.

## Ce que ça donne chez TransMobil
- Entraînement janvier–juillet, **calibration août** (25 040 trajets), évaluation septembre.
- Septembre, modèle QuantReg : **couverture 0,896**, largeur moyenne 28,1 min, contre 30,2 min pour le split conformal (couverture 0,899) et 79,6 min pour l'intervalle naïf ± 1,645 σ.
- Q̂ ≈ −0,01 min pour QuantReg (déjà presque calibré) et +0,16 min pour LightGBM (qui sous-couvrait un peu : 0,884 → 0,894 après CQR).
- Le split conformal est un cas particulier : CQR avec q̂_lo = q̂_hi = q̂_50, le score devient |y − q̂_50|.

## Limites et suites dans le projet
- **Échangeabilité cassée par la dérive** (nouvelle ligne BRT en octobre) : la calibration d'août ne garantit plus rien. Simulation octobre–décembre : CQR statique 0,822, ACI 0,900 → *Adaptive Conformal Inference* (Gibbs et Candès, 2021).
- **Garantie seulement marginale** → CQR *Mondrian* : une correction Q̂ par segment (mode × pointe × météo), garantie dans chaque segment.
- Le découpage doit être **temporel** : un découpage aléatoire mélangerait passé et futur et surestimerait la couverture.

## Questions à savoir traiter à l'oral
1. Pourquoi ⌈(n+1)(1−α)⌉ et pas ⌈n(1−α)⌉ ? (Correction d'échantillon fini : rang du point de test parmi n+1.)
2. Que se passe-t-il si Q̂ est négatif ? (L'intervalle se resserre ; il peut même devenir vide si Q̂ < −(q̂_hi − q̂_lo)/2.)
3. La CQR corrige-t-elle un mauvais modèle ? (Elle rend la couverture juste, pas l'intervalle étroit.)
4. Pourquoi ne pas calibrer sur les données d'entraînement ? (Les résidus y sont trop petits : le modèle les a appris.)
