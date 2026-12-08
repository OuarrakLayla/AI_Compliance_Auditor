
"""Agent 3 — Évaluateur-Risque.

Principe clé (Chapitres 1 et 2) :
- Le LLM propose : domaine AI Act, critères G29 et risques CNIL.
- Le code calcule : niveau AI Act, obligations, total G29,
  obligation d'AIPD et niveau de risque global.
- La cartographie structurée permet de corriger les propositions du LLM.

Important :
Une valeur None dans la cartographie signifie « inconnu ».
Pour le calcul binaire G29, elle est provisoirement évaluée à 0,
sans prétendre que le critère est définitivement absent.
"""

import config

from agents import heuristiques as h
from core.llm import appeler_json

from schemas.audit import (
    CriteresG29,
    EtatAudit,
    EvaluationRisque,
    PropositionRisque,
    RisqueCNIL,
)

from rag.search import formater_extraits, rechercher


# ============================================================
# 1. INSTRUCTIONS DU LLM
# ============================================================

SYSTEME = """
Tu es l'Évaluateur-Risque, expert en AI Act, RGPD et méthode PIA de la CNIL.

Tu analyses la description du système, sa cartographie, sa base légale
et les extraits réglementaires fournis.

Tu dois produire une proposition structurée et justifiée.

1) AI ACT
- Indique si le système relève d'une pratique interdite (article 5).
- Identifie son domaine de l'annexe III, ou "aucun".
- Indique s'il interagit directement avec des personnes.
- Indique s'il génère du contenu synthétique.
- Justifie tes réponses avec des références réglementaires.

2) CRITÈRES G29
Évalue chacun des 9 critères avec une valeur binaire :
- 0 : critère non établi.
- 1 : critère présent et justifié.

Ne déduis pas une information qui n'est pas dans les données fournies.

3) RISQUES CNIL
Évalue exactement trois risques :
- acces_illegitime
- modification_non_desiree
- disparition_donnees

Pour chaque risque, indique :
- les sources de risque ;
- les impacts sur les personnes ;
- la gravité de 1 à 4 ;
- la vraisemblance de 1 à 4 ;
- des mesures de sécurité concrètes.

Reste prudent, cohérent et justifie tes évaluations.
"""


# ============================================================
# 2. OBLIGATIONS AI ACT
# ============================================================

OBLIGATIONS = {
    "interdit": [
        "Retrait ou abandon du système : pratique interdite (AI Act, art. 5)"
    ],

    "haut_risque": [
        "Système de gestion des risques (AI Act, art. 9)",
        "Gouvernance et qualité des données, examen des biais (art. 10)",
        "Documentation technique (art. 11)",
        "Journalisation automatique des événements (art. 12)",
        "Transparence et notice pour les déployeurs (art. 13)",
        "Contrôle humain effectif (art. 14)",
        "Exactitude, robustesse et cybersécurité (art. 15)",
        "Obligations des déployeurs (art. 26)",
    ],

    "transparence": [
        "Informer les personnes qu'elles interagissent avec une IA / "
        "marquer les contenus (AI Act, art. 50)"
    ],

    "minimal": [
        "Aucune obligation spécifique de classification supplémentaire.",
        "Maîtrise de l'IA du personnel (AI Act, art. 4).",
        "Codes de conduite volontaires."
    ],
}


# ============================================================
# 3. OUTILS DE CONVERSION
# ============================================================

def _vers_binaire(valeur) -> int:
    """Convertit une valeur en 0/1 sans provoquer int(None).

    True  -> 1
    False -> 0
    None  -> 0 provisoire (information inconnue)
    """

    return 1 if valeur is True else 0


# ============================================================
# 4. MODE MOCK : PROPOSITION SANS CLÉ API
# ============================================================

