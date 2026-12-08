
"""
Agent 1 — Cartographe-Flux.

Rôle :
- Identifier les données traitées par le système d'IA.
- Identifier les personnes concernées et les sources.
- Décrire les flux de données et leurs destinations.
- Repérer les composants d'IA et les décisions automatisées.
- Identifier les éléments liés au stockage et à la supervision humaine.
- Signaler les informations manquantes et les incertitudes.

Important :
Cet agent réalise une cartographie descriptive.
Il ne confirme jamais une information qui n'est pas suffisamment étayée.
"""

from __future__ import annotations

from typing import Any

import config
from agents import heuristiques as h
from core.llm import appeler_json

from schemas.audit import (
    Cartographie,
    DescriptionSysteme,
    DonneeTraitee,
    EtatAudit,
    SupervisionHumaine,
    INCONNU,
)


# ============================================================
# 1. CONFIGURATION
# ============================================================

SYSTEM_PROMPT = """
Tu es l'Agent 1 : Cartographe-Flux d'un système d'audit
de conformité réglementaire des systèmes d'intelligence artificielle.

MISSION
Produire une cartographie structurée et factuelle du système décrit.

Tu dois identifier :

1. Les finalités du traitement.
2. Les catégories de données traitées.
3. Les personnes concernées.
4. Les sources des données.
5. Les flux : origine, destination, données transférées.
6. Les destinataires et sous-traitants.
7. Les composants et modèles d'intelligence artificielle.
8. Les décisions automatisées.
9. L'existence éventuelle d'un traitement à grande échelle.
10. La présence éventuelle de personnes vulnérables.
11. Les acteurs responsables du traitement.
12. Les modalités de stockage et de conservation.
13. Les traitements réalisés.
14. Les sorties produites par le système.
15. Les modalités de supervision humaine.

RÈGLES DE FIABILITÉ

- N'invente aucune information.
- Ne transforme jamais une hypothèse en fait confirmé.
- Utilise "Non précisée" ou "inconnu" lorsqu'une information manque.
- Distingue les données personnelles des données sensibles.
- Distingue les données sensibles de l'article 9 du RGPD
  et les données relatives aux infractions de l'article 10.
- Une donnée biométrique n'est une donnée sensible de
  l'article 9 que lorsqu'elle est traitée aux fins d'identifier
  une personne de manière unique.
- La présence d'un fournisseur étranger ne prouve pas
  automatiquement un transfert de données hors UE.
- Un transfert hors UE doit être décrit avec prudence.
- Une personne candidate à un emploi n'est pas
  automatiquement une personne vulnérable.
- Ne considère pas une décision comme automatisée sans
  indication suffisante dans la description.
- Ne considère pas la supervision humaine comme présente
  si elle n'est pas explicitement décrite.

INFORMATIONS MANQUANTES

Toute information importante absente doit être ajoutée
dans informations_manquantes.

SORTIE

Retourne uniquement un objet JSON conforme au schéma
Pydantic fourni.
N'ajoute aucun commentaire en dehors du JSON.
"""


# ============================================================
# 2. CONSTANTES
# ============================================================

MOTS_VULNERABLES = (
    "enfant",
    "mineur",
    "personnes agees",
    "personnes dependantes",
    "personnes handicapees",
)

MOTS_DECISION_AUTOMATIQUE = (
    "decision automatique",
    "decision automatisee",
    "sans intervention humaine",
    "rejet automatique",
    "acceptation automatique",
    "classement automatique",
    "selection automatique",
    "evaluation automatique",
)

MOTS_SUPERVISION_HUMAINE = (
    "supervision humaine",
    "controle humain",
    "validation humaine",
    "intervention humaine",
    "validation par un humain",
)

INFORMATIONS_A_VERIFIER = (
    "Finalités détaillées du traitement",
    "Personnes concernées",
    "Sources exactes des données",
    "Durées de conservation",
    "Destinataires des données",
    "Acteurs responsables du traitement",
    "Modalités de stockage",
    "Composants et modèles d'intelligence artificielle effectivement utilisés",
    "Existence de décisions automatisées",
    "Échelle réelle du traitement",
    "Présence éventuelle de personnes vulnérables",
    "Modalités de supervision humaine",
)


# ============================================================
# 3. OUTILS INTERNES
# ============================================================

def _ajouter_information(
    liste: list[str],
    information: str,
) -> None:
    """Ajoute une information manquante sans doublon."""
    if information not in liste:
        liste.append(information)


