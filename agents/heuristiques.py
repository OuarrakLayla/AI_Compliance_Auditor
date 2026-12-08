"""Règles par mots-clés utilisées UNIQUEMENT en mode mock (sans clé API).

Elles permettent de faire tourner tout le pipeline, les tests et l'évaluation
hors ligne. En mode Groq, ce sont les LLM qui produisent ces informations.
"""
import re
import unicodedata


def norm(texte: str) -> str:
    t = unicodedata.normalize("NFD", texte.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def contient(texte: str, *mots: str) -> bool:
    t = norm(texte)
    return any(re.search(r"\b" + re.escape(norm(m)), t) for m in mots)


MOTS_CATEGORIES = {
    "sante": ["sante", "medical", "patient", "diagnostic", "maladie", "handicap"],
    "biometrique": ["biometr", "reconnaissance faciale", "empreinte", "visage", "faciale"],
    "origine_ethnique": ["ethnique", "origine raciale"],
    "opinions_politiques": ["opinion politique", "politique"],
    "convictions_religieuses": ["religi"],
    "appartenance_syndicale": ["syndica"],
    "financiere": ["revenu", "salaire", "credit", "bancaire", "solvabilite", "financ"],
    "localisation": ["geolocalisation", "gps", "localisation", "adresse postale", "domicile"],
    "professionnelle": ["cv", "candidat", "emploi", "salarie", "recrutement", "employe"],
    "contenu_utilisateur": ["message", "conversation", "email", "texte saisi", "question", "description"],
    "connexion_technique": ["log", "journal", "trace", "adresse ip", "connexion"],
}

DOMAINES_ANNEXE_III = {
    "emploi": ["recrutement", "cv", "candidat", "licenciement", "promotion", "salarie"],
    "education": ["etudiant", "eleve", "examen", "admission", "notation des copies"],
    "services_essentiels": ["credit", "solvabilite", "assurance", "prestation sociale", "allocation"],
    "biometrie": ["biometr", "reconnaissance faciale", "identification a distance", "emotion"],
    "repression": ["police", "infraction", "enquete penale"],
    "migration": ["asile", "frontiere", "visa", "migration"],
    "justice_democratie": ["tribunal", "juge", "election"],
    "infrastructures_critiques": ["reseau electrique", "trafic routier", "eau potable"],
}


def categories_detectees(texte: str) -> list[str]:
    return [c for c, mots in MOTS_CATEGORIES.items() if contient(texte, *mots)] or ["autre"]


def domaine_annexe_iii(texte: str) -> str:
    for d, mots in DOMAINES_ANNEXE_III.items():
        if contient(texte, *mots):
            return d
    return "aucun"


def hors_ue(texte: str) -> bool:
    return contient(texte, "etats-unis", "usa", "hors ue", "groq", "openai", "chine", "inde")
