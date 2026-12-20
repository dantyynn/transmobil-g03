# 10. Déclaration des assistants IA

*Exigée par le cahier des charges : « les assistants IA de code sont autorisés mais déclarés dans
le rapport ».*

## 10.1 Outil utilisé

Claude Code (modèle Claude Opus 5.5, Anthropic), en ligne de commande. Les commits auxquels il a
contribué portent la mention `Co-Authored-By: Claude` dans l'historique Git.

## 10.2 Usages

- écriture et refactorisation de code (pipeline, modèles, calibration, API, agent, tableau de bord,
  application web, Docker) ;
- écriture de tests unitaires et d'intégration ;
- recherche de défauts et relecture de résultats (par exemple la règle de choix de γ, corrigée
  après le rejeu) ;
- premiers jets de documentation : revues de sprint, fiches de lecture, chapitres du rapport ;
- commandes Git et préparation des pull requests.

## 10.3 Ce qui relève du binôme

- les choix de modélisation (log(durée), indicateur `traffic_missing`, modèle servi choisi sur
  août, γ, niveau du test caché) et l'architecture de l'agent (outils, garde-fou) ;
- la validation des chiffres : tous proviennent de `metrics.json`, de `docs/metrics_details.json`
  ou des sorties du rejeu, jamais d'une génération de texte ;
- la vérification : tout code a été exécuté et testé (256 tests, couverture 88 %) avant d'être
  poussé, et chaque chiffre du rapport a été recoupé avec les fichiers du pipeline.

Conformément au cahier des charges, chaque étudiant doit pouvoir expliquer et modifier en direct
chaque ligne de sa partie lors de l'oral individuel.

## 10.4 LLM utilisés par le produit

Les modèles de langage appelés **par l'agent** (modèle API et modèle local Ollama) font partie du
système livré, pas de l'assistance au développement : ils sont décrits au chapitre 5.
