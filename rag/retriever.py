from langchain_community.embeddings.fastembed import FastEmbedEmbeddings
from langchain_chroma import Chroma


# Chargement du modèle local
embeddings = FastEmbedEmbeddings(
    model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)


# Connexion à la base vectorielle
db = Chroma(
    collection_name="regulatory_documents_local",
    embedding_function=embeddings,
    persist_directory="chroma_db_local"
)


def search_regulations(question: str, k: int = 5):
    """
    Recherche les passages réglementaires pertinents.

    Args:
        question: Question posée par un agent.
        k: Nombre de passages à récupérer.

    Returns:
        Liste des passages avec leurs sources et pages.
    """

    results = db.similarity_search(question, k=k)

    passages = []

    for doc in results:
        passages.append({
            "content": doc.page_content,
            "source": doc.metadata.get("source", "Source inconnue"),
            "page": doc.metadata.get("page", "Page inconnue")
        })

    return passages