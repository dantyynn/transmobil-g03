# 10. Déclaration des assistants IA

*Exigée par le cahier des charges (« les assistants IA de code sont autorisés mais déclarés dans
le rapport »).*

## 10.1 Étudiant A — Danty Thiane NDOUR

**Outil** : Claude Code (modèle Claude Opus 5.5, Anthropic), en ligne de commande. Les commits
auxquels il a contribué portent la mention `Co-Authored-By: Claude` dans l'historique Git, ce qui
permet de les retrouver.

**Usages** :
- écriture et refactorisation de code : pipeline, modèles quantiles, simulateur, API, tableau de
  bord, Docker, script de rejeu ;
- écriture de tests unitaires et d'intégration ;
- relecture de résultats et recherche de défauts (par exemple la règle de choix de γ, corrigée
  après le rejeu) ;
- rédaction de premiers jets : revues de sprint, fiches, chapitres A du présent rapport ;
- commandes Git et préparation des pull requests.
- fin de la partie B, reprise par A en accord avec B le 19/12 faute de temps : fournisseur Claude,
  40 scénarios et script d'évaluation de l'agent (T23), expérience de validité et comparaison
  MAPIE (T18), corrections de la boucle d'agent, rédaction des chapitres 4 et 5. B relit ce code
  et ces chapitres avant l'oral.

**Ce qui n'a pas été délégué** : les choix de modélisation (log(durée), indicateur
`traffic_missing`, choix du modèle servi sur août), les décisions de binôme et la validation des
chiffres, qui proviennent tous de `metrics.json`, de `docs/metrics_details.json` ou des sorties du
rejeu, jamais d'une génération de texte.

**Vérification** : tout code proposé a été exécuté et testé (suite pytest, couverture > 80 %) avant
d'être poussé ; chaque chiffre du rapport a été recoupé avec les fichiers produits par le pipeline.
Conformément au cahier des charges, A doit pouvoir expliquer et modifier en direct chaque ligne
rendue lors de l'oral individuel.

## 10.2 Étudiant B — Mouhamadou Gueram DIAGNE

Le code de B présent au 18/12 (calibration conforme T14, T16, T17 ; schémas des outils T04 ;
squelette d'agent T15 ; fournisseur Ollama) a été écrit par B. La fin de sa partie a été reprise
par A avec Claude Code, en accord avec B (section 10.1) : ces commits portent la mention
`Co-Authored-By: Claude` et sont signés par A dans l'historique.

Le 20/12, A a aussi fait, avec Claude Code : la fiche de lecture ACI (T02 de B), relue par le
binôme ; les corrections de robustesse de l'agent face au modèle local (section 8.6) ;
l'évaluation des 40 scénarios avec Ollama. B relit ce travail et doit pouvoir l'expliquer à l'oral,
comme l'exige le cahier des charges.

## 10.3 LLM utilisés par le produit

Les modèles de langage appelés **par l'agent** (modèle API et modèle local Ollama) font partie du
système livré, pas de l'assistance au développement : ils sont décrits au chapitre 5.
