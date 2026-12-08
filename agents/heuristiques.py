
"""
Règles par mots-clés utilisées UNIQUEMENT en mode mock (sans clé API).

Elles permettent de faire tourner le pipeline, les tests et l'évaluation
hors ligne.

En mode LLM, les agents produisent leurs propres analyses.

Convention des mots-clés (texte normalisé : minuscules, sans accents) :
- "mot"  : début de mot (comportement d'origine, utile pour les radicaux :
            "biometr" détecte "biométrique") ;
- "=mot" : mot entier, pluriel en « s » toléré
            (évite "usa" dans "usage").
"""

import re
import unicodedata


# ---------------------------------------------------------------------------
# 1. Normalisation et recherche de mots-clés
# ---------------------------------------------------------------------------

def norm(texte: str) -> str:
    """Normalise un texte : minuscules, suppression des accents
    et harmonisation des apostrophes.
    """
    t = unicodedata.normalize("NFD", texte.lower())

    t = "".join(
        c for c in t
        if unicodedata.category(c) != "Mn"
    )

    return t.replace("’", "'").replace("‘", "'")

def _motif(mot: str) -> str:
    """
    Construit une expression régulière.

    'mot'  : début de mot.
    '=mot' : mot entier avec pluriel en s facultatif.
    """
    m = norm(mot)

    if m.startswith("="):
        return r"\b" + re.escape(m[1:]) + r"s?\b"

    return r"\b" + re.escape(m)


def contient(texte: str, *mots: str) -> bool:
    """Retourne True si au moins un mot-clé est présent."""
    t = norm(texte)

    return any(
        re.search(_motif(m), t)
        for m in mots
    )


# ---------------------------------------------------------------------------
# 2. Catégories de données personnelles
# ---------------------------------------------------------------------------

MOTS_CATEGORIES = {
    "sante": [
        "sante", "medical", "patient", "diagnostic",
        "maladie", "handicap"
    ],

    "biometrique": [
        "biometr", "reconnaissance faciale",
        "empreinte digitale", "empreintes digitales",
        "visage"
    ],

    "origine_ethnique": [
        "ethnique", "origine raciale"
    ],

    "opinions_politiques": [
        "opinion politique", "opinions politiques",
        "orientation politique", "affiliation politique"
    ],

    "convictions_religieuses": [
        "religi"
    ],

    "appartenance_syndicale": [
        "syndica"
    ],

    "financiere": [
        "revenu", "salaire", "=credit", "bancaire",
        "solvabilite", "financier", "financiere"
    ],

    "localisation": [
        "geolocalisation", "=gps", "localisation",
        "adresse postale", "domicile"
    ],

    "professionnelle": [
        "=cv", "candidat", "=emploi", "salarie",
        "recrutement", "employe"
    ],

    "identification": [
        "etat civil", "identite",
        "date de naissance", "prenom",
        "nom complet", "numero d'identification"
    ],

    "contact": [
        "courriel", "=email", "=e-mail",
        "telephone", "adresse mail"
    ],

    "contenu_utilisateur": [
        "message", "conversation",
        "texte saisi", "question"
    ],

    "connexion_technique": [
        "=log", "journalisation", "=journal",
        "journaux", "=trace", "adresse ip",
        "=connexion"
    ],
}


def categories_detectees(
    texte: str,
    sinon_autre: bool = False
) -> list[str]:
    """
    Détecte les catégories de données par mots-clés.

    sinon_autre=False :
        Retourne [] si aucune catégorie n'est détectée.

    sinon_autre=True :
        Retourne ["autre"] si aucune catégorie n'est détectée.

    Important :
        Une liste vide ne signifie pas qu'il n'existe aucune donnée
        personnelle. Elle signifie seulement qu'aucune catégorie
        n'a été détectée par les heuristiques.
    """

    trouvees = [
        categorie
        for categorie, mots in MOTS_CATEGORIES.items()
        if contient(texte, *mots)
    ]

    if trouvees:
        return trouvees

    return ["autre"] if sinon_autre else []


# ---------------------------------------------------------------------------
# 3. Domaines de l'Annexe III de l'AI Act
# ---------------------------------------------------------------------------

DOMAINES_ANNEXE_III = {
    "emploi": [
        "recrutement", "=cv", "candidat",
        "licenciement", "=emploi", "salarie",
        "evaluation des salaries"
    ],

    "education": [
        "etudiant", "ecole", "scolaire",
        "lycee", "universit", "notation des copies"
    ],

    "services_essentiels": [
        "=credit", "solvabilite", "assurance maladie",
        "assurance vie", "prestation sociale",
        "allocation sociale", "aide sociale"
    ],

    "biometrie": [
        "biometr", "reconnaissance faciale",
        "identification a distance",
        "reconnaissance des emotions",
        "analyse des emotions"
    ],

    "repression": [
        "=police", "forces de l'ordre",
        "infraction", "enquete penale"
    ],

    "migration": [
        "=asile", "frontiere", "=visa",
        "migrant", "immigration"
    ],

    "justice_democratie": [
        "=tribunal", "tribunaux", "=juge",
        "=election", "electoral"
    ],

    "infrastructures_critiques": [
        "reseau electrique", "trafic routier",
        "eau potable"
    ],
}