def _mock(etat: EtatAudit) -> PropositionRisque:
    """Produit une proposition locale lorsque le mode mock est activé."""

    c = etat.cartographie
    d = etat.entree.description

    # --------------------------------------------------------
    # 4.1 Domaine AI Act
    # --------------------------------------------------------

    domaine = h.domaine_annexe_iii(d)

    # --------------------------------------------------------
    # 4.2 Détection des pratiques interdites
    # --------------------------------------------------------

    interdit = h.contient(
        d,
        "notation sociale",
        "manipulation subliminale",
        "emotions des salaries",
        "emotions des eleves",
        "moissonnage",
    )

    # --------------------------------------------------------
    # 4.3 Évaluation initiale des risques
    # --------------------------------------------------------

    gravite_generale = (
        3 if (c.a_donnees_sensibles or domaine != "aucun") else 2
    )

    vraisemblance_acces = (
        3 if c.a_transferts_hors_ue else 2
    )

    # --------------------------------------------------------
    # 4.4 Critères G29
    # --------------------------------------------------------

    criteres = CriteresG29(

        evaluation_notation=_vers_binaire(
            h.contient(
                d,
                "score",
                "notation",
                "evalue",
                "profil",
                "classe",
                "tri",
            )
        ),

        decision_automatique_effet_juridique=_vers_binaire(
            c.decisions_automatisees
        ),

        surveillance_systematique=_vers_binaire(
            h.contient(
                d,
                "surveillance",
                "camera",
                "videosurveillance",
                "suivi continu",
            )
        ),

        donnees_sensibles=_vers_binaire(
            c.a_donnees_sensibles
        ),

        grande_echelle=_vers_binaire(
            c.grande_echelle
        ),

        croisement_donnees=_vers_binaire(
            h.contient(
                d,
                "croise",
                "combine",
                "plusieurs sources",
            )
        ),

        personnes_vulnerables=_vers_binaire(
            c.personnes_vulnerables
        ),

        usage_innovant=_vers_binaire(
            h.contient(
                d,
                "ia",
                "llm",
                "agent",
                "apprentissage",
                "modele",
            )
        ),

        exclusion_droit_service=_vers_binaire(
            h.contient(
                d,
                "refus",
                "rejet",
                "eligibilite",
                "acces au credit",
            )
        ),
    )

    # --------------------------------------------------------
    # 4.5 Interaction directe avec les humains
    # --------------------------------------------------------

    interaction = h.contient(
        d,
        "chatbot",
        "conversation",
        "assistant",
        "agent conversationnel",
    )

    # --------------------------------------------------------
    # 4.6 Génération de contenu synthétique
    # --------------------------------------------------------

    generation = h.contient(
        d,
        "genere des images",
        "deepfake",
        "synthese vocale",
        "genere du texte",
    )

    # --------------------------------------------------------
    # 4.7 Trois risques CNIL
    # --------------------------------------------------------

    risques = [

        RisqueCNIL(
            type="acces_illegitime",

            sources_risque=[
                "Attaquant externe",
                "Fournisseur d'API",
                "Injection de prompt",
            ],

            impacts=[
                "Divulgation de données personnelles",
                "Accès non autorisé aux informations des personnes",
            ],

            gravite=gravite_generale,
            vraisemblance=vraisemblance_acces,

            mesures=[
                "Chiffrement des données en transit et au repos",
                "Pseudonymisation avant envoi au LLM",
                "Contrôle d'accès et gestion des permissions",
                "Journalisation des accès",
            ],
        ),

        RisqueCNIL(
            type="modification_non_desiree",

            sources_risque=[
                "Hallucination du modèle",
                "Erreur humaine",
                "Modification non autorisée des données",
            ],

            impacts=[
                "Décision ou rapport erroné concernant une personne",
                "Altération des informations personnelles",
            ],

            gravite=gravite_generale,
            vraisemblance=2,

            mesures=[
                "Validation Pydantic des sorties",
                "Revue humaine avant toute décision",
                "Traçabilité des modifications",
                "Tests réguliers du système",
            ],
        ),

        RisqueCNIL(
            type="disparition_donnees",

            sources_risque=[
                "Panne technique",
                "Suppression accidentelle",
                "Défaillance du système de stockage",
            ],

            impacts=[
                "Perte de données personnelles",
                "Perte de traçabilité de l'analyse",
                "Interruption du service",
            ],

            gravite=2,
            vraisemblance=1,

            mesures=[
                "Sauvegardes régulières",
                "Traces JSONL conservées",
                "Procédure de restauration",
                "Surveillance de l'espace de stockage",
            ],
        ),
    ]

    # --------------------------------------------------------
    # 4.8 Construction de la proposition
    # --------------------------------------------------------

    return PropositionRisque(

        domaine_annexe_iii=domaine,

        pratique_interdite=interdit,

        interaction_directe_humains=interaction,

        genere_contenu_synthetique=generation,

        justification_ai_act=(
            f"Domaine annexe III détecté : {domaine}. "
            "La classification doit être vérifiée au regard "
            "des articles 5 et 6 et de l'annexe III de l'AI Act."
        ),

        criteres_g29=criteres,

        risques=risques,
    )


# ============================================================
# 5. APPLICATION DES RÈGLES DÉTERMINISTES
# ============================================================

