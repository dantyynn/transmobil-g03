# 4. Prédiction conforme

*Rédaction : étudiant B (Mouhamadou Gueram DIAGNE). Squelette préparé par A : les chiffres sont
déjà au chapitre 7 ; il reste à rédiger la méthode et les choix.*

## 4.1 Principe et hypothèse d'échangeabilité
*À rédiger (B).*

## 4.2 Split conformal (EF2.1)
*À rédiger (B).* Score $|y - \hat q_{0{,}5}(x)|$ ; dans le code, obtenu via `calibrate_cqr` sur
l'intervalle $[\hat q_{0{,}5}, \hat q_{0{,}5}]$ (voir 6.2).

## 4.3 CQR (EF2.2)
*À rédiger (B).* Rappel de l'Annexe B :

$$E_i = \max\big(\hat q_{\alpha/2}(X_i) - Y_i,\; Y_i - \hat q_{1-\alpha/2}(X_i)\big), \qquad \hat Q = E_{(\lceil (n+1)(1-\alpha) \rceil)},$$

$$C(x) = \big[\hat q_{\alpha/2}(x) - \hat Q,\; \hat q_{1-\alpha/2}(x) + \hat Q\big].$$

Implémentation : `src/transmobil/conformal/cqr.py` (correction infinie si le rang dépasse $n$,
intervalle vide si la correction négative dépasse la demi-largeur).

## 4.4 CQR Mondrian (EF2.3)
*À rédiger (B).* Segments mode × pointe (7 h, 8 h, 17 h–19 h) × météo ; segments de moins de 200
points de calibration ramenés à la correction globale.

## 4.5 ACI (EF2.4)
*À rédiger (B).* Annexe D : $\alpha_{t+1} = \alpha_t + \gamma\,(\alpha - \mathrm{err}_t)$, avec
$\alpha_t$ borné dans $[0{,}01 ; 0{,}99]$. Choix de γ : section 7.4.

## 4.6 Expérience de validité : 100 tirages et loi Beta (EF2.6)
*À faire et rédiger (B).* Annexe E : couverture $\sim \mathrm{Beta}(n + 1 - l,\, l)$,
$l = \lfloor (n+1)\,\alpha \rfloor$.

## 4.7 Comparaison avec MAPIE (EF2.5)
*À faire et rédiger (B)* — écart de couverture attendu < 0,5 point.
