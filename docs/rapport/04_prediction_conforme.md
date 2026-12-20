# 4. Prédiction conforme

*Code : `src/transmobil/conformal/` (split et CQR dans `cqr.py`, `mondrian.py`, `aci.py`,
`validity.py`) ; pont avec les modèles : `src/transmobil/intervals.py`. Les chiffres complets
sont au chapitre 7.*

Les modèles quantiles du chapitre 3 donnent un intervalle $[\hat q_{0{,}05}(x), \hat q_{0{,}95}(x)]$
qui *devrait* contenir 90 % des durées, mais rien ne le garantit : le modèle peut être mal
spécifié ou surajusté. La prédiction conforme corrige cet intervalle sur des données que le
modèle n'a jamais vues (août), de façon à obtenir une couverture garantie, quelle que soit la
qualité du modèle.

## 4.1 Principe et hypothèse d'échangeabilité

On choisit un **score de non-conformité** $s(x, y)$, grand quand $y$ est mal prédit. On le calcule
sur les $n$ trajets de calibration, puis on prend le quantile empirique « corrigé »

$$\hat Q = s_{(k)}, \qquad k = \lceil (n+1)(1-\alpha) \rceil,$$

où $s_{(k)}$ est le $k$-ième plus petit score. L'intervalle d'un nouveau trajet est l'ensemble des
$y$ dont le score ne dépasse pas $\hat Q$. Si les $n$ scores de calibration et celui du nouveau
trajet sont **échangeables** (leur loi jointe ne change pas quand on les permute, ce qui est le
cas s'ils sont i.i.d.), le rang du nouveau score est uniforme parmi $n + 1$ places, d'où :

$$1 - \alpha \;\le\; \mathbb{P}\big(Y_{n+1} \in C(X_{n+1})\big) \;\le\; 1 - \alpha + \frac{1}{n+1}.$$

La garantie est **marginale** (en moyenne sur tous les trajets) et **sans hypothèse sur le
modèle** ni sur la loi des durées. Elle ne dit rien de la couverture d'un segment particulier
(section 4.4) et elle tombe si l'échangeabilité est rompue, par exemple par la dérive
d'octobre (section 4.5). Le terme $+1$ dans $\lceil (n+1)(1-\alpha) \rceil$ n'est pas un détail :
avec le quantile empirique naïf de rang $\lceil n(1-\alpha) \rceil$, la couverture tombe sous
$1-\alpha$. Si $k > n$, la seule correction valide est $\hat Q = +\infty$ (intervalle infini) ;
avec $n = 25\,040$ trajets d'août et $\alpha \ge 0{,}01$, ce cas ne se produit pas.

**Pourquoi août.** La calibration doit utiliser des données que les modèles n'ont pas vues
(janvier–juillet) et précéder la validation (septembre), sinon on mesurerait une couverture
optimiste. Le découpage reste strictement temporel (chapitre 2).

## 4.2 Split conformal (EF2.1)

Score : l'erreur absolue autour de la médiane, $s(x, y) = |y - \hat q_{0{,}5}(x)|$, et

$$C(x) = \big[\hat q_{0{,}5}(x) - \hat Q,\; \hat q_{0{,}5}(x) + \hat Q\big].$$

Dans le code, c'est la CQR appliquée à l'intervalle dégénéré $[\hat q_{0{,}5}, \hat q_{0{,}5}]$ :
le score $\max(\hat q_{0{,}5} - y,\, y - \hat q_{0{,}5})$ vaut exactement $|y - \hat q_{0{,}5}|$, ce qui
évite une seconde implémentation. Sur août, $\hat Q = 16{,}3$ min. La couverture de septembre est
bonne (0,899), mais la **largeur est la même pour tous les trajets** : 16 min de part et d'autre,
pour un BRT de nuit comme pour un minibus sous la pluie. C'est trop large pour les trajets
réguliers et trop étroit pour les trajets incertains (propriété 2 du chapitre 2). La borne basse
est ramenée à 0 quand elle est négative : la couverture ne change pas, la largeur moyenne publiée
(30,2 min) en tient compte.

## 4.3 CQR (EF2.2)

La CQR (Romano, Patterson et Candès, 2019) part de l'intervalle quantile du modèle et ne corrige
que son erreur de calibration. Score (Annexe B) :

$$E_i = \max\big(\hat q_{\alpha/2}(X_i) - Y_i,\; Y_i - \hat q_{1-\alpha/2}(X_i)\big), \qquad \hat Q = E_{(\lceil (n+1)(1-\alpha) \rceil)},$$

$$C(x) = \big[\hat q_{\alpha/2}(x) - \hat Q,\; \hat q_{1-\alpha/2}(x) + \hat Q\big].$$

$E_i$ est positif quand $Y_i$ sort de l'intervalle (de combien il en sort) et négatif quand il est
dedans (la distance au bord le plus proche, avec un signe moins). $\hat Q$ peut donc être négatif :
l'intervalle est alors **rétréci**. C'est ce qui arrive avec QuantReg : $\hat Q = -0{,}009$ min,
l'intervalle brut couvrait déjà un peu plus de 90 % en août. La largeur s'adapte au trajet grâce
aux quantiles conditionnels : 28,1 min en moyenne contre 30,2 pour le split, avec un score de
Winkler qui passe de 69,0 à 47,3.

Deux cas limites sont traités explicitement dans `cqr.py` : un rang supérieur à $n$ donne
$\hat Q = +\infty$ ; une correction négative supérieure à la demi-largeur donnerait une borne
basse au-dessus de la borne haute : l'intervalle est alors **vide** (`None`), compté comme un échec
de couverture et jamais remplacé par un point (qui pourrait « couvrir » par hasard). Le cas ne se
produit pas sur septembre avec QuantReg.

## 4.4 CQR Mondrian (EF2.3)

La garantie de 4.1 est marginale : 90 % en moyenne peut cacher 95 % pour les BRT et 82 % pour
les minibus en pointe sous la pluie. La CQR **Mondrian** (Vovk et al., 2005) applique la même
correction **séparément dans chaque segment** $g$ :

$$\hat Q_g = E^{(g)}_{(\lceil (n_g+1)(1-\alpha) \rceil)}, \qquad C(x) = \big[\hat q_{\alpha/2}(x) - \hat Q_{g(x)},\; \hat q_{1-\alpha/2}(x) + \hat Q_{g(x)}\big].$$

La garantie devient conditionnelle au segment :
$\mathbb{P}(Y \in C(X) \mid g(X) = g) \ge 1 - \alpha$, pour chaque $g$, sous échangeabilité *à
l'intérieur* du segment.

**Segments** : mode (BRT, bus, minibus) × période (pointe : départs de 7 h, 8 h et 17 h–19 h ;
creuse sinon) × météo (sec, pluie légère, forte pluie), soit 18 segments. Ces trois variables sont
celles qui font le plus varier la dispersion (chapitre 2) ; un découpage plus fin laisserait des
segments trop petits.

**Petits segments.** Un segment de $n_g$ points ne peut pas donner mieux qu'une couverture à
$1/(n_g + 1)$ près, et son $\hat Q_g$ est très bruité. En dessous de **200 points de calibration**,
on revient à la correction globale. Six segments sont concernés, tous de forte pluie (51 à
165 trajets en août), ce qui est cohérent avec la rareté des fortes pluies.

**Résultat** (septembre) : couverture globale 0,897, segment le plus faible
**0,877** (bus en pointe sous pluie légère), au-dessus du seuil de 0,85 du cahier des charges.
Le détail par segment est à la section 7.3. Les segments de forte pluie, revenus à la correction
globale, sur-couvrent (0,90 à 0,97) : c'est le prix de la prudence sur les petits effectifs.

## 4.5 ACI sous dérive (EF2.4)

À partir d'octobre, la nouvelle ligne BRT modifie la vitesse de trois lignes voisines : les durées
ne sont plus échangeables avec celles d'août, et la CQR statique tombe à **0,840** de couverture
sur le flux simulé d'octobre–décembre (minimum glissant sur 7 jours : 0,827). L'ACI (Gibbs et
Candès, 2021) abandonne l'échangeabilité au profit d'une boucle de rétroaction (Annexe D) :

$$\alpha_{t+1} = \alpha_t + \gamma\,(\alpha - \mathrm{err}_t), \qquad \mathrm{err}_t = \mathbb{1}\{Y_t \notin C_t(X_t)\},$$

où $C_t$ est l'intervalle CQR construit au niveau $\alpha_t$ (score de rang
$\lceil (n+1)(1-\alpha_t) \rceil$ parmi les scores d'août). Un échec fait baisser $\alpha_t$ de
$\gamma(1-\alpha)$, ce qui élargit les intervalles suivants ; une réussite le fait remonter de
$\gamma\alpha$. À l'équilibre, la proportion d'échecs vaut $\alpha$. Gibbs et Candès montrent que,
**sans aucune hypothèse sur les données**, la fréquence d'erreur sur $T$ pas vérifie

$$\Big|\frac{1}{T}\sum_{t=1}^{T} \mathrm{err}_t - \alpha\Big| \le \frac{\max(\alpha_1, 1-\alpha_1) + \gamma}{\gamma\, T}.$$

C'est une garantie **de long terme** sur la suite des trajets, pas une garantie trajet par
trajet. Dans le code (`aci.py`), $\alpha_t$ est borné dans $[0{,}01 ; 0{,}99]$, un intervalle vide
compte comme un échec, et seule une prédiction déjà émise peut être mise à jour : l'API applique
la mise à jour à chaque `POST /feedback`.

**Choix de γ.** Un γ grand réagit vite mais fait osciller $\alpha_t$ et élargit les intervalles
(γ = 0,05 : 31 intervalles vides, Winkler 47,7) ; un γ petit est lent à corriger la dérive. La
règle (section 7.4) retient γ = **0,01** : couverture 0,900 et minimum glissant 0,899 sur le flux,
0,889 au rejeu dans l'API, qui reçoit environ huit fois moins de retours par jour (γ = 0,001
y tombait à 0,848).

