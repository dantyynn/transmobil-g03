# 8. Échecs, limites et pistes

*Rédaction : A (8.1 à 8.5) et B (8.6, échecs de l'agent).*

## 8.1 Couverture conditionnelle : l'ACI global compense entre segments

L'ACI corrige un niveau $\alpha_t$ **unique** pour tout le réseau. Sur le rejeu, la couverture
globale reste à 90 %, mais en compensant : le BRT est sur-couvert (environ 96 %) pendant que bus
et minibus restent autour de 88 % et passent par moments sous 85 % — le tableau de bord a levé une
alerte réelle sur le segment bus × pointe × temps sec (83,3 % sur 174 trajets). C'est la limite
attendue d'une garantie marginale. **Piste** : un ACI par segment Mondrian (un $\alpha_t$ par
groupe), au prix de mises à jour plus rares dans chaque groupe.

## 8.2 Écart entre segments Mondrian (critère T16 non atteint)

L'écart de couverture entre segments atteint 9,6 points au lieu de moins de 3. Deux causes :
les six segments de forte pluie, trop petits en août (51 à 165 points), reçoivent la correction
globale, trop large pour eux (jusqu'à 97 % de couverture) ; et août, en fin d'hivernage, n'a pas la
même répartition météo que septembre. **Pistes** : regroupement hiérarchique (segment → mode →
global) plutôt que direct vers le global ; calibration sur août et septembre pour le test (déjà
fait pour `predictions.csv`).

## 8.3 Limite de l'ACI face à une forte hausse de variance

L'ACI choisit la correction parmi les scores d'août, et $\alpha_t$ est borné par `min_alpha` =
0,01 : l'intervalle ne peut pas s'élargir au-delà du 99e centile des scores de calibration. Dans
un test synthétique où la variance est multipliée par quatre, l'ACI remonte la couverture de 0,53
à 0,79 mais ne peut pas atteindre 0,90. La dérive du cahier des charges (×1,5 sur l'écart-type
de trois lignes) reste dans le domaine où l'ACI suffit.

## 8.4 Test caché sans cible : niveau ajusté sur les lignes touchées

Sur le test caché, aucune durée réelle n'est disponible : l'ACI ne peut pas s'y adapter, et une
CQR statique tombe à 0,84 de couverture sur la dérive simulée, hors de la fourchette [0,88 ; 0,93]
du barème. Nous ajustons donc le niveau **sans cible**, à partir de ce que le test révèle de la
dérive : la ligne absente du référentiel (la nouvelle ligne BRT) et les trois lignes non BRT qui
partagent le plus d'arrêts avec elle sont repérées, et reçoivent une CQR Mondrian au niveau
$\alpha_d = 0{,}02$ ; les autres trajets gardent $\alpha = 0{,}10$. Calibration sur août et
septembre.

| Stratégie (CQR Mondrian, août + septembre) | Flux simulé avec dérive | Sans dérive |
|---|---|---|
| $\alpha = 0{,}10$ partout | 0,843 | 0,890 |
| $\alpha = 0{,}07$ partout | 0,883 | 0,921 |
| $\alpha = 0{,}06$ partout | 0,897 | 0,932 |
| **$\alpha_d = 0{,}02$ sur les lignes touchées, 0,10 ailleurs** | **0,905** | **0,890** |

Un niveau global plus exigeant ne tient pas les deux scénarios à la fois : assez bas pour corriger
la dérive, il sur-couvre si elle n'a pas lieu. L'ajustement ciblé n'agit que si une ligne nouvelle
est présente. Si le test n'en contient pas, le script se replie sur $\alpha = 0{,}07$ partout, qui
reste dans la fourchette avec ou sans dérive. Répétition générale : le flux simulé, privé de ses
durées, passé dans le script de prédiction donne 0,905 de couverture et 28,5 min de largeur
moyenne.

**Limites.** $\alpha_d$ est réglé sur notre simulateur, qui reprend la dérive décrite par le
cahier des charges ; une dérive réelle plus forte ferait baisser la couverture des lignes
touchées. Les lignes touchées sont sur-couvertes (0,96) pour compenser des autres lignes un peu
sous 0,90 : la garantie reste marginale (section 8.1).

## 8.5 Simulateur et nouvelle ligne

- Le simulateur reproduit les propriétés marginales du jeu fourni, mais les longueurs
  d'inter-arrêts des tronçons jamais observés sont approximées : les modèles couvrent 0,885 d'un
  septembre simulé contre 0,895 du vrai.
- La ligne L16 n'existe pas dans le réseau connu de l'API : ses 812 trajets ont été ignorés au
  rejeu. En production, une nouvelle ligne doit être ajoutée au référentiel (`lines.csv`) ; le
  modèle linéaire la traite alors comme la ligne de référence (L01, un BRT), ce qui est
  raisonnable ici mais à surveiller.
- La dérive simulée reprend la description du cahier des charges ; la dérive réelle du test caché
  peut différer.

## 8.6 Échecs de l'agent

*À compléter par B : analyse honnête des scénarios ratés (mauvais outil, mauvais argument, chiffre
non sourcé, piège non détecté), par fournisseur.*