def _texte_description(
    description: DescriptionSysteme,
) -> str:
    """Construit le texte complet utilisé pour l'analyse."""
    elements = [
        description.nom,
        description.organisation,
        description.pays_hebergement,
        description.description,
    ]

    return "\n".join(
        str(element)
        for element in elements
        if element is not None
    )


def _detecter_supervision(
    texte: str,
) -> SupervisionHumaine:
    """
    Détecte les indications de supervision humaine.

    La détection reste indicative :
    une mention dans le texte ne suffit pas à prouver
    l'existence d'un dispositif opérationnel.
    """

    if h.contient(
        texte,
        "sans supervision humaine",
        "sans controle humain",
        "aucune intervention humaine",
        "aucun controle humain",
    ):
        return SupervisionHumaine(
            presente="non",
            description=(
                "La description indique une absence "
                "de supervision humaine."
            ),
        )

    if h.contient(texte, *MOTS_SUPERVISION_HUMAINE):
        return SupervisionHumaine(
            presente="oui",
            description=(
                "Une supervision humaine est mentionnée. "
                "Ses modalités exactes restent à vérifier."
            ),
        )

    return SupervisionHumaine(
        presente="inconnu",
        description=INCONNU,
    )


def _detecter_decisions(
    texte: str,
) -> bool | None:
    """Détecte prudemment les décisions automatisées."""

    if h.contient(
        texte,
        "aucune decision automatisee",
        "pas de decision automatisee",
        "aucune decision automatique",
        "pas de decision automatique",
    ):
        return False

    if h.contient(texte, *MOTS_DECISION_AUTOMATIQUE):
        return True

    return None


def _detecter_personnes_vulnerables(
    texte: str,
) -> bool | None:
    """
    Détecte des indices de présence de personnes vulnérables.

    Cette détection ne constitue pas une qualification juridique.
    """

    if h.contient(
        texte,
        "aucun enfant",
        "aucun mineur",
        "ne concerne pas les enfants",
        "ne concerne pas les mineurs",
    ):
        return False

    if h.contient(texte, *MOTS_VULNERABLES):
        return True

    return None


def _detecter_grande_echelle(
    texte: str,
) -> bool | None:
    """Repère les mentions explicites de grande échelle."""

    if h.contient(
        texte,
        "traitement a grande echelle",
        "grande echelle",
        "millions d'utilisateurs",
        "milliers d'utilisateurs",
        "tres grand nombre de personnes",
    ):
        return True

    if h.contient(
        texte,
        "traitement a petite echelle",
        "petite echelle",
        "nombre limite d'utilisateurs",
    ):
        return False

    return None


def _detecter_fournisseurs(
    texte: str,
) -> list[str]:
    """Repère les fournisseurs étrangers mentionnés."""

    try:
        fournisseurs = h.fournisseurs_hors_ue(texte)
        return list(dict.fromkeys(fournisseurs))
    except (AttributeError, TypeError):
        return []


def _detecter_pays(
    texte: str,
) -> list[str]:
    """Repère les pays hors UE mentionnés."""

    try:
        pays = h.pays_hors_ue(texte)
        return list(dict.fromkeys(pays))
    except (AttributeError, TypeError):
        return []


# ============================================================
# 4. MODE MOCK
# ============================================================