## 4.6 Expérience de validité : 100 tirages et loi Beta (EF2.6)

La couverture d'un intervalle conforme, **conditionnellement** à l'ensemble de calibration, est
une variable aléatoire. Sous échangeabilité, elle suit exactement (Vovk, 2012 ; Angelopoulos et
Bates, 2023, § 3.2) :

$$\text{couverture} \sim \mathrm{Beta}(n + 1 - l,\; l), \qquad l = \lfloor (n+1)\,\alpha \rfloor,$$

de moyenne $1 - l/(n+1) \ge 1 - \alpha$. **Protocole** (`notebooks/validite_mapie.py`) : on garde les
prédictions QuantReg d'août, on tire 100 fois une partition aléatoire en $n$ trajets de calibration
et le reste en test (environ 23 000), on calibre la CQR sur les $n$ premiers et on mesure la
couverture sur le reste. Ici le tirage **aléatoire** est voulu : on vérifie la garantie
théorique, à l'intérieur d'un même mois, et non la performance future, qui reste mesurée sur le
découpage temporel.

| $n$ | Loi théorique | Moyenne théorique | Moyenne observée | Écart-type théorique* | Écart-type observé | KS (p) |
|---|---|---|---|---|---|---|
| 500 | Beta(451, 50) | 0,9002 | 0,8989 | 0,0135 | 0,0142 | 0,60 |
| 2 000 | Beta(1801, 200) | 0,9000 | 0,8991 | 0,0070 | 0,0063 | 0,05 |

