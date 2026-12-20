# Résumé

*Chiffres de `metrics.json` (validation = septembre 2025) et du rejeu octobre–décembre.*

TransMobil SA annonce aujourd'hui une durée unique par trajet, souvent fausse de 15 à 40 minutes
en pointe. Nous la remplaçons par un **intervalle à 90 %** dont la couverture est garantie, et par
un assistant conversationnel qui ne cite que des chiffres obtenus par ses outils.

**Méthodes.** Trois modèles de régression quantile entraînés avec la perte pinball sur log(durée) :
régression linéaire (QuantReg), LightGBM réglé par Optuna, forêt de quantiles. Le croisement des
quantiles est corrigé par réarrangement. Les quantiles sont ensuite calibrés par prédiction
conforme : split conformal, CQR, CQR Mondrian par segment mode × pointe × météo, et ACI pour
suivre la dérive provoquée par l'ouverture d'une ligne BRT en octobre. Un agent LLM à function
calling interroge l'API par sept outils. Le tout est servi par une API FastAPI, une base SQLite,
un tableau de bord Streamlit, une application web et Docker Compose. En bonus, les trajets avec
correspondance reçoivent un intervalle à deux tronçons, garanti par l'inégalité de Bonferroni.

**Résultats.** Sur septembre, la CQR couvre 89,6 % des trajets avec des intervalles de 28,1 min en
moyenne, contre 79,6 min pour la baseline naïve (93,6 %) ; son score de Winkler (47,3) est le
meilleur des quatre méthodes. Le pire segment Mondrian d'au moins 100 trajets est couvert à 87,7 %.
Sur le flux simulé d'octobre à décembre, une CQR statique tombe à 84,0 % ; la CQR + ACI
(γ = 0,01) remonte à 90,0 %, avec un minimum glissant sur 7 jours de 89,9 %. Rejoué dans l'API,
l'ACI tient 90,0 % (minimum glissant 88,9 %) contre 82,2 % sans adaptation.
Sur le test caché (76 129 trajets), sans durées réelles ni ligne nouvelle repérable, le niveau est porté à α = 0,07 partout : 88,3 % de couverture attendue si la dérive ressemble à notre simulation, 92,1 % sans dérive (la couverture réelle est mesurée par le correcteur). Sur 40 scénarios, dont 10 pièges, l'agent n'invente aucun chiffre et traite les 10 pièges ; avec le modèle local Qwen 2.5 3B, il ne choisit le bon outil que dans 17,5 % des cas (seuil : 85 %), et le modèle API n'a pas pu être évalué faute de clé.

**Limites.** L'écart de couverture entre segments (9,6 points) dépasse l'objectif de 3 points ;
l'ACI global tient 90 % en moyenne en compensant un BRT sur-couvert par des bus et minibus sous
90 % ; sur le test caché, la dérive n'est visible dans aucune variable : le niveau est choisi pour tenir avec ou sans dérive, d'après notre simulateur ; un modèle local de 3 milliards de paramètres ne suffit pas pour un function calling fiable (chapitre 8).
