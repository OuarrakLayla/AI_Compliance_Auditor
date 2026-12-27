# 🤖 AI Compliance Auditor

**Système multi-agents d'audit de conformité réglementaire des systèmes d'intelligence artificielle**

AI Compliance Auditor est une application intelligente qui analyse la conformité réglementaire d'un système d'intelligence artificielle au regard du **RGPD**, de l'**AI Act (Règlement (UE) 2024/1689, modifié par le règlement (UE) 2026/1744)** et des recommandations de la **CNIL**.

À partir d'une description du système IA, l'application mobilise plusieurs agents spécialisés pour cartographier les flux de données, examiner les bases légales, évaluer les risques et rédiger un dossier d'analyse d'impact relative à la protection des données (AIPD).

Le rapport PDF final est soumis à une **validation humaine obligatoire** avant sa génération.

> 🎓 **Projet académique — Master Intelligence Artificielle**  
> Faculté des Sciences Ben M'Sik — Université Hassan II de Casablanca  
> Module : Systèmes agentiques  
> Encadré par : Pr. CHEMLAL Yman  
> Réalisé par : **OUTIGHLI Sanae et OUARRAK Layla**

> ⚠️ **Avertissement :** cet outil constitue une aide à l'analyse de conformité. Il ne remplace ni un DPO, ni un juriste, ni une autorité de contrôle.

---

## 📌 1. Objectifs du projet

Le projet vise à automatiser une partie de l'analyse de conformité réglementaire des systèmes d'intelligence artificielle grâce à une architecture multi-agents.

Les objectifs principaux sont :

- Analyser la description d'un système IA en langage naturel.
- Identifier les données personnelles et les flux de traitement.
- Examiner les bases légales associées aux finalités.
- Identifier les obligations réglementaires applicables.
- Évaluer les risques liés au système IA.
- Déterminer les besoins en analyse d'impact (AIPD).
- Produire un dossier structuré avec des recommandations.
- Garantir une validation humaine avant la génération du rapport final.

## 🧠 2. Principe fondamental

### « Le LLM propose, le code décide »

Le projet combine les capacités des modèles de langage avec des règles déterministes afin de limiter les erreurs et les conclusions non justifiées.

- Le LLM intervient pour comprendre, extraire, structurer et proposer des informations.
- Les règles déterministes vérifient les critères réglementaires définis dans le code.
- Les schémas Pydantic contrôlent la structure des données échangées.
- L'agent Critique examine la cohérence des résultats.
- Un humain examine et valide le dossier avant la production du PDF final.

Les informations inconnues ou insuffisantes doivent rester explicitement signalées comme telles.

---

## 🏗️ 3. Architecture multi-agents

L'application repose sur quatre agents spécialisés, coordonnés par **LangGraph**, ainsi qu'un agent Critique chargé du contrôle de cohérence.

```text
                 Description du système IA
                            │
                            ▼
                 ┌─────────────────────┐
                 │ Agent 1             │
                 │ Cartographe-Flux    │
                 └─────────────────────┘
                            │
                            ▼
                 ┌─────────────────────┐
                 │ Agent 2             │
                 │ Vérificateur-Base-  │
                 │ Légale              │
                 │ (RAG)               │
                 └─────────────────────┘
                            │
                            ▼
                 ┌─────────────────────┐
                 │ Agent 3             │
                 │ Évaluateur-Risque   │
                 └─────────────────────┘
                            │
                            ▼
                 ┌─────────────────────┐
                 │ Agent 4             │
                 │ Rédacteur-AIPD      │
                 └─────────────────────┘
                            │
                            ▼
                 ┌─────────────────────┐
                 │ Agent Critique      │
                 │ Contrôle cohérence  │
                 └─────────────────────┘
                            │
                   Boucle de réflexion
                   si nécessaire et
                   dans une limite définie
                            │
                            ▼
                 ┌─────────────────────┐
                 │ Validation humaine  │
                 │       (HITL)        │
                 └─────────────────────┘
                            │
                    Si validation OK
                            │
                            ▼
                 ┌─────────────────────┐
                 │ Rapport final PDF   │
                 └─────────────────────┘
```

