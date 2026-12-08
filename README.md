# AI Compliance Auditor — Projet 50

Auto-évaluation de la conformité (RGPD, AI Act, CNIL) d'un système multi-agents à son propre cadre réglementaire.
Agents : Cartographe-Flux → Vérificateur-Base-Légale → Évaluateur-Risque → Rédacteur-AIPD (+ critique de réflexion),
orchestrés par LangGraph, avec validation humaine avant tout PDF.

## Installation
```bash
pip install -r requirements.txt
cp .env.example .env        # renseigner LLM_API_KEY (sinon mode simulé hors ligne)
```

## Utilisation
```bash
python -m rag.build_local_vector_db   # (optionnel) base vectorielle Chroma ; sinon repli BM25 automatique
python -m interface.app               # interface Flask : http://127.0.0.1:5000
python -m evaluation.run_eval         # évaluation -> reports/output/evaluation.md
pytest -q                             # tests
```

## Structure
`agents/` · `orchestration/` · `rag/` · `schemas/` · `core/` · `reports/` · `interface/` · `evaluation/` · `tests/` · `cas/` · `documents/` · `docs/architecture.md`

Détail et provenance (dépôt d'origine vs ajouts) : `docs/architecture.md`.

## Limites connues
- Sans clé LLM, le mode simulé (heuristiques) sert aux tests ; ses métriques ne sont pas des résultats finaux.
- `documents/complements/methode_pia_g29.md` est un résumé de travail : le remplacer par les PDF officiels CNIL (PIA) / WP248.
