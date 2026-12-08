# Architecture — Projet 50

## 1. Schéma (convention tricolore du cours)

Rouge = entrées externes · Gris = inférences LLM (non déterministes) · Vert = outils déterministes.
Pointillés = humain dans la boucle.

```mermaid
flowchart LR
    IN["Description du système<br/>(formulaire Flask)"]:::rouge

    subgraph LG["LangGraph — orchestrateur (topologie superviseur)"]
      A1["Agent 1<br/>Cartographe-Flux<br/>petit modèle"]:::gris
      A2["Agent 2<br/>Vérificateur-Base-Légale"]:::gris
      A3["Agent 3<br/>Évaluateur-Risque<br/>(LLM juge)"]:::gris
      R3["Règles AI Act / G29 / CNIL<br/>(code calcule)"]:::vert
      A4["Agent 4<br/>Rédacteur-AIPD"]:::gris
      CR["Critique déterministe<br/>regex + référentiel + cohérence"]:::vert
      RAG["Outil RAG<br/>RGPD · AI Act · CNIL"]:::vert
    end

    HITL["Revue humaine<br/>DPO : valider / rejeter"]:::humain
    PDF["Rapport PDF<br/>ReportLab"]:::vert
    TR["Traces JSONL"]:::vert

    IN --> A1 --> A2 --> A3 --> R3 --> A4 --> CR
    CR -- "erreurs et itération < MAX" --> A4
    CR -- "OK ou plafond atteint" --> HITL
    HITL -- "validé" --> PDF
    RAG -.-> A2 & A3 & A4
    LG -.-> TR

    classDef rouge fill:#E53E3E,color:#fff,stroke:#E53E3E
    classDef gris fill:#4A5568,color:#fff,stroke:#4A5568
    classDef vert fill:#38A169,color:#fff,stroke:#38A169
    classDef humain fill:#fff,color:#1A202C,stroke:#4A5568,stroke-dasharray:5 5
```

## 2. Rôle et contrat de chaque composant

| Composant | Nature | Entrée | Sortie (Pydantic) |
|---|---|---|---|
| Agent 1 Cartographe-Flux | LLM 8B | `DescriptionSysteme` | `Cartographie` (finalités, données + catégories, flux, hors UE) |
| Agent 2 Vérificateur-Base-Légale | LLM 70B + RAG | Cartographie | `VerificationBaseLegale` (base art. 6 par finalité, art. 9, transferts) |
| Agent 3 Évaluateur-Risque | LLM 70B + RAG + **règles** | Cartographie + base légale | `EvaluationRisque` (niveau AI Act, G29, AIPD obligatoire, 3 risques CNIL) |
| Agent 4 Rédacteur-AIPD | LLM 70B + RAG | tout l'état (+ critique si révision) | `AIPD` (6 sections) |
| Critique | Code (+ LLM optionnel) | AIPD + état | `Critique` (erreurs déterministes) |
| RAG | Code (BM25) | requête | `list[Extrait]` |
| File de revue | Code | `EtatAudit` | statut `en_attente` → `valide` / `rejete` |
| PDF | Code | état validé | fichier `AIPD_<id>.pdf` |

## 3. Justification des choix

**Niveau d'autonomie : faible à semi (Chapitre 1 §3).** L'ordre des agents est fixé par le code
et la boucle de réflexion est bornée. En conformité, la prévisibilité et la traçabilité priment
sur l'adaptabilité ; c'est le « paradoxe de l'entreprise » du cours.

**Topologie superviseur (Chapitre 5 §5.2).** L'orchestrateur LangGraph détient l'état global
(`EtatAudit`) ; les agents ne se parlent pas directement, ont des contextes étanches et un prompt
spécialisé chacun. Cela évite la saturation du contexte et les interférences d'instructions
(« sois exhaustif » pour la cartographie, « sois prudent » pour l'évaluation).

**Le LLM juge, le code calcule (Chapitres 1 et 2).** L'Agent 3 note les critères G29 en 0/1
et les risques en 1-4 ; le code additionne, applique les seuils et classe. Les verdicts sont donc
reproductibles et testables unitairement (`tests/test_projet.py`).

**Réflexion avec rétroaction externe (Chapitre 2 §4).** Une critique purement LLM ne détecterait
pas un article inventé (comme l'erreur `qty_delta` du cours, l'erreur est invisible à la relecture).
Le code confronte chaque article cité au référentiel du corpus et chaque verdict à l'évaluation.
Chaque erreur exacte est renvoyée au Rédacteur, au plus `MAX_ITERATIONS_REFLEXION` fois.

**Human-in-the-loop (Chapitre 1 §5.2).** Une AIPD engage la responsabilité du responsable du
traitement : le système dépose le rapport au statut `en_attente`, et seul un humain peut le valider.
Le PDF n'est généré qu'après validation : l'autorisation d'agir est séparée de la capacité de rédiger.

**Robustesse.** Sortie JSON forcée et validée par Pydantic ; en cas d'échec, l'erreur de validation
est renvoyée au modèle (réessai borné). Une étape en échec arrête le graphe au lieu de propager
une donnée fausse. Toutes les étapes sont tracées en JSONL.

**Routage de modèles (Chapitre 1 §4.3).** Un modèle 8B pour l'extraction (Cartographe, remarques
de critique), un 70B pour le raisonnement juridique et la rédaction.

## 4. Auto-évaluation : le système s'audite lui-même

Le cas `cas/auto_evaluation.json` décrit ce système. Résultats attendus et obtenus :
- **AI Act : risque minimal** — aucun domaine de l'annexe III, pas de décision automatisée, pas d'interaction
  avec le grand public ;
- **transfert hors UE détecté** (API Groq aux États-Unis) → mesures : pseudonymisation avant envoi,
  vérification de l'encadrement du transfert (art. 44 à 49 RGPD) ;
- **AIPD non obligatoire mais recommandée** (1 critère G29 : usage innovant).

## 5. Évaluation

`python -m evaluation.run_eval` produit `reports/output/evaluation.md` :
- exactitude du niveau AI Act et de l'AIPD obligatoire sur 6 cas avec vérité terrain ;
- grille binaire 0/1 sur 5 critères, chaque AIPD jugée isolément (pas de biais de position) ;
- comparaison sans / avec réflexion (note de la grille et erreurs restantes).

## 6. Intégration au dépôt AI_Compliance_Auditor

| Provenance | Éléments |
|---|---|
| Dépôt d'origine (binôme) | `documents/` (PDF RGPD, AI Act, CNIL), `rag/` (chargement, Chroma + FastEmbed, retriever), `schemas/legal_analysis.py` (contrat de l'Agent 2) |
| Ajouté | `agents/` 1, 3, 4 + critique, `orchestration/graph.py` (LangGraph), `core/` (LLM Groq/mock, traces), `reports/` (file de revue HITL + PDF), `interface/` Flask, `evaluation/`, `tests/`, `cas/`, `config.py` |
| Pont | `rag/corpus.py` (PDF → passages étiquetés article/page + référentiel des articles réels), `rag/search.py` (façade : vectoriel si la base existe, sinon BM25) |

Le critique vérifie les articles cités contre le référentiel **extrait des PDF réels**.
Les obligations de l'Agent 2 (`LegalAnalysis`) sont contrôlées par le code : document + page doivent
provenir des passages récupérés, sinon statut « non déterminé ».
