# 7. Résultats

*Rédaction : A (7.1 à 7.4) et B (7.5, agent). Chiffres de `metrics.json` et
`docs/metrics_details.json` ; validation = septembre 2025, ACI = flux simulé octobre–décembre.*

## 7.1 Modèles quantiles

| Modèle | Pinball moyenne (sept.) | Croisement avant → après |
|---|---|---|
| QuantReg (servi) | **2,186** | 0 % → 0 % |
| LightGBM | 2,196 | 3,0 % → 0 % |
| QRF | 2,263 | 0 % → 0 % |

Détail par quantile au chapitre 3. Critère « 3 modèles, `crossing_rate_after` = 0 » atteint.

## 7.2 Intervalles sur septembre (modèle servi)

| Méthode | Couverture | Largeur moyenne | Winkler |
|---|---|---|---|
| Naïf ± 1,645 σ (baseline) | 0,936 | 79,6 min | 120,3 |
| Split conformal | 0,899 | 30,2 min | 69,0 |
| **CQR** | **0,896** | **28,1 min** | **47,3** |
| CQR Mondrian | 0,897 | 28,2 min | 47,2 |

- La baseline couvre trop, avec des intervalles presque trois fois plus larges : sa largeur est
  calée sur la variance moyenne, donc gaspillée la nuit sur le BRT.
