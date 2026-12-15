# Rapport technique — TransMobil G03

Un fichier par chapitre, pour que A et B rédigent en parallèle sans conflit. Le PDF final
(20 à 30 pages, exigé par le cahier des charges) est assemblé à partir de ces fichiers.

| Fichier | Chapitre | Rédaction | État |
|---|---|---|---|
| `00_resume.md` | Résumé | A + B | brouillon A |
| `01_introduction.md` | Problème, objectifs, architecture | A + B | brouillon A |
| `02_donnees.md` | Données, propriétés, découpage, simulateur | A | rédigé |
| `03_regression_quantile.md` | Perte pinball, 3 modèles, croisement | A | rédigé |
| `04_prediction_conforme.md` | Split, CQR, Mondrian, ACI, validité, MAPIE | **B** | squelette |
| `05_agent.md` | Agent LLM, 7 outils, fournisseurs, 40 scénarios | **B** | squelette |
| `06_service.md` | Pipeline, API, base, explications, tableau de bord, Docker, rejeu | A | rédigé |
| `07_resultats.md` | Résultats chiffrés (metrics.json, rejeu) | A + B | partie A rédigée |
| `08_limites.md` | Échecs, limites, pistes | A + B | partie A rédigée |
| `09_journal_sprints.md` | Journal des sprints | A + B | brouillon |
| `10_assistants_ia.md` | Déclaration des assistants IA | A + B | brouillon |
| `11_references.md` | Références | A + B | rédigé |

Formules en LaTeX (`$...$`), rendues par GitHub. Chiffres : ceux de `metrics.json` et
`docs/metrics_details.json` ; les mettre à jour si le pipeline est relancé.