def appliquer_regles(
    prop: PropositionRisque,
    etat: EtatAudit,
) -> EvaluationRisque:
    """Applique les règles de calcul à la proposition de l'agent."""

    c = etat.cartographie

    # --------------------------------------------------------
    # 5.1 Correction des critères G29 avec la cartographie
    # --------------------------------------------------------

    anciens_criteres = prop.criteres_g29

    crit = anciens_criteres.model_copy(
        update={

            "donnees_sensibles": max(
                _vers_binaire(c.a_donnees_sensibles),
                anciens_criteres.donnees_sensibles,
            ),

            "grande_echelle": max(
                _vers_binaire(c.grande_echelle),
                anciens_criteres.grande_echelle,
            ),

            "personnes_vulnerables": max(
                _vers_binaire(c.personnes_vulnerables),
                anciens_criteres.personnes_vulnerables,
            ),

            "decision_automatique_effet_juridique": max(
                _vers_binaire(c.decisions_automatisees),
                anciens_criteres.decision_automatique_effet_juridique,
            ),
        }
    )

    prop = prop.model_copy(
        update={"criteres_g29": crit}
    )

    # --------------------------------------------------------
    # 5.2 Classification AI Act
    # --------------------------------------------------------

    if prop.pratique_interdite:

        niveau = "interdit"

    elif prop.domaine_annexe_iii != "aucun":

        niveau = "haut_risque"

    elif (
        prop.interaction_directe_humains
        or prop.genere_contenu_synthetique
    ):

        niveau = "transparence"

    else:

        niveau = "minimal"

    obligations = list(OBLIGATIONS[niveau])

    # Ajouter les obligations de transparence si nécessaire.
    if (
        niveau == "haut_risque"
        and (
            prop.interaction_directe_humains
            or prop.genere_contenu_synthetique
        )
    ):

        obligations.extend(
            OBLIGATIONS["transparence"]
        )

    # --------------------------------------------------------
    # 5.3 Calcul des critères G29
    # --------------------------------------------------------

    total = crit.total()

    # --------------------------------------------------------
    # 5.4 Détermination de l'obligation d'AIPD
    # --------------------------------------------------------

    if total >= 2:

        aipd = True

        motif = (
            f"{total} critères G29 remplis "
            "(seuil indicatif du projet : 2)."
        )

    elif niveau in ("haut_risque", "interdit"):

        aipd = True

        motif = (
            "Système classé haut risque ou pratique interdite "
            "dans l'analyse AI Act : une analyse approfondie "
            "de l'obligation d'AIPD est nécessaire."
        )

    else:

        aipd = False

        motif = (
            f"{total} critère(s) G29 rempli(s) : "
            "AIPD non déclenchée par cette règle simplifiée, "
            "mais elle reste à examiner au regard du RGPD."
        )

    # --------------------------------------------------------
    # 5.5 Niveau de risque global
    # --------------------------------------------------------

    ordre = {
        "faible": 0,
        "modéré": 1,
        "élevé": 2,
    }

    if not prop.risques:
        raise ValueError(
            "L'évaluateur doit fournir au moins un risque CNIL."
        )

    niveaux_connus = [
        r.niveau for r in prop.risques
    ]

    niveaux_inconnus = [
        niveau_risque
        for niveau_risque in niveaux_connus
        if niveau_risque not in ordre
    ]

    if niveaux_inconnus:
        raise ValueError(
            f"Niveau de risque inconnu : {niveaux_inconnus}"
        )

    pire = max(
        niveaux_connus,
        key=lambda niveau_risque: ordre[niveau_risque],
    )

    # --------------------------------------------------------
    # 5.6 Résultat final
    # --------------------------------------------------------

    return EvaluationRisque(
        proposition=prop,
        niveau_ai_act=niveau,
        obligations_ai_act=obligations,
        total_g29=total,
        aipd_obligatoire=aipd,
        motif_aipd=motif,
        niveau_risque_global=pire,
    )


# ============================================================
# 6. EXÉCUTION DE L'AGENT 3
# ============================================================

def executer(etat: EtatAudit) -> dict:
    """Exécute l'agent Évaluateur-Risque."""

    if etat.cartographie is None:
        raise ValueError(
            "La cartographie de l'Agent 1 est obligatoire."
        )

    if etat.base_legale is None:
        raise ValueError(
            "L'analyse de base légale de l'Agent 2 est obligatoire."
        )

    # --------------------------------------------------------
    # 6.1 Recherche documentaire RAG
    # --------------------------------------------------------

    extraits = (

        rechercher(
            "annexe III domaines haut risque classification",
            k=2,
            sources=["AI Act"],
        )

        + rechercher(
            "pratiques interdites transparence",
            k=2,
            sources=["AI Act"],
        )

        + rechercher(
            "critères G29 AIPD obligatoire gravité vraisemblance risques",
            k=3,
            sources=["CNIL"],
        )
    )

    # --------------------------------------------------------
    # 6.2 Construction du contexte pour le LLM
    # --------------------------------------------------------

    utilisateur = (

        f"Description du système :\n"
        f"{etat.entree.description}\n\n"

        f"Cartographie :\n"
        f"{etat.cartographie.model_dump_json(indent=1)}\n\n"

        f"Base légale :\n"
        f"{etat.base_legale.model_dump_json(indent=1, exclude={'sources'})}\n\n"

        f"Extraits réglementaires :\n"
        f"{formater_extraits(extraits)}"
    )

    # --------------------------------------------------------
    # 6.3 Appel du LLM ou du mode mock
    # --------------------------------------------------------

    prop = appeler_json(

        systeme=SYSTEME,

        utilisateur=utilisateur,

        schema=PropositionRisque,

        modele=config.MODELE_GRAND,

        mock=lambda: _mock(etat),

        etape="agent3_evaluateur",

        id_execution=etat.id_execution,

        temperature=0.0,
    )

    # --------------------------------------------------------
    # 6.4 Application des règles déterministes
    # --------------------------------------------------------

    evaluation = appliquer_regles(
        prop,
        etat,
    )

    return {
        "evaluation": evaluation
    }
