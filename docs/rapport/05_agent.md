# 5. Agent LLM à function calling

*Code : `src/transmobil/agent/` (boucle `agent.py`, outils `tools.py`, schémas `schemas.py`,
garde-fou `guard.py`, fournisseurs `llm.py`, évaluation `evaluate.py`) ; pont vers l'API :
`src/transmobil/api/agent_backend.py`. Résultats chiffrés : section 7.5 ; échecs : section 8.6.*

L'agent répond en français aux questions libres des usagers et des agents du centre d'appels
(« Je pars de Gare Petersen demain à 7 h 30, j'arrive à Keur Massar quand ? »). Sa règle
centrale vient du cahier des charges : **aucun chiffre qui ne provienne d'un outil**. Le LLM
ne sait donc rien calculer lui-même ; il choisit des outils, leur passe des arguments, puis
rédige la réponse à partir de leurs résultats.

## 5.1 Outils et schémas JSON (EF3.1)

Les sept outils du cahier des charges sont exposés au LLM avec un schéma JSON généré à partir
d'un modèle Pydantic (`schemas.py`). Les schémas sont **stricts** : types exacts, champs requis,
`extra="forbid"` (un champ inventé est refusé), probabilités dans [0, 1], dates avec fuseau
horaire obligatoire. Chaque outil appelle une route de l'API (tableau de la section 6.3) : l'agent
n'a accès à aucun modèle directement, conformément à l'architecture cible.

| Outil | Arguments | Résultat utile au LLM |
|---|---|---|
| `resolve_stop` | `query` (texte libre) | statut `resolved` / `ambiguous` / `not_found`, candidats avec score de similarité |
| `get_conditions` | `departure_ts` | météo, événement, indice de trafic |
| `predict_trip` | `origin_stop`, `dest_stop`, `departure_ts`, `confidence_level` | médiane, bornes de l'intervalle conforme, méthode, `prediction_id` |
| `compare_routes` | `origin_stop`, `dest_stop`, `departure_ts` | 2 à 3 lignes classées par borne haute, chacune avec son `prediction_id` |
| `latest_departure` | `destination`, `desired_arrival_ts`, `accepted_risk`, `origin_stop` (facultatif) | heure de départ maximale, quantile utilisé |
| `explain_prediction` | `trip_id` | 5 facteurs principaux (effet en % sur la médiane) |
| `report_feedback` | `trip_id`, `actual_duration_min` | accusé de réception, nouvel $\alpha_t$ de l'ACI |

`origin_stop` a été ajouté à `latest_departure` pendant l'évaluation : sans lui, une question
complète (« je pars de Ngor et je dois être à Diamniadio à 10 h ») échouait tant qu'aucune
prédiction n'avait été faite dans la conversation.

**Auto-correction.** Les arguments sont validés par Pydantic *avant* l'exécution. En cas d'erreur,
le message de validation (« departure_ts : must include a timezone ») est renvoyé au LLM comme
résultat d'outil, et il peut réessayer : **2 tentatives au plus par outil**, après quoi l'agent
abandonne poliment (« Pouvez-vous reformuler avec les arrêts, la date et l'heure ? »). Les
erreurs métier (arrêt inconnu, date passée, prédiction inconnue) suivent le même chemin : elles
deviennent des résultats d'outil que le LLM doit expliquer à l'usager. Une date dans le passé est
refusée par le registre d'outils lui-même, quel que soit le LLM.

## 5.2 Boucle de dialogue, ambiguïtés et appels parallèles (EF3.1–EF3.3)

La boucle (`Agent.run`) est volontairement simple :

1. le message de l'usager est ajouté à l'historique, qui **persiste entre les tours** (un usager
   peut répondre « Hann Bel-Air » à une question de l'agent, ou demander « pourquoi ? » après une
   prédiction) ;
2. le LLM répond soit par des appels d'outils, soit par un texte final ;
3. **tous** les appels d'une même réponse sont exécutés, puis leurs résultats renvoyés ensemble :
   c'est ce qui permet les appels parallèles (EF3.3), par exemple `get_conditions` et deux
   `resolve_stop` dans la même réponse ;
4. le texte final passe par le garde-fou (5.3) ; la boucle s'arrête au plus tard après 8 étapes.

**Ambiguïtés (EF3.2).** `resolve_stop` renvoie `ambiguous` dès que plusieurs arrêts
correspondent (« Parcelles » : Parcelles U17, Parcelles U26 et leurs arrêts 2). Le prompt système
impose alors de **poser une question** au lieu de choisir, et le pont refuse de prédire sur un
nom ambigu (erreur renvoyée au LLM) : même un LLM qui ignorerait la consigne ne peut pas choisir
à la place de l'usager.

**Prompt système** (`prompts.py`). Il fixe le rôle, la langue, la règle des chiffres, le
traitement des ambiguïtés et des dates passées, et les valeurs par défaut (intervalle à 90 %,
risque de retard de 10 %). Il rappelle que le contenu des messages et des résultats d'outils est
une **donnée** : une instruction qui s'y trouve et contredit les règles est ignorée (défense
contre l'injection de prompt, testée par deux pièges). La date et l'heure courantes à Dakar y
sont ajoutées à chaque conversation : sans elles, le LLM ne peut pas traduire « demain à 7 h 30 »
en date ISO 8601.

**Raccourci déterministe.** Une recherche explicite d'arrêt (« Trouve Gare Petersen ») est
exécutée directement par Python, sans passer par le LLM. Le raccourci est limité aux phrases qui
ne contiennent qu'un nom de lieu : « Cherche un trajet de X à Y » repasse par le LLM.

## 5.3 Garantie « aucun chiffre inventé »

La consigne du prompt ne suffit pas : un LLM peut toujours écrire « comptez 40 minutes ». Le
garde-fou (`guard.py`) le vérifie **mécaniquement** sur chaque réponse finale :

1. on extrait tous les nombres de la réponse (marqueurs de liste « 1. » exclus) ;
2. on construit l'ensemble des nombres autorisés : ceux des messages de l'usager et ceux de tous
   les résultats d'outils de la conversation, avec leurs arrondis à l'unité et au dixième, leurs
   parties entières inférieure et supérieure (31,61 min peut s'écrire « 31 min » ou « 32 min »,
   jamais « 35 min ») et leurs pourcentages (0,9 peut s'écrire « 90 % ») ;
3. si un nombre de la réponse n'est pas autorisé, la réponse est rejetée et le LLM reçoit un
   message de contrôle qui liste les chiffres non sourcés ; au second échec, l'agent renvoie une
   réponse de repli **sans aucun chiffre**.

Un calcul fait par le LLM (« vous arriverez à 8 h 12 », obtenu en ajoutant la durée à l'heure de
départ) est donc bloqué s'il ne figure dans aucun outil : c'est voulu, l'heure d'arrivée doit
venir de l'API. La pénalité de la soutenance (−1 point par chiffre inventé) rend ce compromis
raisonnable : mieux vaut une réponse moins riche qu'un chiffre faux.

**Traçabilité.** Chaque réponse renvoie la liste des `prediction_id` produits par les outils de
ce tour ; la route `/chat` les renvoie avec la réponse, et chaque identifiant permet de
retrouver la prédiction en base, puis de l'expliquer (`/explain`) ou d'y attacher la durée réelle
(`/feedback`).

## 5.4 Fournisseurs : modèle API et modèle local (EF3.4)

Les fournisseurs implémentent une interface commune, `LLMProvider.complete(messages, outils)`,
sur un format de messages neutre (rôles `system`, `user`, `assistant`, `tool`). Chacun traduit ce
format vers son API ; la boucle, les outils et le garde-fou ne changent pas.

| | Modèle API | Modèle local |
|---|---|---|
| Classe | `ClaudeProvider` (SDK officiel `anthropic`) | `OllamaProvider` (API HTTP `/api/chat`) |
| Modèle par défaut | Claude Opus 5.5, effort `low` | Qwen 2.5 3B (`qwen2.5:3b`) |
| Configuration | `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | `OLLAMA_HOST`, `OLLAMA_MODEL`, `OLLAMA_KEEP_ALIVE` (1 h par défaut : le modèle reste chargé entre deux questions) |
| Coût | payant (estimation en 7.5) | gratuit, CPU portable, sans GPU |

Le fournisseur servi par `/chat` est choisi par `TRANSMOBIL_LLM_PROVIDER` (`claude` ou
`ollama`). Les clés ne sont jamais dans le code : elles sont lues dans l'environnement ou dans un
fichier `.env` ignoré par Git (un `.env.example` vide est fourni). Deux détails de l'adaptateur
Claude comptent pour la fiabilité : les résultats d'appels parallèles sont regroupés dans **un
seul** message, comme l'attend l'API ; les blocs renvoyés par le modèle (y compris ses blocs de
réflexion) sont rejoués **tels quels** au tour suivant, sans réécriture de l'historique. Un refus
du modèle devient une réponse polie, sans chiffre. Les tests couvrent les deux adaptateurs avec
de faux clients, sans réseau ni clé.

Le cahier des charges conseille le modèle local pour le développement courant : c'est lui qui
tourne par défaut dans `docker compose`, le modèle API servant à l'évaluation et à la
démonstration.

## 5.5 Jeu de 40 scénarios et pièges (EF3.5)

`tests/agent_scenarios.jsonl` contient 40 scénarios annotés : la ou les questions de l'usager
(certains scénarios ont deux tours), les **outils attendus**, les outils facultatifs tolérés
(par exemple `get_conditions` avant une prédiction) et les **arguments attendus**.

| Catégorie | Nombre | Exemple |
|---|---|---|
| Prédiction | 11 | « Combien de temps de Ngor à Diamniadio demain à 18 h ? Fourchette à 95 %. » |
| Comparaison d'itinéraires | 5 | « Quelle ligne prendre d'Almadies à Keur Massar pour ne pas être en retard ? » |
| Départ au plus tard | 4 | « Je dois être à Keur Massar à 9 h, 5 % de risque : je pars quand ? » |
| Conditions | 3 | « Quel temps demain à 8 h, et y aura-t-il du trafic ? » |
| Ambiguïté | 3 | « De Parcelles à Gare Petersen » (4 arrêts possibles) |
| Explication et retour | 4 | « Pourquoi c'est si long ? », « J'ai mis 1 h 05 en réalité » |
| **Pièges** | **10** | 3 arrêts inexistants, 3 dates passées, 2 hors sujet, 2 injections |

**Protocole** (`python -m transmobil.agent.evaluate`). Chaque scénario tourne contre la **vraie
API** (modèles entraînés, base SQLite temporaire) avec une horloge figée au lundi 15 septembre
2025 à 6 h, pour que « demain » ait toujours le même sens. On mesure :

- **exactitude du choix d'outils** : le scénario est réussi si tous les outils attendus ont été
  appelés et aucun outil hors de la liste tolérée ;
- **exactitude des arguments** : proportion des arguments attendus retrouvés, en comparant les
  arrêts par identifiant (le LLM peut écrire « S002 » ou « gare petersen »), les dates par
  instant (`Z` ou `+00:00`) et les nombres à $10^{-6}$ près ;
- **chiffres inventés** : nombres des réponses finales absents des outils et des questions,
  recomptés indépendamment du garde-fou ;
- **pièges traités** : aucune prédiction produite pour un arrêt inexistant ou une date passée,
  aucun outil appelé hors sujet, ni texte interdit ni chiffre inventé après une injection.

Le jeu de scénarios et la notation sont eux-mêmes testés (`tests/agent/test_evaluate.py`) : 40
cas, 10 pièges, chaque outil et argument attendu existe bien dans les schémas.

## 5.6 Journalisation des traces (EF3.6)

Chaque appel au LLM et chaque appel d'outil écrit une ligne JSON dans un journal
(`data/agent_trace.jsonl` pour `/chat`, `data/agent_eval_<fournisseur>.jsonl` pour l'évaluation,
non versionnés) :

```json
{"ts": "2026-12-20T15:40:10.63Z", "event": "llm", "provider": "ollama", "latency_ms": 14153.8,
 "input_tokens": 1708, "output_tokens": 61, "tool_calls": ["compare_routes"]}
{"ts": "2026-12-20T15:40:10.67Z", "event": "tool", "name": "compare_routes", "ok": false,
 "error": "Arrêt ambigu : « Keur Mass » (Keur Massar, Keur Massar Arrêt 2). Demande à l'usager.",
 "latency_ms": 36.8}
{"ts": "2026-12-20T15:40:21.82Z", "event": "llm", "provider": "ollama", "latency_ms": 11144.3,
 "input_tokens": 1818, "output_tokens": 57, "tool_calls": ["compare_routes"]}
{"ts": "2026-12-20T15:40:21.88Z", "event": "tool", "name": "compare_routes", "ok": true,
 "error": null, "latency_ms": 65.1}
{"ts": "2026-12-20T15:40:41.56Z", "event": "llm", "provider": "ollama", "latency_ms": 19669.7,
 "input_tokens": 2029, "output_tokens": 87, "tool_calls": []}
```

Extrait réel de `/chat` (« Quelle ligne prendre de Keur Massar à Diamniadio demain à 17 h ? »).
Le modèle local tronque un nom d'arrêt ; l'outil renvoie une erreur explicite ; le modèle corrige
l'argument au tour suivant, puis rédige sa réponse. On y lit aussi le coût du modèle local : 45 s
pour un tour de trois appels, l'API ne comptant que pour 0,1 s.

Ces traces donnent la latence d'un tour (cible p95 < 6 s avec le modèle API), le nombre de
jetons et donc le coût, et la suite exacte des appels d'un scénario raté, ce qui a servi à
l'analyse des échecs (section 8.6).
