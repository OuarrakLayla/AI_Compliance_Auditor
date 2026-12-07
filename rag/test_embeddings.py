
import os
from dotenv import load_dotenv
from langchain_google_genai import GoogleGenerativeAIEmbeddings

# Charger la clé API depuis .env
load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise ValueError("La clé GEMINI_API_KEY est introuvable dans .env")

# Initialiser le modèle d'embeddings Gemini
embeddings = GoogleGenerativeAIEmbeddings(
    model="gemini-embedding-001",
    google_api_key=api_key,
    task_type="RETRIEVAL_DOCUMENT"
)

# Tester sur un seul texte
texte = "Le RGPD protège les données personnelles."

print("Génération de l'embedding...")

vecteur = embeddings.embed_query(texte)

print("Test réussi !")
print("Dimension du vecteur :", len(vecteur))
print("Premières valeurs :", vecteur[:5])
