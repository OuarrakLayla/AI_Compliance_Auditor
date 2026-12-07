from langchain_community.embeddings.fastembed import FastEmbedEmbeddings
from langchain_chroma import Chroma

print("Chargement du modèle local...")

embeddings = FastEmbedEmbeddings(
    model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)

print("\nConnexion à la base vectorielle...")

db = Chroma(
    collection_name="regulatory_documents_local",
    embedding_function=embeddings,
    persist_directory="chroma_db_local"
)

question = "Quelles sont les obligations du RGPD concernant les données personnelles ?"

print("\nQuestion :", question)
print("\nRecherche des 3 passages les plus pertinents...\n")

results = db.similarity_search(question, k=3)

for i, doc in enumerate(results, start=1):
    print(f"\n--- Résultat {i} ---")
    print("Source :", doc.metadata["source"])
    print("Page :", doc.metadata["page"])
    print("Contenu :")
    print(doc.page_content[:700])
    print("-" * 60)