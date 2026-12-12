"""Configuration pytest.

Les tests utilisent toujours le RAG BM25 : aucun téléchargement de modèle
d'embeddings (FastEmbed / Hugging Face), aucun accès réseau, résultats reproductibles.

Cette configuration ne s'applique qu'à pytest. Les audits réels (Flask, ligne de
commande) gardent le comportement défini par config.RAG_BACKEND.
"""
import os

os.environ["RAG_BACKEND"] = "bm25"

import config  # noqa: E402

config.RAG_BACKEND = "bm25"