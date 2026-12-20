# Fiche de lecture : Adaptive Conformal Inference (ACI)

**Gibbs, Candès (2021).** *Adaptive Conformal Inference Under Distribution Shift.* NeurIPS 34.
Fiche de l'étudiant B (Mouhamadou Gueram DIAGNE), tâche T02. Rédaction assistée par IA,
déclarée dans le rapport, puis relue par le binôme.

## Le problème
La prédiction conforme (split, CQR) garantit 1 − α de couverture **si les données sont
échangeables** : le futur ressemble au passé de calibration. Une série temporelle avec une
dérive casse cette hypothèse. Chez TransMobil, c'est l'ouverture d'une nouvelle ligne BRT en
octobre, avec des événements comme le Magal ou la Tabaski. Calibrée en août, la CQR ne garantit
alors plus rien : sur le flux octobre–décembre, elle tombe à **0,840** de couverture, et sa
couverture glissante sur 7 jours descend à **0,827**.

Réentraîner ou recalibrer en continu coûte cher et réagit en retard. L'ACI corrige plutôt le
**niveau** α utilisé par l'intervalle, en ligne, à partir des erreurs observées.

## La méthode
On garde le prédicteur conforme : modèle quantile et scores de calibration. Seul le niveau
effectif α_t change à chaque observation.

1. Au temps t, on émet l'intervalle C_t(x_t) construit au niveau **α_t** (au lieu de α).
2. On observe la vraie durée y_t et l'erreur **err_t = 1 si y_t ∉ C_t(x_t)**, sinon 0.
3. Mise à jour :

   **α_{t+1} = α_t + γ (α − err_t)**

- Si l'intervalle a raté (err_t = 1), α_t baisse de γ(1 − α) : l'intervalle suivant est **plus large**.
- S'il a couvert (err_t = 0), α_t monte de γα : l'intervalle suivant est un peu **plus étroit**.
- À l'équilibre, la fréquence des ratés vaut α : les deux mouvements se compensent.

γ est le **pas d'apprentissage** : grand, l'ACI réagit vite mais oscille ; petit, elle est
stable mais lente.

## La garantie
Elle ne demande **aucune hypothèse** sur les données, même adverses. Pour tout γ > 0 et tout T :

  | (1/T) Σ_{t=1..T} err_t − α |  ≤  ( max(α_1, 1 − α_1) + γ ) / (γ T)

- Le taux de ratés moyen converge vers α : la couverture **en moyenne sur le temps** tend vers 1 − α.
- La preuve tient en une ligne : α_t reste borné (dans [−γ, 1 + γ]), et la somme des
  mises à jour, qui vaut γ Σ (α − err_t), est donc bornée elle aussi.
- C'est une garantie **à long terme**, pas une garantie à chaque instant : sur une courte
  fenêtre juste après une rupture, la couverture peut baisser avant que α_t ne s'ajuste.
- Cas limites : si α_t < 0, l'intervalle est infini (tout est couvert) ; si α_t > 1, il est
  vide. Les deux cas restent compatibles avec la garantie.

## Ce que ça donne chez TransMobil
Flux octobre–décembre (75 477 trajets, avec la dérive), base CQR (QuantReg), α = 0,10.
Au moins trois valeurs de γ sont testées, comme l'exige EF2.4 :

| γ | Couverture | Couverture glissante 7 j (min) | Largeur moyenne | Intervalles vides |
|---|---|---|---|---|
| CQR statique | 0,840 | 0,827 | 24,6 min | 0 |
| 0,001 | 0,900 | 0,893 | 26,7 min | 0 |
| 0,005 | 0,900 | 0,898 | 26,8 min | 0 |
| **0,01 (retenu)** | **0,900** | **0,899** | 27,1 min | 0 |
| 0,02 | 0,900 | 0,898 | 27,7 min | 1 |
| 0,05 | 0,894 | 0,891 | 28,8 min | 31 |

**Choix γ = 0,01** : meilleure couverture glissante au pire moment (0,899 ≥ 0,85 exigé),
sans intervalle vide. Au-delà, α_t oscille et dépasse parfois 1, ce qui produit des
intervalles vides. En dessous, l'adaptation est plus lente juste après la rupture.

Dans le service, chaque POST /feedback met à jour α_t. Le script de rejeu injecte les mois
10 à 12 jour par jour, et la page Supervision affiche α_t, qui vaut environ 0,07 en fin de
flux.

## Limites
- La garantie est **marginale dans le temps** : elle ne dit rien d'un segment précis, d'où
  la combinaison avec Mondrian, une valeur de α_t par segment.
- Elle demande la **vraie durée** pour mettre à jour α_t. Sans retours d'usagers, il n'y a pas
  d'adaptation.
- Elle corrige la couverture, pas le modèle : si la dérive dure, il faut aussi réentraîner,
  sinon les intervalles restent larges.
- Le choix de γ est un compromis. Le papier propose d'agréger plusieurs γ (variante
  DtACI) pour éviter de le choisir à la main.

## Questions à savoir traiter à l'oral
1. Pourquoi α_t baisse-t-il après un raté ? Un α plus petit, c'est un quantile plus haut, donc un intervalle plus large.
2. Que vaut la couverture si γ est très grand ? Elle reste juste en moyenne, mais α_t oscille et donne des intervalles vides ou infinis.
3. L'ACI remplace-t-elle la CQR ? Non : elle se place au-dessus, et la CQR fournit les scores.
4. Pourquoi ne pas simplement recalibrer chaque jour ? On peut, mais on réagit avec un jour de retard et sans garantie. L'ACI réagit à chaque observation, avec une borne explicite.
