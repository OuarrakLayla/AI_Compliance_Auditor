from langchain_community.embeddings.fastembed import FastEmbedEmbeddings

print("Chargement du modèle local...")

embeddings = FastEmbedEmbeddings(
    model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)

texte = "Le RGPD protège les données personnelles."

print("Génération de l'embedding...")

vecteur = embeddings.embed_query(texte)

print("\nTest réussi !")
print("Dimension du vecteur :", len(vecteur))
print("Premières valeurs :", vecteur[:5])