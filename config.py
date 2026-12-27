"""Configuration centrale du projet."""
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
# Base vectorielle structurée du RAG (lue par rag/search.py et rag/retriever.py, construite par rag/build_structured_vector_db.py)
DOSSIER_CHROMA = RACINE / "chroma_db_structured"
FICHIER_CACHE_CORPUS = RACINE / ".cache_corpus.json"

# Clés API
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()

# Compatibilité avec l'ancienne variable LLM_API_KEY
LLM_PROVIDER = os.getenv(
    "LLM_PROVIDER",
    "gemini" if GEMINI_API_KEY else "groq"
).strip().lower()

if LLM_PROVIDER == "gemini":
    LLM_API_KEY = GEMINI_API_KEY or os.getenv("LLM_API_KEY", "").strip()
elif LLM_PROVIDER == "groq":
    LLM_API_KEY = GROQ_API_KEY or os.getenv("LLM_API_KEY", "").strip()
else:
    LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()

# Mode mock si aucune clé API n'est disponible
LLM_MODE = os.getenv(
    "LLM_MODE",
    LLM_PROVIDER if LLM_API_KEY else "mock"
).strip().lower()

# Modèles
if LLM_PROVIDER == "gemini":
    MODELE_DEFAUT = "gemini-3.8-flash"
    SECOURS_DEFAUT = "gemini-3.5-flash,gemini-3.5-flash-lite,gemini-3.1-flash-lite"
else:
    MODELE_DEFAUT = "llama-3.3-70b-versatile"
    SECOURS_DEFAUT = "llama-3.1-8b-instant"

MODELE_PETIT = os.getenv("MODELE_PETIT") or MODELE_DEFAUT
MODELE_GRAND = (
    os.getenv("LLM_MODEL")
    or os.getenv("MODELE_GRAND")
    or MODELE_DEFAUT
)
# Modèles essayés dans l'ordre si le modèle demandé reste indisponible
MODELE_SECOURS = os.getenv("MODELE_SECOURS", "").strip() or SECOURS_DEFAUT

RAG_BACKEND = os.getenv("RAG_BACKEND", "auto").strip().lower()
TOP_K_RAG = int(os.getenv("TOP_K_RAG", "4"))
MAX_ITERATIONS_REFLEXION = int(os.getenv("MAX_ITERATIONS_REFLEXION", "2"))
MAX_REESSAIS_JSON = int(os.getenv("MAX_REESSAIS_JSON", "2"))


def _booleen(valeur: str) -> bool:
    return valeur.strip().lower() in ("1", "true", "oui", "yes", "on")


# Interface Flask (démonstration locale). Sans clé, app.py génère une clé aléatoire éphémère.
FLASK_SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "").strip()
FLASK_DEBUG = _booleen(os.getenv("FLASK_DEBUG", ""))