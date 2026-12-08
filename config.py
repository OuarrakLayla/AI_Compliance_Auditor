"""Configuration centrale du projet (lue dans .env, voir .env.example).

Variables du dépôt d'origine conservées : LLM_PROVIDER, LLM_API_KEY, LLM_MODEL.
Sans clé API, le projet tourne en mode "mock" (règles déterministes) : pratique
pour les tests, la démo hors ligne et le développement.
"""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

RACINE = Path(__file__).resolve().parent
DOSSIER_DOCUMENTS = RACINE / "documents"
DOSSIER_TRACES = RACINE / "traces"
DOSSIER_RAPPORTS = RACINE / "reports" / "output"
FICHIER_REVUE = RACINE / "reports" / "file_revue.json"
DOSSIER_CHROMA = RACINE / "chroma_db_local"          # base vectorielle (rag/build_local_vector_db.py)
FICHIER_CACHE_CORPUS = RACINE / ".cache_corpus.json"  # cache d'extraction des PDF (repli BM25)

# --- LLM -------------------------------------------------------------------
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").strip().lower() or "groq"
LLM_API_KEY = os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY", "")
LLM_MODE = os.getenv("LLM_MODE", "groq" if LLM_API_KEY else "mock")

# Routage de modèles (Chapitre 1, §4.3) : petit modèle pour l'extraction,
# grand modèle (LLM_MODEL) pour le raisonnement juridique et la rédaction.
MODELE_PETIT = os.getenv("MODELE_PETIT", "llama-3.1-8b-instant")
MODELE_GRAND = os.getenv("LLM_MODEL") or os.getenv("MODELE_GRAND", "llama-3.3-70b-versatile")

# --- RAG -------------------------------------------------------------------
# "auto" : vectoriel (Chroma + FastEmbed) si chroma_db_local existe, sinon BM25 sur les PDF.
RAG_BACKEND = os.getenv("RAG_BACKEND", "auto").strip().lower()
TOP_K_RAG = int(os.getenv("TOP_K_RAG", "4"))

# --- Garde-fous (Chapitre 2 §1.2, Chapitre 3 §2.7) ----------------------------
MAX_ITERATIONS_REFLEXION = int(os.getenv("MAX_ITERATIONS_REFLEXION", "2"))
MAX_REESSAIS_JSON = int(os.getenv("MAX_REESSAIS_JSON", "2"))

for d in (DOSSIER_TRACES, DOSSIER_RAPPORTS):
    d.mkdir(parents=True, exist_ok=True)