def _scores_domaines(texte: str) -> dict[str, int]:
    """Calcule le nombre de mots-clés détectés par domaine."""

    return {
        domaine: sum(
            1 for mot in mots
            if contient(texte, mot)
        )
        for domaine, mots in DOMAINES_ANNEXE_III.items()
    }


def domaines_detectes(texte: str) -> list[str]:
    """
    Retourne tous les domaines contenant au moins un mot-clé.

    Cette détection est indicative et ne constitue pas
    une classification juridique au titre de l'AI Act.
    """

    scores = _scores_domaines(texte)

    return [
        domaine
        for domaine, score in scores.items()
        if score > 0
    ]


def domaine_annexe_iii(texte: str) -> str:
    """
    Retourne le domaine ayant le plus de mots-clés détectés.

    En cas d'égalité, le premier domaine dans le dictionnaire
    est retourné.

    Retourne 'aucun' si aucun domaine n'est détecté.
    """

    scores = _scores_domaines(texte)
    meilleur = max(scores.values(), default=0)

    if meilleur == 0:
        return "aucun"

    return next(
        domaine
        for domaine, score in scores.items()
        if score == meilleur
    )


# ---------------------------------------------------------------------------
# 4. Transferts potentiels hors UE
# ---------------------------------------------------------------------------

PAYS_HORS_UE = {
    "États-Unis": [
        "etats-unis", "etats unis", "=usa"
    ],

    "Royaume-Uni": [
        "royaume-uni", "royaume uni"
    ],

    "Chine": [
        "=chine"
    ],

    "Inde": [
        "=inde"
    ],

    "Russie": [
        "=russie"
    ],

    "Canada": [
        "=canada"
    ],

    "Japon": [
        "=japon"
    ],

    "Brésil": [
        "=bresil"
    ],

    "Israël": [
        "=israel"
    ],

    "Singapour": [
        "=singapour"
    ],

    "Suisse": [
        "=suisse"
    ],

    "Maroc": [
        "=maroc"
    ],
}


MARQUEURS_HORS_UE = [
    "hors ue",
    "hors de l'ue",
    "hors union europeenne"
]


# Les fournisseurs ne sont pas des pays.
# Leur présence implique une vérification de la localisation réelle.

FOURNISSEURS_HORS_UE = [
    "groq",
    "openai",
    "anthropic",
    "gemini",
    "=chatgpt",
    "=gpt"
]


def pays_hors_ue(texte: str) -> list[str]:
    """
    Retourne les pays hors UE explicitement mentionnés.

    Attention :
        La mention d'un pays ne prouve pas qu'un transfert
        de données personnelles y est effectivement réalisé.
    """

    return [
        pays
        for pays, mots in PAYS_HORS_UE.items()
        if contient(texte, *mots)
    ]


def fournisseurs_hors_ue(texte: str) -> list[str]:
    """
    Retourne les fournisseurs d'IA mentionnés dans le texte.

    Leur présence indique uniquement qu'une vérification
    de l'hébergement et des transferts est nécessaire.
    """

    return [
        fournisseur.lstrip("=")
        for fournisseur in FOURNISSEURS_HORS_UE
        if contient(texte, fournisseur)
    ]


def transfert_hors_ue_a_verifier(texte: str) -> bool:
    """
    Détecte une situation nécessitant une vérification.

    Retourne True si un pays, un fournisseur ou un marqueur
    relatif à un transfert hors UE est mentionné.

    Ne confirme jamais un transfert effectif.
    """

    return bool(
        pays_hors_ue(texte)
        or fournisseurs_hors_ue(texte)
        or contient(texte, *MARQUEURS_HORS_UE)
    )


def pays_hors_ue_confirme(texte: str) -> bool:
    """
    Détecte une mention explicite d'un pays hors UE
    ou d'un marqueur hors UE.

    Cette fonction fournit un indice géographique seulement.
    Elle ne constitue pas une preuve juridique de transfert.
    """

    return bool(
        pays_hors_ue(texte)
        or contient(texte, *MARQUEURS_HORS_UE)
    )


def hors_ue(texte: str) -> bool:
    """
    Fonction de compatibilité avec l'ancien code.

    Attention :
        True signifie qu'une vérification est nécessaire,
        et non qu'un transfert hors UE est confirmé.

    Pour les nouveaux développements, préférer :
        transfert_hors_ue_a_verifier()
        pays_hors_ue_confirme()
    """

    return transfert_hors_ue_a_verifier(texte)
