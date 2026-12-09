
from langchain_community.embeddings.fastembed import FastEmbedEmbeddings
from langchain_chroma import Chroma
from pathlib import Path

# Chemin de la nouvelle base vectorielle structurée
RACINE = Path(__file__).resolve().parent.parent
CHROMA_DIR = str(RACINE / "chroma_db_structured")

# Même collection et même modèle que lors de la construction
COLLECTION_NAME = "regulatory_documents_structured"

embeddings = FastEmbedEmbeddings(
    model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)

db = Chroma(
    collection_name=COLLECTION_NAME,
    embedding_function=embeddings,
    persist_directory=CHROMA_DIR
)


def search_regulations(question: str, k: int = 5):
    """Recherche des passages dans la base juridique structurée."""

    results = db.similarity_search(question, k=k)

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
