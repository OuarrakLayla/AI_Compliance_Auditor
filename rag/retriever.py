"""Recherche vectorielle dans la base Chroma structurée.

Chargement paresseux : importer ce module ne charge ni FastEmbed ni Chroma.
La base (chemin : config.DOSSIER_CHROMA) n'est ouverte qu'au premier appel à
search_regulations(), puis réutilisée.
"""
from functools import lru_cache

import config

# Même collection et même modèle que lors de la construction (rag/build_structured_vector_db.py)
COLLECTION_NAME = "regulatory_documents_structured"
MODELE_EMBEDDINGS = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


@lru_cache(maxsize=1)
def _ouvrir_base(dossier: str):
    """Ouvre la collection Chroma du dossier donné (appelé au premier besoin seulement)."""
    from langchain_chroma import Chroma
    from langchain_community.embeddings.fastembed import FastEmbedEmbeddings

    embeddings = FastEmbedEmbeddings(model_name=MODELE_EMBEDDINGS)
    return Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=embeddings,
        persist_directory=dossier,
    )


def search_regulations(question: str, k: int = 5):
    """Recherche des passages dans la base juridique structurée."""

    results = _ouvrir_base(str(config.DOSSIER_CHROMA)).similarity_search(question, k=k)

    passages = []

    for doc in results:
        passages.append({
            "content": doc.page_content,
            "source": doc.metadata.get("source", "Source inconnue"),
            "article": doc.metadata.get("article", "Non identifié"),
            "titre": doc.metadata.get("titre", "Sans titre"),
            "document": doc.metadata.get("document", "Inconnu"),
            "page": doc.metadata.get("page", "Page inconnue")
        })

    return passages