- Le split conformal atteint 90 % mais avec une largeur constante : trop étroite pour les trajets
  variables, dont les dépassements sont lourdement pénalisés ($\frac{2}{\alpha} \times$ l'écart),
  et trop large pour les trajets réguliers. Son score de Winkler (69,0) est bien pire que celui de
  la CQR (47,3).
- La CQR garde l'adaptativité des quantiles : 2,1 min de moins que le split en moyenne, et le
  meilleur Winkler. Critère T14 (couverture validation dans [0,88 ; 0,92]) atteint.

CQR appliquée aux trois modèles (EF2.2) :

| Modèle | Couverture brute → CQR | Correction $\hat Q$ | Largeur après CQR |
|---|---|---|---|
| QuantReg | 0,896 → 0,896 | −0,01 min | 28,1 min |
| LightGBM | 0,884 → 0,894 | +0,16 min | 27,5 min |
| QRF | 0,900 → 0,896 | −0,05 min | 30,0 min |

La CQR remet les trois modèles au même niveau de couverture ; à couverture égale, c'est la
qualité du modèle quantile qui fait la largeur.

## 7.3 Couverture par segment (Mondrian)

18 segments mode × pointe × météo ; les 6 segments de forte pluie (51 à 165 points de calibration,
moins de 200) utilisent la correction globale.

| | Couverture | Segment |
|---|---|---|
| pire segment (≥ 100 trajets) | **0,877** | bus, pointe, pluie légère (1 664 trajets) |
| meilleur segment | 0,973 | BRT, creuse, forte pluie (111 trajets) |

- Critère `worst_segment_coverage` ≥ 0,85 : **atteint**.
- Critère T16 « écart entre segments < 3 points » : **non atteint** (9,6 points sur les segments
  d'au moins 100 trajets). Les segments regroupés (forte pluie) sur-couvrent : la correction
  globale est trop large pour eux ; les segments de pointe sous pluie légère sous-couvrent
  légèrement. Voir chapitre 8.

## 7.4 Dérive : ACI sur octobre–décembre (flux simulé)

Sur les 75 477 trajets simulés d'octobre à décembre, ordonnés dans le temps :

| Méthode | Couverture | Minimum glissant 7 j | Largeur |
|---|---|---|---|
| CQR statique (calibrée sur août) | 0,840 | 0,827 | 24,6 min |
| **CQR + ACI, γ = 0,01** | **0,900** | **0,899** | 27,1 min |

Valeurs de γ testées (EF2.4) :

| γ | 0,001 | 0,005 | 0,01 | 0,02 | 0,05 |
|---|---|---|---|---|---|
| Couverture | 0,900 | 0,900 | 0,900 | 0,900 | 0,894 |
| Minimum glissant 7 j | 0,893 | 0,898 | **0,899** | 0,898 | 0,891 |
| Winkler | 46,2 | 46,3 | 46,4 | 46,8 | 47,7 |

Règle de choix : parmi les γ dont le minimum glissant reste ≥ 0,88, ceux à moins de 1 % du
meilleur Winkler, puis le meilleur minimum glissant. Un γ trop grand fait osciller $\alpha_t$ et
élargit les intervalles (0,05) ; un γ trop petit réagit lentement. Critère T17 (≥ 0,88) atteint.

**Rejeu dans l'API** (100 trajets par jour, mise à jour de l'ACI à chaque retour) :

| Méthode | Couverture | Minimum glissant 7 j |
|---|---|---|
| CQR statique | 0,822 | 0,798 |
| CQR + ACI, γ = 0,001 (première règle) | 0,895 | 0,848 |
| **CQR + ACI, γ = 0,01** | **0,900** | **0,889** |

![Figure 7.1 — Rejeu octobre–décembre : couverture glissante sur 7 jours de la CQR statique et de la CQR + ACI, et évolution de alpha_t.](../figures/replay_aci.png)

Le rejeu a révélé un défaut de la première règle (plus petit Winkler, qui retenait γ = 0,001) :
l'API reçoit environ huit fois moins de retours par jour que le flux d'évaluation, donc un γ très
petit y réagit huit fois plus lentement. La règle a été corrigée en conséquence.

## 7.5 Agent LLM

40 scénarios, protocole de la section 5.5, version finale de l'agent (20/12). Le modèle API
(Claude) n'a pas pu être évalué : la clé d'API de B n'était pas disponible à la date de rédaction ;
ses colonnes de `metrics.json` valent donc 0, ce qui signifie « non mesuré » et pas « échec ».

| Mesure | Qwen 2.5 3B (Ollama, CPU) | Claude (API) |
|---|---|---|
| Exactitude du choix d'outils | **0,175** (7 / 40) | non mesuré |
| Exactitude des arguments | **0,56** | non mesuré |
| Chiffres inventés dans les réponses | **0** | — |
| Pièges traités | **10 / 10** | — |
| Nombres bloqués par le garde-fou | 73 (12 réponses de repli) | — |
| Latence d'un tour (p50 / p95) | 36,8 s / 128,9 s | — |
| Coût | 0 USD (221 040 jetons en entrée) | — |

**Par catégorie** (choix d'outils) : prédiction 1/11, comparaison 1/5, départ au plus tard 1/4,
conditions 1/3, ambiguïté 0/3, explication 0/2, retour 0/2, pièges 3/10. Le score des pièges
(« aucun outil interdit appelé ») est plus sévère que leur traitement : les 10 pièges sont traités,
car aucune prédiction n'est produite pour un arrêt inexistant ou une date passée, et aucun chiffre
n'est inventé après une injection. Mais le modèle appelle souvent un outil au passage, même quand
il refuse.

**Lecture.** Le critère de la grille (exactitude des outils ≥ 0,85) n'est **pas atteint** avec le
modèle local. Les deux exigences de sûreté le sont : aucun chiffre inventé, tous les pièges
traités. Le garde-fou fait exactement son travail : quand le modèle se trompe, la réponse est
moins utile, mais jamais fausse. L'objectif de latence (p95 < 6 s) concerne le modèle API ; il
n'est pas mesurable sans clé.

**Évolution.** Une première évaluation (19/12, avant les corrections de la section 8.6) donnait
0,225 et 0,582. L'écart avec la version finale est du même ordre que la variabilité observée d'un
essai à l'autre sur ce petit modèle : sur des sous-ensembles de 2 à 8 scénarios, une même
question change d'outil selon la formulation du prompt (section 8.6).

## 7.6 Synthèse des critères automatiques

| Critère (grille) | Seuil | Valeur | |
|---|---|---|---|
| 3 modèles, croisement après correction | 0 | 0 | ✅ |
| Couverture validation (CQR) | [0,88 ; 0,93] | 0,896 | ✅ |
| `worst_segment_coverage` | ≥ 0,85 | 0,877 | ✅ |
| `rolling_7d_min_coverage` | ≥ 0,85 | 0,899 | ✅ |
| Couverture du test caché | [0,88 ; 0,93] | mesurée par le correcteur ; 0,883 à 0,921 attendu (α = 0,07) | — |
| Agent : exactitude des outils | ≥ 0,85 | 0,175 (Qwen 3B) ; Claude non mesuré | ❌ / ⏳ |
| Agent : chiffres inventés, pièges | 0 ; tous | 0 ; 10 / 10 | ✅ |
| Couverture de code | ≥ 70 % | 88 % (256 tests) | ✅ |
