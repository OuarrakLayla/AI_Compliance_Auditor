
from pathlib import Path

from langchain_community.embeddings.fastembed import FastEmbedEmbeddings
from langchain_chroma import Chroma

from rag.corpus import charger_corpus


# Nouvelle base : on ne touche pas à chroma_db_local
RACINE = Path(__file__).resolve().parent.parent
CHROMA_DIR = str(RACINE / "chroma_db_structured")

COLLECTION_NAME = "regulatory_documents_structured"

print("1. Chargement du modèle FastEmbed...")

embeddings = FastEmbedEmbeddings(
    model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)

print("\n2. Chargement du corpus juridique structuré...")

extraits = charger_corpus()

print(f"Nombre d'extraits : {len(extraits)}")

if not extraits:
    raise RuntimeError("Le corpus juridique est vide.")

print("\n3. Préparation des textes et métadonnées...")

texts = []
metadatas = []

for extrait in extraits:
    if not extrait.texte.strip():
        continue

    texts.append(extrait.texte)

    metadatas.append({
        "source": extrait.source or "Inconnue",
        "article": extrait.article or "Non identifié",
        "titre": extrait.titre or "Sans titre",
        "document": extrait.document or "Inconnu",
        "page": extrait.page if extrait.page is not None else -1
    })

print(f"Extraits à indexer : {len(texts)}")

print("\n4. Création de la nouvelle base vectorielle...")

db = Chroma(
    collection_name=COLLECTION_NAME,
    embedding_function=embeddings,
    persist_directory=CHROMA_DIR
)

# Ajout par lots pour limiter la mémoire utilisée
batch_size = 50

for start in range(0, len(texts), batch_size):
    fin = min(start + batch_size, len(texts))

    batch_texts = texts[start:fin]
    batch_metadatas = metadatas[start:fin]
    batch_ids = [
        f"structured-chunk-{i}"
        for i in range(start, fin)
    ]

    db.add_texts(
        texts=batch_texts,
        metadatas=batch_metadatas,
        ids=batch_ids
    )

    print(f"Progression : {fin}/{len(texts)}")

print("\nBase vectorielle structurée créée !")
print("Collection :", db._collection.name)
print("Nombre total de vecteurs :", db._collection.count())
print("Dossier :", CHROMA_DIR)