### Description des agents

| Agent | Nom | Responsabilités |
|---|---|---|
| Agent 1 | Cartographe-Flux | Identifie les données, les finalités, les acteurs, les flux et les transferts. |
| Agent 2 | Vérificateur-Base-Légale | Analyse les bases légales et recherche les références réglementaires grâce au RAG. |
| Agent 3 | Évaluateur-Risque | Évalue les risques, les critères G29, les exigences de l'AI Act et les besoins d'AIPD. |
| Agent 4 | Rédacteur-AIPD | Rédige le dossier AIPD, les risques résiduels et le plan d'action. |
| Agent Critique | Contrôle de cohérence | Détecte les contradictions et vérifie la cohérence entre les résultats. |

### Orchestration

Le workflow est géré par **LangGraph**. Chaque étape reçoit les résultats précédents et enrichit l'état partagé du graphe.

Une boucle de réflexion permet de corriger certaines incohérences, dans la limite du nombre de révisions configuré.

La traçabilité des exécutions est assurée par des fichiers JSON Lines (`.jsonl`) dans le dossier `traces/`.

---

## ✨ 4. Fonctionnalités principales

### Analyse réglementaire

- Analyse d'un système IA décrit en langage naturel.
- Identification des traitements et des données personnelles.
- Examen des bases légales.
- Recherche de références réglementaires avec RAG.
- Évaluation des risques.
- Analyse des obligations pertinentes du RGPD et de l'AI Act.
- Identification des informations manquantes.

### Garde-fous et contrôle

- Règles déterministes pour certaines décisions réglementaires.
- Détection de pratiques interdites évidentes, notamment la notation sociale.
- Contrôle des structures de sortie avec Pydantic.
- Vérification de cohérence par l'agent Critique.
- Prise en compte explicite des informations non établies.

### Interface web

L'application propose notamment :

- Un tableau de bord.
- Un assistant d'analyse.
- Un formulaire de création d'audit.
- Un historique des audits.
- Une page détaillée des résultats.
- Une interface de validation humaine.
- Un accès au rapport PDF après validation.

### Validation humaine (HITL)

La validation humaine constitue une étape obligatoire du processus.

Le système distingue trois statuts :

- `en_attente` : audit en attente de décision.
- `valide` : audit accepté par le validateur.
- `rejete` : audit refusé.

Le téléchargement du rapport PDF final est protégé : une requête est refusée avec le code HTTP `403` tant que l'audit n'a pas été validé.

### Traçabilité

Les traces permettent de conserver, selon les données enregistrées :

- L'étape exécutée.
- Le composant ou modèle utilisé.
- La durée d'exécution.
- Les tokens consommés.
- Les entrées et sorties des agents.
- Le statut de chaque étape.

---

## 🛠️ 5. Technologies utilisées

| Domaine | Technologies |
|---|---|
| Langage | Python |
| Interface web | Flask, HTML, CSS, JavaScript |
| Orchestration multi-agents | LangGraph |
| Modèles de langage | Gemini / Groq selon configuration |
| Validation des données | Pydantic |
| RAG | BM25 sur le corpus structuré, base vectorielle Chroma + FastEmbed, fusion hybride (RRF) |
| Génération PDF | ReportLab |
| Tests | Pytest |
| Traçabilité | JSON / JSONL |
| Gestion de configuration | Variables d'environnement (`.env`) |

---

## 📁 6. Structure du projet

