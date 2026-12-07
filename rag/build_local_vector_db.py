from langchain_community.embeddings.fastembed import FastEmbedEmbeddings
from langchain_chroma import Chroma

from knowledge_base import load_documents, split_documents

print("1. Chargement du modèle local...")

embeddings = FastEmbedEmbeddings(
    model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)

print("\n2. Chargement des documents PDF...")

documents = load_documents()
print(f"Pages chargées : {len(documents)}")

chunks = split_documents(documents)
print(f"Chunks créés : {len(chunks)}")

print("\n3. Création de la base vectorielle locale...")

db = Chroma(
    collection_name="regulatory_documents_local",
    embedding_function=embeddings,
    persist_directory="chroma_db_local"
)

existing_count = db._collection.count()
print(f"Chunks déjà enregistrés : {existing_count}")

batch_size = 50

for start in range(existing_count, len(chunks), batch_size):
    batch = chunks[start:start + batch_size]

    texts = [chunk["content"] for chunk in batch]
    metadatas = [chunk["metadata"] for chunk in batch]
    ids = [f"local-chunk-{i}" for i in range(start, start + len(batch))]

    db.add_texts(
        texts=texts,
        metadatas=metadatas,
        ids=ids
    )

    print(f"Progression : {min(start + len(batch), len(chunks))}/{len(chunks)}")

print("\nBase vectorielle locale créée !")
print("Nombre total de chunks :", db._collection.count())