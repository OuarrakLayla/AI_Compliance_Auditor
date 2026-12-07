
import os
import time
from dotenv import load_dotenv
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_chroma import Chroma

from knowledge_base import load_documents, split_documents

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise ValueError("GEMINI_API_KEY introuvable dans .env")

embeddings = GoogleGenerativeAIEmbeddings(
    model="gemini-embedding-001",
    google_api_key=api_key,
    task_type="RETRIEVAL_DOCUMENT"
)

print("1. Chargement des documents...")
documents = load_documents()
print(f"Pages chargées : {len(documents)}")

print("\n2. Découpage...")
chunks = split_documents(documents)
print(f"Chunks générés : {len(chunks)}")

print("\n3. Connexion à ChromaDB...")

db = Chroma(
    collection_name="regulatory_documents",
    embedding_function=embeddings,
    persist_directory="chroma_db"
)

# Reprendre à partir des chunks déjà enregistrés
start_index = db._collection.count()
total = len(chunks)

print(f"Chunks déjà enregistrés : {start_index}/{total}")

if start_index >= total:
    print("La base vectorielle est déjà complète !")
else:
    batch_size = 10

    print("\n4. Enregistrement des embeddings...")

    for start in range(start_index, total, batch_size):

        batch = chunks[start:start + batch_size]

        texts = [item["content"] for item in batch]
        metadatas = [item["metadata"] for item in batch]

        ids = [
            f"chunk-{i:05d}"
            for i in range(start, start + len(batch))
        ]

        # Réessayer en cas de dépassement du quota
        while True:
            try:
                db.add_texts(
                    texts=texts,
                    metadatas=metadatas,
                    ids=ids
                )
                break

            except Exception as error:
                message = str(error)

                if "429" in message or "RESOURCE_EXHAUSTED" in message:
                    print("\nLimite Gemini atteinte.")
                    print("Pause de 65 secondes avant de réessayer...")
                    time.sleep(65)
                else:
                    raise

        end = start + len(batch)
        print(f"Progression : {end}/{total} chunks enregistrés")

        if end < total:
            time.sleep(8)

print("\nVérification finale...")
print("Total enregistré :", db._collection.count())
print("Total attendu :", total)

if db._collection.count() == total:
    print("\nSUCCÈS : base vectorielle complète !")
else:
    print("\nLa base n'est pas encore complète.")