```text
AI_Compliance_Auditor/
│
├── agents/
│   ├── cartographe.py
│   ├── verificateur_base_legale.py
│   ├── evaluateur_risque.py
│   ├── redacteur_aipd.py
│   └── critique.py
│
├── orchestration/
│   └── graph.py
│
├── rag/
│   └── ...
│
├── schemas/
│   └── ...
│
├── core/
│   └── ...
│
├── interface/
│   ├── app.py
│   ├── templates/
│   └── static/
│
├── reports/
│   └── ...
│
├── evaluation/
│   └── ...
│
├── documents/
│   └── ...
│
├── cas/
│   └── ...
│
├── tests/
│   └── ...
│
├── traces/
│   └── ...
│
├── docs/
│   └── ...
│
├── config.py
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

---

## ⚙️ 7. Installation

### Prérequis

- Python 3.11 ou version ultérieure.
- Git.
- Un environnement virtuel Python.
- Une clé API Gemini ou Groq pour utiliser le mode réel.

### Étape 1 — Cloner le dépôt

```powershell
git clone https://github.com/OuarrakLayla/AI_Compliance_Auditor.git
cd AI_Compliance_Auditor
```

### Étape 2 — Créer un environnement virtuel

```powershell
python -m venv .venv
```

### Étape 3 — Activer l'environnement

```powershell
.venv\Scripts\activate
```

### Étape 4 — Installer les dépendances

```powershell
python -m pip install -r requirements.txt
```

### Étape 5 — Configurer les variables d'environnement

```powershell
copy .env.example .env
```

Renseigner ensuite les variables nécessaires dans `.env`, sans partager les clés API publiquement.

---

## 🔐 8. Configuration

Le projet utilise des variables d'environnement pour configurer les modèles, le RAG et le comportement du système.

| Variable | Description | Valeur par défaut |
|---|---|---|
| `LLM_PROVIDER` | Fournisseur du modèle : Gemini ou Groq | `gemini` |
| `LLM_API_KEY` | Clé API générique | Vide |
| `GEMINI_API_KEY` | Clé API Gemini | Vide |
| `GROQ_API_KEY` | Clé API Groq | Vide |
| `LLM_MODEL` | Modèle principal | Selon fournisseur |
| `MODELE_PETIT` | Modèle utilisé pour certaines tâches | Selon fournisseur |
| `MODELE_SECOURS` | Modèles de repli | Selon fournisseur |
| `LLM_MODE` | Mode `mock` ou réel | Automatique |
| `RAG_BACKEND` | Backend de recherche : `auto` (hybride si la base vectorielle existe, sinon `bm25`), `hybride`, `vectoriel` ou `bm25` | `auto` |
| `TOP_K_RAG` | Nombre de passages récupérés | `4` |
| `MAX_ITERATIONS_REFLEXION` | Nombre maximal de révisions | `2` |
| `MAX_REESSAIS_JSON` | Nombre de nouvelles tentatives JSON | `2` |
| `FLASK_SECRET_KEY` | Clé de signature des sessions Flask (démonstration locale) | Vide : clé aléatoire éphémère |
| `FLASK_DEBUG` | Mode debug Flask (`0` par défaut ; réservé au développement) | `0` |

**Sécurité :** le fichier `.env` contient des informations confidentielles. Il ne doit jamais être publié sur GitHub. Le fichier `.gitignore` doit exclure `.env`, les clés, les traces sensibles et les fichiers temporaires.

---

## 🚀 9. Lancement de l'application

### Mode réel

Après avoir configuré une clé API valide :

```powershell
python -m interface.app
```

Ouvrir ensuite le navigateur à l'adresse :

http://127.0.0.1:5000

### Mode simulé (Mock)

Pour tester l'application sans appeler un modèle externe et sans consommer de quota API :

```powershell
$env:LLM_MODE="mock"
$env:RAG_BACKEND="bm25"
python -m interface.app
```

Ces variables restent actives dans la fenêtre PowerShell. Pour revenir au mode réel : `Remove-Item Env:LLM_MODE, Env:RAG_BACKEND`.

Le mode mock permet de tester les parcours de démonstration et les fonctionnalités compatibles avec les réponses simulées.

**Important :** les résultats simulés ne constituent pas des analyses réglementaires réelles.

### Scénario de démonstration

1. Lancer l'application et vérifier l'indicateur de mode (`mock` ou `gemini`).
2. Créer un audit avec le cas de référence **TriCV** (recrutement : classement et rejet automatique de candidatures).
3. Montrer la trace des agents, les obligations, les sources et les informations signalées comme non établies.
4. Avant toute décision, ouvrir `http://127.0.0.1:5000/audit/<identifiant>/pdf` : la réponse attendue est `403`.
5. Relire le dossier, saisir un nom et un commentaire, valider, puis télécharger le PDF.

