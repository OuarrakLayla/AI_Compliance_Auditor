# AI Compliance Auditor 

Système multi-agents qui analyse la conformité d'un système d'intelligence artificielle au **RGPD**, à l'**AI Act** (règlement (UE) 2024/1689) et aux recommandations de la **CNIL**, puis rédige un dossier d'analyse d'impact (AIPD) **soumis à une validation humaine** avant toute génération du rapport PDF.

> Projet du Master Intelligence Artificielle — Faculté des Sciences Ben M'Sik, Université Hassan II de Casablanca.
> Module « Systèmes agentiques », encadré par Pr. CHEMLAL Yman.
> Réalisé par OUTIGHLI Sanae et OUARRAK Layla.

L'outil aide à l'analyse ; il **ne remplace ni un DPO, ni un juriste, ni une autorité de contrôle**.

---

## Principe : « le LLM propose, le code décide »

Le modèle de langage extrait et propose ; les décisions réglementaires sont prises par des règles déterministes testées (niveau AI Act, obligation d'AIPD, grille de risque CNIL, calendrier). Chaque sortie est validée par un schéma Pydantic, et un agent critique vérifie la cohérence avant la rédaction finale.

## Architecture

```
Description du système
        │
        ▼
Agent 1  Cartographe-Flux          données, finalités, flux, transferts hors UE
        ▼
Agent 2  Vérificateur-Base-Légale  base légale par finalité (RAG : RGPD, AI Act, CNIL)
        ▼
Agent 3  Évaluateur-Risque         niveau AI Act, critères G29, AIPD, risques CNIL
        ▼
Agent 4  Rédacteur-AIPD  ⇄  Agent Critique   (réflexion, nombre de révisions limité)
        ▼
Validation humaine (HITL)  ──►  Rapport PDF
```

Orchestration : **LangGraph**. Traçabilité : chaque étape est enregistrée en JSON Lines (`traces/`).

| Agent | Rôle |
|---|---|
| Agent 1 — Cartographe-Flux | Extrait les données traitées, les finalités, les flux et les transferts. |
| Agent 2 — Vérificateur-Base-Légale | Identifie la base légale de chaque finalité avec des sources citées (RAG). |
| Agent 3 — Évaluateur-Risque | Classe le système (interdit, haut risque, transparence, minimal), applique les critères G29 et la grille de risque CNIL. |
| Agent 4 — Rédacteur-AIPD | Rédige l'AIPD en six sections, avec risques résiduels et plan d'action. |
| Agent Critique | Contrôle de cohérence déterministe entre les agents ; relance la rédaction si besoin. |

## Fonctionnalités

- Analyse complète d'un système d'IA décrit en langage naturel.
- Garde-fous déterministes, dont un filet de sécurité pour les pratiques interdites évidentes (notation sociale).
- Prise en compte explicite de l'information manquante : les critères non établis ne sont jamais présentés comme acquis.
- Interface web : accueil, assistant, nouvel audit, historique, dossier détaillé.
- Validation humaine obligatoire : le PDF est refusé (403) tant que l'audit n'est pas validé.
- Rapport PDF et traces d'exécution (durée, tokens, entrée et sortie de chaque étape).
- Évaluation sur 6 cas de référence, sans et avec réflexion.
- Mode simulé (mock) hors ligne pour les tests et la démonstration, sans consommer de quota.

## Installation

Prérequis : Python 3.11 ou plus récent.

```powershell
git clone <url-du-depot>
cd AI_Compliance_Auditor_final
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Renseignez ensuite votre clé dans le fichier `.env` (voir la section suivante). Sans clé, l'application démarre en **mode simulé**.

## Configuration (`.env`)

| Variable | Rôle | Défaut |
|---|---|---|
| `LLM_PROVIDER` | `gemini` ou `groq` | `gemini` |
| `LLM_API_KEY` (ou `GEMINI_API_KEY` / `GROQ_API_KEY`) | Clé de l'API du fournisseur | vide (mode simulé) |
| `LLM_MODEL`, `MODELE_PETIT` | Modèles utilisés | selon le fournisseur |
| `MODELE_SECOURS` | Modèle de repli en cas d'erreur 503 ou de quota | vide |
| `LLM_MODE` | Pour forcer `mock` | auto |
| `RAG_BACKEND` | `auto`, `vectoriel` ou `bm25` | `auto` |
| `TOP_K_RAG` | Nombre d'extraits réglementaires récupérés | `4` |
| `MAX_ITERATIONS_REFLEXION` | Révisions maximales de l'AIPD | `2` |
| `MAX_REESSAIS_JSON` | Nouvelles tentatives si le JSON du LLM est invalide | `2` |

Le fichier `.env` contient des secrets : **ne le versionnez jamais** (il est dans `.gitignore`, ainsi que `traces/`).

## Utilisation

Interface web :

```powershell
python -m interface.app
```

Ouvrez http://127.0.0.1:5000.

| Page | Contenu |
|---|---|
| `/` | Accueil : compteurs et derniers audits |
| `/assistant` | Exemples, saisie, résultat et trace des agents sur une seule page |
| `/nouveau` | Formulaire structuré de description du système |
| `/audits` | Historique avec filtre par statut et recherche |
| `/audit/<id>` | Résultats détaillés de chaque agent et revue humaine |
| `/audit/<id>/pdf` | Rapport PDF (uniquement si l'audit est validé) |

Pour tester sans appel au modèle (aucun quota consommé) :

```powershell
$env:LLM_MODE="mock"; python -m interface.app
```

Base vectorielle (facultatif, sinon repli automatique sur BM25) :

```powershell
python -m rag.build_local_vector_db
```

## Tests et évaluation

```powershell
python -m pytest -q
```

Les tests s'exécutent en mode simulé : ils n'appellent pas le modèle et ne consomment pas de quota.

Évaluation sur les 6 cas de référence (appelle le vrai modèle, donc consomme du quota) :

```powershell
python -m evaluation.run_eval
```

Le résultat est écrit dans `reports/output/evaluation.md`. Il compare le niveau AI Act et l'AIPD obtenus à ceux attendus, et note la qualité sur cinq critères, sans puis avec réflexion. Les résultats varient d'une exécution à l'autre : ils sont indicatifs.

## Structure du projet

```
agents/          agents 1 à 4, critique, règles déterministes
orchestration/   graphe LangGraph
rag/             corpus, indexation, recherche (Chroma + FastEmbed, repli BM25)
schemas/         contrats Pydantic entre les agents
core/            client LLM (réessais, repli, mock) et traçabilité
reports/         file de revue humaine, génération du PDF
interface/       application Flask (routes et templates)
evaluation/      cas de test et script d'évaluation
documents/       textes réglementaires (RGPD, AI Act, CNIL) et compléments
tests/           tests unitaires et d'interface
cas/             exemple d'auto-évaluation
docs/            documentation d'architecture
```

## Limites connues

- Le modèle peut se tromper : tout dossier doit être relu et validé par un humain (DPO ou juriste).
- Le quota gratuit de l'API Gemini limite le nombre d'audits par jour.
- Le mode simulé sert uniquement aux tests et à la démonstration ; ses résultats ne sont pas des résultats finaux.
- Le calendrier de l'AI Act (règlement (UE) 2026/1744) doit être revérifié sur EUR-Lex avant toute utilisation officielle.
- `documents/complements/methode_pia_g29.md` est un résumé de travail à remplacer par les documents officiels de la CNIL (PIA) et du WP248.
- L'audit s'exécute en un seul appel : l'interface n'affiche pas de progression en temps réel.

## Sources réglementaires

- Règlement (UE) 2016/679 (RGPD)
- Règlement (UE) 2024/1689 (AI Act) et son annexe III
- Fiches et guides de la CNIL sur l'IA et l'analyse d'impact (AIPD/PIA)
- Lignes directrices WP248 du G29 (critères de l'AIPD)

## Auteures

OUTIGHLI Sanae et OUARRAK Layla — Master Intelligence Artificielle, Université Hassan II de Casablanca.