\* Beta plus le bruit binomial du test fini : $\sqrt{\mathrm{Var}_{\mathrm{Beta}} + c(1-c)/n_{\mathrm{test}}}$.

![Figure 4.1 — Couverture de la CQR sur 100 partitions aléatoires d'août (n = 2 000 points de calibration) et densité Beta(1801, 200) théorique.](../figures/validite_beta.png)

Moyennes et dispersions concordent ; la dispersion diminue en $1/\sqrt{n}$ comme prévu (0,014 puis
0,006). Le test de Kolmogorov–Smirnov ne rejette pas la loi Beta pour $n = 500$ ; pour $n = 2\,000$
il est à la limite (p = 0,047). Il faut le lire avec prudence : les 100 tirages viennent du même
mois et se recouvrent, ils ne sont donc pas indépendants comme le suppose le test, et la loi
observée inclut le bruit du test fini. La conclusion pratique est nette : **une calibration de
2 000 trajets suffit pour que la couverture réalisée reste à ± 1,3 point de 90 % dans 95 % des
cas**, et avec les 25 040 trajets d'août l'écart-type tombe à 0,002.

## 4.7 Comparaison avec MAPIE (EF2.5)

MAPIE (Taquet et al., 2022) ne sert qu'à la comparaison, comme l'autorise le cahier des charges.
Pour comparer **la calibration seule**, MAPIE reçoit les mêmes quantiles QuantReg que notre code,
à travers des estimateurs « préentraînés » qui renvoient une colonne de prédictions déjà faites
(`validity.py`) ; il calibre sur août et on mesure la couverture sur septembre.

| Méthode | Notre couverture | Couverture MAPIE | Écart |
|---|---|---|---|
| Split conformal | 0,8991 | 0,8991 | 0,0 point |
| CQR | 0,8955 | 0,8955 | 0,0 point |

Les deux implémentations donnent des intervalles identiques au trajet près : MAPIE prend le
quantile des scores au niveau $(1-\alpha)(1 + 1/n)$, arrondi à l'observation supérieure, ce qui
désigne le même rang $\lceil (n+1)(1-\alpha) \rceil$ que notre formule. L'exigence (écart < 0,5 point) est satisfaite. Un test le vérifie sur données
synthétiques (`tests/conformal/test_validity.py`).

## 4.8 Bonus : intervalles multi-segments (trajet avec correspondance)

Quand aucune ligne directe ne relie deux arrêts, l'application propose des trajets en deux
tronçons : ligne A jusqu'à un arrêt commun, puis ligne B. Il faut propager l'incertitude des deux
tronçons sans perdre la garantie de couverture.

**Construction.** Chaque tronçon $k \in \{1, 2\}$ reçoit un intervalle conforme $[\ell_k, u_k]$
au niveau $1 - \alpha/2$ (CQR, même modèle que pour un trajet direct). Le second tronçon part à
$t_0 + \hat q_{0{,}5,1} + w$, où $w = 5$ min est une marge d'attente fixe à la correspondance.
L'intervalle du trajet complet est

$$C = [\,\ell_1 + \ell_2 + w\;;\; u_1 + u_2 + w\,].$$

**Garantie.** Si $D_1 \in [\ell_1, u_1]$ et $D_2 \in [\ell_2, u_2]$, alors $D_1 + D_2 + w \in C$.
Par l'inégalité de Bonferroni (borne de l'union),