Un audit avec Gemini réel peut durer environ 5 minutes et dépend du quota : préparer à l'avance un PDF réel à montrer.

### Construction de l'index vectoriel (facultatif)

Le backend vectoriel s'appuie sur la base Chroma `chroma_db_structured` (collection `regulatory_documents_structured`, embeddings FastEmbed `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`). Son chemin est centralisé dans `config.DOSSIER_CHROMA`, utilisé à la fois par le script de construction, `rag/retriever.py` et `rag/search.py`.

Pour la construire (ou l'indexer) à partir des documents de `documents/` — le modèle FastEmbed est téléchargé au premier lancement :

```powershell
python -m rag.build_structured_vector_db
```

En cas d'indisponibilité de la recherche vectorielle, le projet peut utiliser BM25 selon sa configuration et ses mécanismes de repli.

---

## 🧪 10. Tests et évaluation

### Exécuter les tests automatisés

```powershell
$env:LLM_MODE="mock"
$env:RAG_BACKEND="bm25"
python -m pytest -q
```

Dernier résultat relevé le 27/12/2026 avec ces réglages : **470 tests réussis**. Ils ne mesurent pas la qualité des réponses de Gemini.

Les tests vérifient notamment les agents, les règles déterministes, la robustesse, les schémas et certaines fonctionnalités de l'application.

### Évaluation des cas de référence

```powershell
python -m evaluation.run_eval
```

Le script compare les résultats produits avec les résultats attendus sur six cas de référence, avec et sans réflexion selon la configuration de l'évaluation.

Le rapport est enregistré dans :

```text
reports/output/evaluation.md
```

⚠️ L'évaluation en mode réel peut consommer du quota API. Les résultats peuvent varier selon le modèle et les conditions d'exécution.

---

## 📜 11. Références réglementaires

Le projet s'appuie notamment sur les textes et ressources suivants :

- **RGPD** — Règlement (UE) 2016/679 relatif à la protection des données personnelles.
- **AI Act** — Règlement (UE) 2024/1689 établissant des règles harmonisées concernant l'intelligence artificielle, **modifié par le règlement (UE) 2026/1744** (JOUE du 24 juillet 2026, en vigueur le 27 juillet 2026).
- **Calendrier vérifié sur EUR-Lex (règlement (UE) 2026/1744, art. 113)** : systèmes à haut risque de l'article 6(2)/annexe III au **2 décembre 2027** ; systèmes liés aux produits de l'article 6(1)/annexe I au **2 août 2028** ; nouvelles interdictions de l'article 5, points (ba)/(bb) et paragraphes 1a/1b, au **2 décembre 2026** (les interdictions antérieures restent applicables depuis le 2 février 2025).
- **CNIL** — Guides et recommandations sur l'intelligence artificielle et les analyses d'impact.
- **G29 / WP248** — Lignes directrices concernant l'analyse d'impact relative à la protection des données.

Les références et leur applicabilité doivent être vérifiées dans les sources officielles avant toute utilisation professionnelle ou juridique.

---

## ⚠️ 12. Limites connues

- Les modèles de langage peuvent produire des erreurs ou des informations inexactes.
- Les résultats dépendent de la qualité de la description fournie.
- Les informations manquantes peuvent limiter la précision de l'analyse.
- Les quotas des fournisseurs d'API peuvent limiter les audits en mode réel.
- Le mode mock est réservé aux tests et aux démonstrations. Sa première version de brouillon contient des erreurs injectées volontairement pour montrer la boucle de réflexion : le gain mesuré en mode mock n'est pas une performance de Gemini.
- Les réponses de Gemini varient d'une exécution à l'autre ; un modèle de secours peut répondre si le quota est épuisé.
- Le Cartographe peut omettre des informations ou ne pas reconnaître certains indices (par exemple « des milliers de candidatures » pour la grande échelle).
- La détection des indices de l'article 22 ne reconnaît pas toutes les formulations (par exemple « trie automatiquement »).
- Le texte rédigé par le modèle peut contenir des répétitions ou proposer des mesures à confirmer.
- Certains articles cités ne sont vérifiés que par leur numéro, comme l'indique l'annexe du rapport.
- Les critères du G29 sont indexés sous forme de résumé de travail (`documents/complements/methode_pia_g29.md`), et non du document officiel WP248.
- La recherche vectorielle dépend de la disponibilité et de l'initialisation de ses composants.
- Les calendriers d'application et les évolutions réglementaires doivent être vérifiés sur les sources officielles.
- L'application ne remplace pas une expertise juridique.
- L'analyse doit être relue et validée par une personne compétente.
- L'interface Flask est prévue pour une démonstration locale mono-utilisateur : elle n'inclut pas d'authentification. Le nom du validateur saisi dans le formulaire n'est pas vérifié et ne constitue pas une authentification de son identité. L'application ne doit pas être exposée sur un réseau public.
- Le formulaire de décision est protégé par un jeton CSRF lié à la session ; les autres routes (lancement d'un audit) ne sont pas authentifiées.
- Sans `FLASK_SECRET_KEY`, la clé de session est aléatoire et régénérée à chaque démarrage : les jetons CSRF en cours deviennent alors invalides (recharger la page de l'audit).
- Le corpus RAG fourni n'intègre pas encore le règlement modificatif (UE) 2026/1744 : les dates et les conditions de l'article 5 modifié sont appliquées par le code (Agent 3), mais les extraits cités proviennent du corpus existant et les classifications restent à confirmer par une analyse humaine.
- La validation d'un audit génère le PDF dans un fichier temporaire, écrit un journal d'intention durable puis promeut le PDF et enregistre la décision avec son empreinte SHA-256 ; au démarrage, avant décision et avant téléchargement, les transactions incomplètes sont récupérées afin qu'un PDF incohérent ne soit jamais servi. Une décision (validation ou rejet) est définitive : elle ne peut pas être modifiée et le PDF n'est généré ou réécrit que pour un audit encore en attente.

---

## 🔭 13. Perspectives d'amélioration

Plusieurs évolutions peuvent être envisagées :

- Enrichissement du corpus réglementaire avec les documents officiels.
- Amélioration de la qualité des citations et des preuves réglementaires.
- Extension des cas de référence pour l'évaluation.
- Amélioration de la robustesse des agents.
- Ajout d'une visualisation plus détaillée des flux de données.
- Amélioration de l'expérience utilisateur.
- Renforcement de la sécurité et de la gestion des accès.
- Suivi plus détaillé de l'exécution des agents.

---

## 👩‍💻 14. Équipe du projet

**OUTIGHLI Sanae**  
**OUARRAK Layla**

Master Intelligence Artificielle  
Faculté des Sciences Ben M'Sik  
Université Hassan II de Casablanca

Encadrant : **Pr. CHEMLAL Yman**

---

<p align="center">
  <strong>AI Compliance Auditor</strong><br>
  Multi-Agent AI System for Regulatory Compliance Analysis
</p>
