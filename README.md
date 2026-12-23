# Financial Research Agent

**Un agent IA qui valorise une banque cotée et prouve chaque chiffre.**
Le modèle de langage propose, le code décide : il collecte, calcule, vérifie et écrit tous les chiffres.

![Python](https://img.shields.io/badge/Python-3.10%2B-blue) ![Tests](https://img.shields.io/badge/tests-19%20passed-brightgreen) ![LLM](https://img.shields.io/badge/LLM-Qwen%202.5%207B%20local-informational) ![Licence](https://img.shields.io/badge/licence-MIT-lightgrey)

> **In short (EN).** A local-LLM ReAct agent (Qwen 2.5 7B via Ollama, 7 tools) that values a listed bank (Banco Santander) from public data only (Yahoo Finance + SEC XBRL filings). The LLM chooses tools and 4 valuation assumptions inside code-enforced bounds; Python computes, an independent controller recomputes everything, and every number in the final note is inserted by code. Full analysis in 25 s (interface run), 371/371 on a 371-question benchmark vs 0/371 for the bare LLM, 19 automated tests.

---

## Sommaire

1. [Le problème](#1-le-problème)
2. [Résultats](#2-résultats)
3. [L'interface](#3-linterface)
4. [Architecture](#4-architecture)
5. [L'agent ReAct](#5-lagent-react)
6. [D'où viennent les chiffres](#6-dou-viennent-les-chiffres)
7. [Données, ontologie et graphe](#7-données-ontologie-et-graphe)
8. [Contrôle indépendant et note vérifiée](#8-contrôle-indépendant-et-note-vérifiée)
9. [Évaluation](#9-évaluation)
10. [Installation et utilisation](#10-installation-et-utilisation)
11. [Structure du dépôt](#11-structure-du-dépôt)
12. [Limites](#12-limites)

---

## 1. Le problème

Un LLM écrit bien, mais il invente des chiffres avec assurance. Pour une analyse financière, c'est inacceptable : un chiffre faux publié coûte plus cher que dix minutes de calcul.

Ce projet répond à une question précise :

> Peut-on utiliser un LLM dans une valorisation d'entreprise **sans qu'il puisse publier un chiffre faux** ?

**Principe de conception : le modèle propose, le code décide.**

| Rôle | Qui le tient |
|---|---|
| Choisir l'ordre des outils, 4 hypothèses (taux sans risque, bêta, prime de risque, croissance), le moment où il a fini | le LLM, dans des bornes fixées par le code |
| Collecter les données, calculer, vérifier, écrire tous les chiffres | le code (Python, déterministe, testé) |
| Valider les hypothèses et décider | l'analyste |

Contrainte du projet : **sources publiques uniquement** (Yahoo Finance pour le marché, base officielle de la SEC pour les comptes audités).

Cas d'étude : Banco Santander (`SAN.MC`), valorisée par la méthode du **revenu résiduel (P/B justifié)**, adaptée aux banques.

---

## 2. Résultats

| Mesure | Résultat |
|---|---|
| Analyse complète, de la collecte à la note | **25 s** (run de l'interface) · 41 s (autre run, 15/12/2026) · environ 1 h à la main (estimation de l'auteur, non mesurée) |
| Benchmark de 371 questions chiffrées (4 sociétés) | **371/371** pour le système · **0/371** pour le LLM seul (Qwen 2.5 7B) |
| Contrôleur indépendant | **7 contrôles sur 7**, tolérance 1 % |
| Évaluation de l'agent (5 lancements) | **5/5** aboutis, verdict identique, contrôle validé à chaque fois |
| Croisement des sources | ROE : 13,06 % (Yahoo) contre 14,09 % (comptes SEC), soit 1,03 pt d'écart, dont 0,34 pt expliqué par la définition |
| Tests automatiques | **19 réussis** (12 ontologie, 6 note, 1 déterminisme) |

Exemple de résultat (run de l'interface, 15/12/2026) : cours 10,27 €, valeur estimée 13,98 €, potentiel +36,1 %, verdict « sous-évalué ».

> Lire ces chiffres avec les nuances de la [section 9](#9-évaluation) : le 371/371 mesure la **fidélité** de la chaîne de données, pas une capacité à généraliser, et la stabilité de l'agent est mesurée à température 0.


### En graphiques

**Exactitude : système contre LLM seul.** Sur 371 questions chiffrées tirées des comptes officiels, le LLM seul ne donne aucune réponse exacte et trouve le bon ordre de grandeur dans 38,8 % des cas.

![Benchmark : 371/371 contre 0/371](docs/images/resultat-benchmark.png)

**La valeur dépend du bêta choisi par l'agent.** Avec les autres hypothèses fixes (rf 3 %, ERP 5 %, g 2 %), la valeur passe de 15,82 € (β = 0,90) à 14,50 € (β = 1,00) et rejoint le cours (10,27 €) pour β ≈ 1,49. C'est la raison pour laquelle les hypothèses sont affichées et validées par l'analyste.

![Valeur par action selon le bêta](docs/images/resultat-sensibilite-beta.png)

**Robustesse du verdict.** Sur une grille de 9 scénarios autour du run à 15,82 € (ROE ± 1 pt, coût des fonds propres de 7 % à 8 %), la valeur reste entre 13,19 € et 18,98 € : **les 9 scénarios sont au-dessus du cours**.

![Grille de sensibilité ROE x coût des fonds propres](docs/images/resultat-sensibilite-grille.png)

---

## 3. L'interface

Interface Streamlit en trois onglets. Elle **ne calcule rien** : elle relit les fichiers produits par l'agent et dit explicitement quand un fichier manque ou ne correspond pas à l'analyse.

### Note d'analyse
Décision, formule détaillée, croisement des sources.

![Onglet Note d'analyse](docs/images/01-note-analyse.png)

### Preuve technique
Les 7 contrôles du contrôleur indépendant, la durée de l'analyse, la stabilité du verdict, le benchmark.

![Onglet Preuve technique](docs/images/02-preuve-technique.png)

### Ontologie et graphe
Les définitions financières, leurs liens et les règles de cohérence (en orange).

![Onglet Ontologie et graphe](docs/images/03-ontologie-graphe.png)

---

## 4. Architecture

```mermaid
flowchart TD
    D["1. Données<br/>Yahoo Finance + comptes SEC (XBRL)"] --> K["2. Connaissance<br/>Ontologie (10 concepts, 3 règles)<br/>Graphe SQLite (376 faits, 71 documents)"]
    K --> A["3. Raisonnement (seule couche avec LLM)<br/>Agent ReAct : 7 outils, 4 hypothèses<br/>Rédaction du texte de la note"]
    A --> C["4. Calcul et contrôle<br/>Moteur de revenu résiduel (Python)<br/>Contrôleur indépendant : 7 contrôles"]
    C --> H["5. Décision<br/>L'analyste valide les hypothèses"]
    style A fill:#dbeafe,stroke:#1d4ed8
```

L'agent appelle les autres couches comme des **outils**, il ne les remplace pas. Tout ce qui est hors de la couche 3 est du code vérifiable.

### Qui produit chaque chiffre

```mermaid
flowchart LR
    Y["Yahoo Finance<br/>cours, ROE, BVPS"] --> R["Relevé horodaté"]
    R --> M["Moteur Python<br/>valeur = BVPS x P/B justifié"]
    H["4 hypothèses choisies par l'agent<br/>bornées par le code"] --> M
    S["SEC EDGAR (XBRL)<br/>comptes officiels"] --> G["Graphe SQLite<br/>chaque fait relié à son document"]
    M --> V["Contrôleur indépendant<br/>refait tous les calculs"]
    G --> V
    V --> N["Note<br/>chiffres insérés par le code"]
```

Seules les **quatre hypothèses** viennent du modèle. Aucun chiffre de donnée (cours, ROE, BVPS) n'est tapé par lui : le code les injecte.

---

## 5. L'agent ReAct

Un agent **ReAct** (*Reason + Act*, Yao et al., 2022) répète une boucle : le modèle demande l'appel d'un outil, le code l'exécute, le résultat (l'*observation*) est ajouté à la conversation, puis le modèle décide de la suite.

Ici l'agent reçoit **un seul objectif** (« Valorise SAN.MC et publie une note vérifiée ») et orchestre tout le parcours.

```mermaid
sequenceDiagram
    participant L as LLM (Qwen 2.5 7B, local)
    participant C as Code de l'agent
    participant O as Outils Python
    C->>L: objectif, liste des outils, historique complet
    L-->>C: demande d'appel d'outil (JSON)
    C->>C: vérifie liste blanche, ordre, bornes, données imposées
    alt appel autorisé
        C->>O: exécute l'outil
        O-->>C: résultat
        C->>L: observation (le résultat)
    else appel refusé
        C->>L: REFUS avec la raison
    end
    Note over C,L: 14 tours maximum, 3 relances, sinon alerte humaine
```

Le modèle n'a **pas de mémoire** entre deux appels : le code renvoie toute la conversation à chaque tour (requête vers Ollama, `/api/chat`, température 0).

### Les 7 outils

| Outil | Rôle |
|---|---|
| `collecter_donnees` | télécharge les données de marché (Yahoo Finance) |
| `lire_donnees_marche` | lit ROE, valeur comptable par action, cours |
| `consulter_graphe` | liste les données officielles absentes du graphe |
| `calculer_residu` | valorise par P/B justifié (4 arguments : `rf`, `beta`, `erp`, `g`) |
| `enregistrer_analyse` | enregistre l'analyse (aucun argument : le code la construit) |
| `controler_analyse` | contrôleur indépendant : VALIDE ou REFUSE |
| `rediger_note` | rédige la note, refuse tant que le contrôle n'est pas VALIDE |

```mermaid
flowchart LR
    T1[collecter_donnees] --> T2[lire_donnees_marche] --> T3[consulter_graphe]
    T3 --> T4[calculer_residu] --> T5[enregistrer_analyse] --> T6[controler_analyse] --> T7[rediger_note]
    T6 -. refus .-> T4
```

### Les garde-fous du code

Le LLM choisit, mais **le code garde le dernier mot** :

1. **Liste blanche** : seuls les 7 outils existent, le ticker est imposé par le code.
2. **Ordre minimal imposé** : pas de calcul avant la lecture, pas d'enregistrement sans calcul accepté, pas de contrôle sans analyse à jour, **pas de note sans contrôle VALIDE**. Un nouveau calcul invalide l'analyse et le contrôle précédents.
3. **Bornes** sur les hypothèses : `rf` ∈ [1 %, 5 %], `beta` ∈ [0,5 ; 1,8], `erp` ∈ [4 %, 7 %], `g` ∈ [1 %, 4 %].
4. **Données imposées** : le BVPS et le ROE viennent des données lues, ce que le modèle écrirait est ignoré.
5. **Analyse écrite par le code** : l'outil d'enregistrement n'a aucun argument.
6. **Limites** : 14 tours, 3 relances. Si le parcours n'aboutit pas : **alerte humaine**, rien n'est publié. Si Ollama est injoignable : arrêt propre.

Un refus est renvoyé au modèle **comme une observation** (par exemple « REFUS : aucune analyse à jour, appelle enregistrer_analyse après calculer_residu ») : il lit la raison et se corrige au tour suivant.

### Trace réelle (abrégée) d'un run complet, 15/12/2026

```text
[tour 1] ACTION       collecter_donnees({})
[tour 1] OBSERVATION  {"releve_le": "2026-12-15T01:29:49"}
[tour 2] ACTION       lire_donnees_marche({})
[tour 2] OBSERVATION  {"roe": 0.1306, "bvps": 7.867, "prix": 10.27}
[tour 3] ACTION       consulter_graphe({})
[tour 3] OBSERVATION  {"metriques_absentes": ["resultat_operationnel", "flux_operationnels"]}
[tour 4] ACTION       calculer_residu({"g": 0.02, "rf": 0.03, "beta": 0.9, "erp": 0.05})
[tour 5] ACTION       enregistrer_analyse({})
[tour 5] OBSERVATION  {"valeur_par_action": 15.82, "ecart_pct": 54.04, "verdict": "sous-évaluée"}
[tour 6] ACTION       controler_analyse({})
[tour 6] OBSERVATION  {"verdict": "VALIDE", "controles": 7, "ecarts": 0, ...}
[tour 7] ACTION       rediger_note({})
[tour 7] OBSERVATION  {"note": "ecrite et verifiee par le code"}
```

Trace complète : [`examples/trace_run_complet.txt`](examples/trace_run_complet.txt) · analyse produite : [`examples/analyse_run_complet.json`](examples/analyse_run_complet.json) · note : [`examples/note_run_complet.md`](examples/note_run_complet.md).

---

## 6. D'où viennent les chiffres

### La formule

Valeur d'une action = valeur comptable + valeur actualisée des profits excédentaires (ce que la banque gagne au-delà du coût de ses fonds propres). Avec une croissance `g` de la valeur comptable :

```text
CoE        = rf + beta x ERP
P/B juste  = 1 + (ROE - CoE) / (CoE - g)  =  (ROE - g) / (CoE - g)
Valeur     = BVPS x P/B juste
```

Condition : `CoE - g > 0`. Le moteur refuse si l'écart est inférieur à 2 %, car le dénominateur proche de zéro produirait une valeur énorme qui paraîtrait sérieuse.

### Exemple chiffré (run de l'interface, 13,98 €)

Entrées : BVPS = 7,867 €, ROE = 13,06 %, cours = 10,27 €. Hypothèses choisies par l'agent : `rf` = 3 %, `beta` = 0,95, `erp` = 5,5 %, `g` = 2 %.

```text
CoE       = 0,03 + 0,95 x 0,055            = 0,08225   (8,22 %)
spread    = 0,1306 - 0,08225               = 0,04835
P/B juste = 1 + 0,04835 / (0,08225 - 0,02) = 1,7767
Valeur    = 7,867 x 1,7767                 = 13,98 EUR
Potentiel = (13,98 - 10,27) / 10,27        = +36,1 %
```

Autre run complet (15,82 €, trace ci-dessus) : `beta` = 0,9 et `erp` = 5 % donnent un CoE de 7,5 % et un P/B juste de 2,01. Les deux valeurs diffèrent parce que **les hypothèses diffèrent**, pas les données.

### Table de provenance

| Chiffre | Origine |
|---|---|
| Cours, ROE (12 mois), valeur comptable par action | Yahoo Finance, relevé horodaté (données non auditées) |
| Taux sans risque, bêta, prime de risque, croissance | **choisis par l'agent**, dans les bornes du code, à valider par l'analyste |
| Coût des fonds propres, P/B juste, valeur, potentiel | moteur Python, recalculés par le contrôleur |
| ROE et BVPS « officiels » | comptes déposés à la SEC (formulaire 20-F), format XBRL |
| Verdict | code : sous-évalué au-delà de +10 %, surévalué en deçà de −10 % (seuils provisoires) |

### Sensibilité : pourquoi les hypothèses sont affichées

La valeur dépend fortement du bêta (autour du run à 15,82 €, environ −1,4 € par +0,1 de bêta). Les bornes écartent les valeurs absurdes mais laissent une plage large : sur une grille de 3 430 combinaisons dans les bornes, le moteur en refuse 168 (écart trop faible) et les valeurs acceptées vont de 5,24 € à 45,47 €. **C'est pourquoi l'analyste valide les hypothèses.**

---

## 7. Données, ontologie et graphe

### Collecte

- **Marché** (`scripts/fetch_data.py`) : cours, ROE, BVPS via `yfinance`. Chaque chiffre porte son unité, sa période, sa source et sa date. Une donnée absente ou aberrante est supprimée, jamais remplacée par zéro.
- **Comptes officiels** (`scripts/fetch_xbrl.py`) : API de la SEC, étiquettes XBRL (`ifrs-full`, `us-gaap`). Règle appliquée à la lecture : un **stock** (fonds propres) est mesuré à une date, un **flux** (résultat) sur au moins 300 jours.

### Ontologie

Un dictionnaire où chaque notion financière est définie une seule fois (`ontologie/concepts.json`, 10 concepts) : cours, devise de cotation, nombre d'actions, capitalisation, fonds propres totaux, fonds propres part du groupe, intérêts minoritaires, résultat net, ROE, valeur comptable par action.

Elle **se vérifie elle-même** au chargement : un stock a la période « instant », un flux la période « durée » ; une formule ne cite que des concepts qui existent ; une étiquette XBRL appartient à un seul concept (ce qui empêche de confondre fonds propres totaux et part du groupe).

Trois règles de cohérence (statut `OK`, `ALERTE` ou `NON_VERIFIABLE`) :

| Règle | Vérifie |
|---|---|
| `meme_devise` | cours et valeur comptable dans la même devise |
| `pb_plausible` | P/B dans [0,1 ; 5], au-delà c'est presque toujours une erreur d'unité |
| `equation_fonds_propres` | fonds propres totaux = part du groupe + minoritaires, à 0,5 % près |

Cas réel : TotalEnergies cote en euros mais publie en dollars, la règle `meme_devise` renvoie `ALERTE` (`python tests/demo_regles.py`).

### Graphe de connaissances

Construit **sans LLM**, depuis les fichiers XBRL, dans SQLite (`scripts/graphe.py`) : chaque fait chiffré est relié au document officiel dont il provient.

| Élément | Nombre |
|---|---|
| Entreprises | 6 (dont 4 avec des chiffres officiels) |
| Faits | 376 |
| Documents (dépôts SEC) | 71 |
| Périodes | 60 |
| Liens `PROVIENT_DE` / `CORRIGE` | 988 / 612 |

---

## 8. Contrôle indépendant et note vérifiée

### Contrôleur (`scripts/controler.py`)

Il relit séparément l'analyse et les données sources, et **réécrit lui-même les formules** (il n'importe pas le moteur). Tolérance relative de 1 %, un seul écart suffit à répondre REFUSE.

| N° | Vérifie |
|---|---|
| V1 | CoE = rf + bêta × ERP |
| V2 | spread = ROE − CoE |
| V3 | P/B juste = 1 + spread / (CoE − g) |
| V4 | valeur = BVPS × P/B juste |
| V5 à V7 | prix, ROE et BVPS de l'analyse = ceux de la source |

V1 à V4 vérifient les calculs, V5 à V7 vérifient que les entrées n'ont pas été modifiées.

**Croisement des sources** (non bloquant) : ROE et BVPS recalculés depuis les comptes officiels du graphe, avec explication de l'écart (`ontologie/expliquer.py`). Pour Santander : ROE 13,06 % contre 14,09 % (1,03 pt), BVPS 7,867 contre 7,827 (−0,52 %).

### Note : aucun chiffre écrit par le LLM

Le modèle n'écrit qu'un paragraphe avec des **marqueurs** à la place des chiffres : `{VALEUR}`, `{PRIX}`, `{POTENTIEL}`, `{VERDICT}`, `{METHODE}`, `{ENTREPRISE}`. Le code :

1. **valide** le texte : aucun chiffre hors marqueur, marqueurs connus et obligatoires ; 3 essais, puis un texte de secours écrit par le code ;
2. **remplace** chaque marqueur par la valeur formatée ;
3. **génère entièrement** les « Points clés » et les « Sources » depuis l'analyse ;
4. **vérifie à l'affichage** : analyse validée, même empreinte, et chaque nombre de l'ouverture existe dans l'analyse à 0,005 près.

### Traçabilité

- **Journal** JSONL en ajout seul : chaque tour du modèle, chaque appel d'outil, chaque refus, chaque relance.
- **Empreinte** SHA-256 (16 caractères) calculée sur les **entrées** (société, BVPS, ROE, prix, date du relevé, hypothèses) : mêmes entrées, même empreinte. La note n'est affichée que si son empreinte est celle de l'analyse.
- **Serveur MCP** (`harness/mcp_server.py`, FastMCP) : 4 outils exposés à tout assistant compatible. Les refus du moteur s'y appliquent ; les bornes sur les hypothèses et l'ordre des étapes sont dans l'orchestrateur, pas dans le serveur MCP.

---

## 9. Évaluation

| Instrument | Ce qu'il mesure |
|---|---|
| **19 tests** (`pytest`) | ontologie et règles, note sans chiffre inventé, déterminisme du moteur |
| **Benchmark de 371 questions** (`benchmark/`) | exactitude numérique, même juge et même tolérance (2 %) pour tous |
| **Évaluation de l'agent** (`benchmark/evaluer_agent.py`) | 5 lancements complets, mêmes données, sans collecte ni note |

### Benchmark de 371 questions

Questions chiffrées tirées des comptes déposés à la SEC : 281 de lecture, 90 d'évolution, sur 4 sociétés (ASML 161, TotalEnergies 82, Santander 71, Sanofi 57).

| | Justes | Exactitude |
|---|---|---|
| LLM seul (Qwen 2.5 7B, sans système) | 0/371 | 0 % (la bonne taille de nombre dans 38,8 % des cas) |
| Système (base de données + code, sans LLM) | 371/371 | 100 % |

**Lecture honnête.** Le 100 % du système n'est pas une mesure d'intelligence : il lit le chiffre dans les mêmes dépôts que ceux d'où viennent les questions. Il prouve que la chaîne de données est **fidèle** (aucune erreur de recopie), pas qu'elle généralise. Le 0 % montre qu'on ne peut pas s'appuyer sur la mémoire d'un petit modèle pour des chiffres ; ce n'est pas une comparaison avec un gros modèle équipé de recherche.

### Évaluation de l'agent (5 lancements)

| Mesure | Valeur |
|---|---|
| Runs aboutis | 5/5 |
| Verdict | « sous-évaluée » ×5 (stabilité 100 %) |
| Valeur (min, max, moyenne) | 13,98 € partout |
| Bêta choisi | 0,95 partout |
| Tours / appels d'outils / relances par run | 6 / 5 (dont 1 refusé) / 1 |
| Réussite du premier coup (sans refus ni relance) | 0/5 |

Détail : [`examples/trace_evaluation_5_runs.txt`](examples/trace_evaluation_5_runs.txt).

**Ce que cela dit :** les garde-fous fonctionnent à chaque run. À chaque fois, le modèle tente un contrôle avant d'avoir enregistré l'analyse (refus du code), puis s'arrête avant le contrôle (relance du code), et le résultat final est validé.

**Ce que cela ne dit pas :** la stabilité de 100 % n'est pas la preuve d'un modèle constant. À température 0 et avec le même contexte, le modèle est quasi déterministe. Quand le contexte change (run complet avec collecte et lecture du graphe), il a choisi `beta` = 0,9 et `erp` = 5 % et obtenu 15,82 €. L'évaluation mesure le déterminisme sur contexte fixe, pas la variance réelle.

### Pas encore mesuré

Précision des appels d'outils, consommation de tokens, latence par pas, nombre de pas moyen sur de nombreux runs.

---

## 10. Installation et utilisation

**Prérequis** : Python 3.10+, [Ollama](https://ollama.com) avec le modèle `qwen2.5:7b` (environ 4,5 Go ; testé sur un GPU de 6 Go).

```bash
git clone <url-du-depot>
cd financial-research-agent

python -m venv venv
# Windows : venv\Scripts\activate      Linux/macOS : source venv/bin/activate
pip install -r requirements.txt

ollama pull qwen2.5:7b
```

> **API de la SEC** : la SEC demande un `User-Agent` qui identifie le demandeur. Remplace l'adresse de contact dans `ENTETES` (`scripts/fetch_xbrl.py`) par la tienne avant de lancer la collecte.

### Lancer l'analyse

```bash
python scripts/fetch_xbrl.py        # comptes officiels de la SEC
python scripts/graphe.py            # construit le graphe (data/graphe.db)
python scripts/agent.py SAN.MC      # analyse complète : collecte, calcul, contrôle, note
streamlit run app.py                # interface
```

Options de l'agent : `--sans-collecte` (réutilise le dernier relevé), `--sans-note` (pas de rédaction).

### Vérifier

```bash
python -m pytest -q                              # 19 tests
python ontologie/ontologie.py                    # l'ontologie se vérifie elle-même
python tests/demo_regles.py                      # 4 cas de règles, dont l'alerte de devise
python harness/tools.py                          # registre d'outils : un appel accepté, un refus voulu
python harness/test_client_mcp.py                # serveur MCP : 4 outils, un refus avec raison
python scripts/graphe.py exemples                # faits et documents sources
python harness/redacteur.py SAN.MC --verifier    # la note est-elle conforme à l'analyse ?
```

### Reproduire les mesures

```bash
python benchmark/evaluer_agent.py SAN.MC 5       # évaluation de l'agent (environ 4 min, écrase l'analyse)
python benchmark/repondant.py                    # benchmark du système (nécessite les comptes XBRL des 4 sociétés)
python benchmark/comparer.py                     # juge les réponses du LLM seul
```

---

## 11. Structure du dépôt

```text
.
├── app.py                    interface Streamlit (3 onglets)
├── onglet_ontologie.py       onglet « Ontologie et graphe »
├── scripts/
│   ├── fetch_data.py         collecte Yahoo Finance
│   ├── fetch_xbrl.py         collecte des comptes SEC (XBRL)
│   ├── graphe.py             construction du graphe SQLite
│   ├── calculer.py           moteur de revenu résiduel (déterministe)
│   ├── controler.py          contrôleur indépendant (V1 à V7, croisement)
│   ├── agent.py              point d'entrée de l'agent
│   ├── agent_orchestre.py    boucle ReAct orchestrateur (7 outils, garde-fous)
│   └── agent_react.py        briques communes (bornes, appel du LLM, journal)
├── harness/
│   ├── tools.py              registre d'outils (point d'entrée unique)
│   ├── redacteur.py          note : texte du LLM, chiffres du code
│   ├── scratchpad.py         journal JSONL en ajout seul
│   ├── fingerprint.py        empreinte SHA-256 des entrées
│   ├── graphe_tools.py       requêtes sur le graphe
│   └── mcp_server.py         serveur MCP (4 outils)
├── ontologie/                concepts.json, règles de cohérence, explication des écarts
├── benchmark/                371 questions, juge, résultats, évaluation de l'agent
├── tests/                    19 tests automatiques
├── examples/                 traces et sorties réelles d'un run
└── docs/images/              captures de l'interface
```

---

## 12. Limites

- **Preuve de concept** : testé sur une seule banque (Santander) pour l'agent, sur quatre sociétés pour le benchmark. Une seule méthode de valorisation (revenu résiduel, adaptée aux banques).
- **Valorisation rétrospective** : le calcul part du ROE et de la valeur comptable déjà publiés. Il ne prévoit pas les bénéfices futurs.
- **Hypothèses sans source** : taux sans risque, bêta, prime de risque et croissance viennent de la mémoire du modèle. Les garde-fous les bornent mais ne les sourcent pas. La valeur varie entre 14 et 16 € selon les lancements.
- **Petit modèle local** : il se trompe d'ordre ou décrit ses intentions au lieu d'appeler un outil. Le code rattrape ces erreurs, mais aucun run n'a réussi du premier coup lors de l'évaluation.
- **Données** : Yahoo Finance n'est pas une source de production (données agrégées, non auditées). La vérification officielle ne couvre que les sociétés qui déposent à la SEC.
- **Seuils du verdict** (±10 %) provisoires.
- **Gain de temps** (environ 1 h à la main) : estimation, non mesurée. Le temps de l'agent (25 s) est mesuré.
- **Pas de reprise sur plantage**, pas de délai maximum par outil, pas de mesure de tokens ni de latence par pas.

---

## Auteur

**Walid Fadi** : Master 2 Intelligence Artificielle, ISIMA (Clermont-Ferrand).

Licence MIT : voir [`LICENSE`](LICENSE).

*Ce projet ne constitue pas un conseil en investissement.*