$$P(D_1 + D_2 + w \notin C) \le P(D_1 \notin [\ell_1,u_1]) + P(D_2 \notin [\ell_2,u_2]) \le \tfrac{\alpha}{2} + \tfrac{\alpha}{2} = \alpha.$$

La borne ne suppose **pas** l'indépendance des tronçons : elle reste vraie si un embouteillage
ralentit les deux à la fois, cas fréquent à Dakar. Elle suppose que l'attente réelle ne dépasse pas
$w$ : c'est une limite (section 8), car l'attente dépend des fréquences, absentes des données.

**Prix.** Chaque tronçon est calibré plus haut (95 % au lieu de 90 %), donc l'intervalle global est
conservateur : sa couverture réelle dépasse souvent 90 %. Additionner deux intervalles à 90 % serait
faux : la garantie tomberait à 80 %.

**Vérification.** `tests/test_journeys.py` contrôle le niveau par tronçon, l'addition des bornes, le
choix de l'arrêt de correspondance (celui qui minimise le nombre total d'arrêts) et, par simulation
Monte-Carlo de deux tronçons **corrélés**, que la couverture du trajet complet reste $\ge 1-\alpha$.
Les trajets avec correspondance sont servis par `POST /journeys` (section 6.3) ; quand une ligne
directe existe, une correspondance n'est proposée que si sa borne haute ne dépasse pas 1,25 fois
celle du meilleur trajet direct.
