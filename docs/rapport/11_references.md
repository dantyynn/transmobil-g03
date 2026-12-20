# 11. Références

## 11.1 Articles et ouvrages

**Régression quantile**

- Koenker, R. et Bassett, G. (1978). Regression Quantiles. *Econometrica*, 46(1), 33–50.
- Koenker, R. (2005). *Quantile Regression*. Cambridge University Press.
- Meinshausen, N. (2006). Quantile Regression Forests. *Journal of Machine Learning Research*, 7,
  983–999.
- Chernozhukov, V., Fernández-Val, I. et Galichon, A. (2010). Quantile and Probability Curves
  Without Crossing. *Econometrica*, 78(3), 1093–1125.
- Ke, G. et al. (2017). LightGBM: A Highly Efficient Gradient Boosting Decision Tree. *Advances in
  Neural Information Processing Systems* 30.
- Akiba, T., Sano, S., Yanase, T., Ohta, T. et Koyama, M. (2019). Optuna: A Next-generation
  Hyperparameter Optimization Framework. *KDD 2019*.

**Prédiction conforme**

- Vovk, V., Gammerman, A. et Shafer, G. (2005). *Algorithmic Learning in a Random World*.
  Springer. (Prédiction conforme, version Mondrian.)
- Vovk, V. (2012). Conditional Validity of Inductive Conformal Predictors. *Proceedings of the
  Asian Conference on Machine Learning*, PMLR 25, 475–490. (Loi Beta de la couverture, EF2.6.)
- Lei, J., G'Sell, M., Rinaldo, A., Tibshirani, R. J. et Wasserman, L. (2018). Distribution-Free
  Predictive Inference for Regression. *Journal of the American Statistical Association*,
  113(523), 1094–1111. (Split conformal.)
- Romano, Y., Patterson, E. et Candès, E. (2019). Conformalized Quantile Regression. *Advances in
  Neural Information Processing Systems* 32. (Fiche de lecture : `docs/fiche_lecture_CQR.md`.)
- Gibbs, I. et Candès, E. (2021). Adaptive Conformal Inference Under Distribution Shift.
  *Advances in Neural Information Processing Systems* 34.
- Angelopoulos, A. N. et Bates, S. (2023). Conformal Prediction: A Gentle Introduction.
  *Foundations and Trends in Machine Learning*, 16(4), 494–591.
- Taquet, V., Blot, V., Morzadec, T., Lacombe, L. et Brunel, N. (2022). MAPIE: an open-source
  library for distribution-free uncertainty quantification. arXiv:2207.12274.

**Évaluation et explications**

- Winkler, R. L. (1972). A Decision-Theoretic Approach to Interval Estimation. *Journal of the
  American Statistical Association*, 67(337), 187–191.
- Gneiting, T. et Raftery, A. E. (2007). Strictly Proper Scoring Rules, Prediction, and
  Estimation. *Journal of the American Statistical Association*, 102(477), 359–378.
- Lundberg, S. M. et Lee, S.-I. (2017). A Unified Approach to Interpreting Model Predictions.
  *Advances in Neural Information Processing Systems* 30.

**Agent et function calling**

- Yao, S., Zhao, J., Yu, D., Du, N., Shafran, I., Narasimhan, K. et Cao, Y. (2023). ReAct:
  Synergizing Reasoning and Acting in Language Models. *ICLR 2023*. arXiv:2210.03629.
- Schick, T., Dwivedi-Yu, J., Dessì, R., Raileanu, R., Lomeli, M., Zettlemoyer, L., Cancedda, N.
  et Scialom, T. (2023). Toolformer: Language Models Can Teach Themselves to Use Tools.
  *Advances in Neural Information Processing Systems* 36. arXiv:2302.04761.
- Qwen Team (2024). Qwen2.5 Technical Report. arXiv:2412.15115.
- Anthropic. Documentation de l'API Claude, utilisation d'outils (*tool use*).
  https://docs.anthropic.com
- Ollama. Documentation de l'API REST (`/api/chat`, appels d'outils). https://github.com/ollama/ollama

## 11.2 Documents du projet

- Cahier des charges — TransMobil SA, prédiction fiable des durées de trajet (module Expert IA et
  LLM), décembre 2026.
- Jeu de données `transmobil_dataset` fourni avec le cahier des charges.

## 11.3 Bibliothèques hors de la liste autorisée

Le cahier des charges demande de justifier toute bibliothèque absente de sa liste. Aucune ne sert
à la modélisation ni à la calibration, qui reposent uniquement sur des bibliothèques autorisées.

| Bibliothèque | Usage | Justification |
|---|---|---|
| `pyarrow` | lecture et écriture parquet (`data/loading.py`) | moteur parquet de pandas |
| `pyyaml` | lecture de `config/simulator.yaml` | fichier YAML imposé par l'arborescence |
| `joblib` | sauvegarde des modèles entraînés | dépendance de scikit-learn, format standard |
| `uvicorn` | serveur de l'API | serveur ASGI nécessaire pour exécuter FastAPI |
| `httpx` | tests de l'API, appels du tableau de bord et du rejeu vers l'API | requis par le client de test de FastAPI |
| `altair` | graphiques du tableau de bord | dépendance de Streamlit, utilisée par ses graphiques |
| `matplotlib` | figures du rapport (analyse exploratoire, rejeu) | figures statiques, hors du service |
| `pypandoc_binary` | assemblage du rapport PDF (`docs/rapport/build_pdf.py`) | outil de documentation, hors service |
| `pytest`, `pytest-cov`, `ruff`, `mypy` | tests, couverture, style, typage | outils de développement, non livrés dans le service |
| Leaflet 1.9 (JavaScript, chargé par CDN) | carte de l'application web | bibliothèque de cartographie libre (BSD), aucune bibliothèque Python ne s'exécute dans un navigateur |
| Tuiles OpenStreetMap | fond de carte | données libres (ODbL), attribution affichée sur la carte |
| Polices Google Fonts (Inter, Bricolage Grotesque) | typographie de l'application web | licence libre (OFL), affichage seulement |
| `anthropic`, client HTTP d'Ollama | fournisseurs de l'agent | « SDK du fournisseur LLM » autorisé ; Ollama est appelé par la bibliothèque standard (`urllib`) |