def _mock(
    description: DescriptionSysteme,
) -> Cartographie:
    """
    Produit une cartographie indicative sans appeler le LLM.

    Le mode mock sert aux tests techniques.
    Il ne remplace pas l'analyse complète par le modèle.
    """

    texte = _texte_description(description)

    informations_manquantes = list(INFORMATIONS_A_VERIFIER)

    # --------------------------------------------------------
    # 4.1 Détection indicative des catégories de données
    # --------------------------------------------------------

    categories = h.categories_detectees(
        texte,
        sinon_autre=False,
    )

    donnees: list[DonneeTraitee] = []

    for categorie in categories:
        donnees.append(
            DonneeTraitee(
                nom=f"Donnée potentielle de catégorie {categorie}",
                categorie=categorie,
                personnes_concernees=INCONNU,
                source=INCONNU,
                duree_conservation=INCONNU,
                justification=(
                    "Détection indicative par mots-clés. "
                    "La présence effective de cette catégorie "
                    "doit être confirmée."
                ),
                statut_identification="a_confirmer",
            )
        )

    # --------------------------------------------------------
    # 4.2 Statut des données personnelles
    # --------------------------------------------------------

    if donnees:
        statut_donnees = "a_confirmer"
    else:
        statut_donnees = "a_confirmer"

    # --------------------------------------------------------
    # 4.3 Détection des fournisseurs et pays
    # --------------------------------------------------------

    fournisseurs = _detecter_fournisseurs(texte)
    pays_detectes = _detecter_pays(texte)

    if fournisseurs:
        _ajouter_information(
            informations_manquantes,
            (
                "Vérifier si les fournisseurs suivants sont "
                "effectivement utilisés : "
                + ", ".join(fournisseurs)
            ),
        )

        _ajouter_information(
            informations_manquantes,
            (
                "Vérifier la localisation effective de "
                "l'hébergement et le rôle des fournisseurs d'IA : "
                + ", ".join(fournisseurs)
            ),
        )

    if pays_detectes:
        _ajouter_information(
            informations_manquantes,
            (
                "Vérifier si des données sont effectivement "
                "transférées vers les pays mentionnés : "
                + ", ".join(pays_detectes)
            ),
        )

    # --------------------------------------------------------
    # 4.4 Supervision humaine
    # --------------------------------------------------------

    supervision = _detecter_supervision(texte)

    # --------------------------------------------------------
    # 4.5 Décisions automatisées
    # --------------------------------------------------------

    decisions = _detecter_decisions(texte)

    # --------------------------------------------------------
    # 4.6 Personnes vulnérables
    # --------------------------------------------------------

    personnes_vulnerables = _detecter_personnes_vulnerables(
        texte
    )

    # --------------------------------------------------------
    # 4.7 Traitement à grande échelle
    # --------------------------------------------------------

    grande_echelle = _detecter_grande_echelle(texte)

    # --------------------------------------------------------
    # 4.8 Construction de la cartographie
    # --------------------------------------------------------

    return Cartographie(
        finalites=[INCONNU],
        donnees=donnees,
        statut_donnees_personnelles=statut_donnees,
        flux=[],
        destinataires=[],
        composants_ia=[],
        decisions_automatisees=decisions,
        grande_echelle=grande_echelle,
        personnes_vulnerables=personnes_vulnerables,
        acteurs=[],
        stockage=[],
        traitements=[],
        composants_ia_detail=[],
        sorties=[],
        supervision_humaine=supervision,
        informations_manquantes=informations_manquantes,
    )


# ============================================================
# 5. GARDE-FOUS JURIDIQUES ET TECHNIQUES
# ============================================================

def _garde_fous(
    cartographie: Cartographie,
) -> Cartographie:
    """
    Vérifie certaines incohérences avant transmission
    aux autres agents.

    Attention :
    cette fonction ne remplace pas une vérification juridique.
    """

    donnees_corrigees = []

    for donnee in cartographie.donnees:

        # Une donnée sensible doit être justifiée
        # avant d'être considérée comme confirmée.
        if (
            donnee.sensible
            and donnee.statut_identification == "confirmee"
            and not donnee.justification.strip()
        ):
            donnee = donnee.model_copy(
                update={
                    "statut_identification": "a_confirmer"
                }
            )

        # Les données relatives aux infractions pénales
        # nécessitent une attention particulière.
        if (
            donnee.donnee_penale
            and donnee.statut_identification == "confirmee"
            and not donnee.justification.strip()
        ):
            donnee = donnee.model_copy(
                update={
                    "statut_identification": "a_confirmer"
                }
            )

        donnees_corrigees.append(donnee)

    cartographie = cartographie.model_copy(
        update={
            "donnees": donnees_corrigees,
        }
    )

    # Revalidation du modèle Pydantic.
    return Cartographie.model_validate(
        cartographie.model_dump()
    )


# ============================================================
# 6. EXÉCUTION DE L'AGENT
# ============================================================



def executer(etat: EtatAudit) -> dict[str, Any]:
    """
    Exécute l'Agent 1 — Cartographe-Flux.
    """

    description = etat.entree

    if description is None:
        raise ValueError(
            "La description du système est absente de EtatAudit."
        )

    texte = _texte_description(description)

    mode_mock = getattr(config, "LLM_MODE", "mock") == "mock"

    if mode_mock:
        cartographie = _mock(description)

    else:
        cartographie = appeler_json(
            systeme=SYSTEM_PROMPT,
            utilisateur=(
                "Voici la description du système à cartographier :\n\n"
                + texte
                + "\n\nProduis une cartographie complète et prudente."
            ),
            schema=Cartographie,
            modele=config.MODELE_PETIT,
            mock=lambda: _mock(description),
            etape="cartographe",
            id_execution=etat.id_execution,
            temperature=0.0,
        )

    cartographie = _garde_fous(cartographie)

    return {
        "cartographie": cartographie
    }
