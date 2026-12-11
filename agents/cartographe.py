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

import re
from typing import Any

import config
from agents import heuristiques as h
from core.llm import appeler_json
from agents.preuves import exiger_preuves

from schemas.audit import (
    Acteur,
    Cartographie,
    DescriptionSysteme,
    DonneeTraitee,
    EtatAudit,
    Flux,
    SupervisionHumaine,
    ComposantIA,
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
- Un flux interne entre deux composants ne constitue pas
  automatiquement un transfert international.
- Un transfert hors UE doit être décrit avec prudence.
- Une personne candidate à un emploi n'est pas
  automatiquement une personne vulnérable.
- Une recommandation ne constitue pas automatiquement
  une décision automatisée.
- Ne considère pas une décision comme automatisée sans
  indication suffisante dans la description.
- Ne considère pas la supervision humaine comme présente
  si elle n'est pas explicitement décrite.
- Le fait qu'un humain puisse consulter un résultat ne prouve
  pas nécessairement qu'il exerce une supervision effective.
- Ne déduis pas l'existence d'un stockage si celui-ci n'est
  pas décrit.

RÈGLES DE REMPLISSAGE
- finalites : si aucune finalité n'est décrite, retourne exactement ["Non précisée"].
- Pour chaque donnée, statut_identification vaut "confirmee" seulement si la donnée
  est explicitement citée dans la description (et justification cite l'élément source),
  sinon "a_confirmer".
- Pour chaque flux : hors_ue vaut true seulement si un pays ou une région hors UE est
  explicitement indiqué, false si la destination dans l'UE est explicite, null si inconnue.
  statut_transfert vaut "confirme" si le flux est établi, "a_verifier" si son existence ou
  sa localisation doit être vérifiée, "non_identifie" sinon.
- decisions_automatisees, grande_echelle, personnes_vulnerables : true si établi,
  false si l'absence est explicite, null si inconnu. Ne jamais déduire false d'une absence.
- Pour une information textuelle inconnue, écris exactement "Non précisée".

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
    "enfants",
    "mineur",
    "mineurs",
    "personne agee",
    "personnes agees",
    "personne dependante",
    "personnes dependantes",
    "personne handicapee",
    "personnes handicapees",
)

MOTS_DECISION_AUTOMATIQUE = (
    "decision automatique",
    "decisions automatiques",
    "decision automatisee",
    "decisions automatisees",
    "rejet automatique",
    "rejets automatiques",
    "acceptation automatique",
    "acceptations automatiques",
    "blocage automatique",
    "blocage automatise",
    "selection automatique",
    "selection automatisee",
    "classement automatique",
    "evaluation automatique",
    "refus automatique",
    "tri automatique",
    "decide automatiquement",
    "decident automatiquement",
    "approuve automatiquement",
    "rejette automatiquement",
)

# Formulations positives de supervision humaine.
MOTS_SUPERVISION_HUMAINE = (
    "supervision humaine",
    "controle humain",
    "validation humaine",
    "intervention humaine",
    "validation par un humain",
    "verification humaine",
    "examen humain",
    "revue humaine",

    # Actions humaines concrètes.
    "les medecins valident",
    "le medecin valide",
    "un medecin valide",
    "les medecins verifient",
    "le medecin verifie",
    "un operateur humain verifie",
    "un humain verifie",
    "un humain examine",
    "un operateur valide",
    "un responsable valide",
    "un agent humain controle",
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


def _texte_heuristiques(
    description: DescriptionSysteme,
) -> str:
    """Texte utilisé par les mots-clés : le nom et l'organisation sont exclus
    (« Groq Labs » ou une société marocaine ne prouvent ni fournisseur ni transfert)."""

    return "\n".join(
        str(e) for e in (description.pays_hebergement, description.description)
        if e is not None
    )


# ============================================================
# 4. DÉTECTION DE LA SUPERVISION HUMAINE
# ============================================================

def _detecter_supervision(
    texte: str,
) -> SupervisionHumaine:
    """
    Détecte les indications de supervision humaine.

    La détection reste indicative :
    une mention dans le texte ne suffit pas à prouver
    l'existence d'un dispositif opérationnel.

    Le résultat inconnu est conservé lorsqu'aucune
    information suffisamment explicite n'est présente.
    """

    # 1. Vérifier les formulations négatives en premier.
    if h.contient(
        texte,
        "sans supervision humaine",
        "pas de supervision humaine",
        "aucune supervision humaine",
        "aucun dispositif de supervision humaine",
        "sans controle humain",
        "pas de controle humain",
        "aucun controle humain",
        "aucune intervention humaine",
        "sans intervention humaine",
        "pas d'intervention humaine",
    ):
        return SupervisionHumaine(
            presente="non",
            description=(
                "La description indique explicitement "
                "une absence de supervision ou de contrôle humain."
            ),
        )

    # 2. Vérifier les formulations positives.
    if h.contient(
        texte,
        *MOTS_SUPERVISION_HUMAINE,
    ):
        return SupervisionHumaine(
            presente="oui",
            description=(
                "Une supervision ou une intervention humaine "
                "est mentionnée. Ses modalités opérationnelles "
                "restent à vérifier."
            ),
        )

    # 3. Aucune information explicite.
    return SupervisionHumaine(
        presente="inconnu",
        description=INCONNU,
    )


# ============================================================
# 5. DÉTECTION DES DÉCISIONS AUTOMATISÉES
# ============================================================

def _detecter_decisions(
    texte: str,
) -> bool | None:
    """
    Détecte prudemment les décisions automatisées.

    True  : une décision automatisée est explicitement mentionnée.
    False : son absence est explicitement mentionnée.
    None  : les informations sont insuffisantes.

    Une simple recommandation ne suffit pas à conclure
    à l'existence d'une décision automatisée.
    """

    # 1. Vérifier les formulations négatives.
    if h.contient(
        texte,
        "aucune decision automatisee",
        "aucune decision automatique",
        "pas de decision automatisee",
        "pas de decision automatique",
        "ne prend aucune decision automatisee",
        "ne prend aucune decision automatique",
        "aucune decision n'est automatisee",
        "aucune decision n'est prise automatiquement",
        "pas de decision prise automatiquement",
    ):
        return False

    # 2. Formulations positives, sauf si elles sont elles-mêmes niées
    #    (« sans aucune donnée personnelle ni décision automatisée »).
    t = h.norm(texte)
    mention_niee = False

    for mot in MOTS_DECISION_AUTOMATIQUE:
        for m in re.finditer(h._motif(mot), t):
            if h._mention_nie(t, m.start(), m.end()):
                mention_niee = True
            else:
                return True

    if mention_niee:
        return False

    # 3. Une recommandation seule ne prouve pas une décision.
    return None


# ============================================================
# 6. DÉTECTION DES PERSONNES VULNÉRABLES
# ============================================================

def _detecter_personnes_vulnerables(
    texte: str,
) -> bool | None:
    """
    Détecte des indices de présence de personnes vulnérables.

    Cette détection ne constitue pas une qualification juridique.

    True  : présence explicitement mentionnée.
    False : absence explicitement mentionnée.
    None  : aucune information suffisante.
    """

    # 1. Vérifier les formulations négatives.
    if h.contient(
        texte,
        "aucun enfant",
        "aucune enfant",
        "aucun mineur",
        "aucune personne agee",
        "aucune personne dependante",
        "aucune personne handicapee",
        "ne concerne pas les enfants",
        "ne concerne pas les mineurs",
        "ne concerne pas les personnes agees",
        "ne concerne pas les personnes handicapees",
        "exclut les enfants",
        "exclut les mineurs",
    ):
        return False

    # 2. Vérifier les mentions positives.
    if h.contient(
        texte,
        *MOTS_VULNERABLES,
    ):
        return True

    # 3. Ne pas déduire l'absence de vulnérabilité.
    return None


# ============================================================
# 7. DÉTECTION DE LA GRANDE ÉCHELLE
# ============================================================

def _detecter_grande_echelle(
    texte: str,
) -> bool | None:
    """
    Repère les mentions explicites de grande ou petite échelle.

    True  : grande échelle explicitement mentionnée.
    False : petite échelle explicitement mentionnée.
    None  : échelle inconnue.

    Les formulations négatives sont examinées en premier
    pour éviter les faux positifs.
    """

    # 1. Vérifier les formulations négatives et la petite échelle.
    if h.contient(
        texte,
        "pas de traitement a grande echelle",
        "aucun traitement a grande echelle",
        "ne constitue pas un traitement a grande echelle",
        "pas de grande echelle",
        "traitement a petite echelle",
        "petite echelle",
        "nombre limite d'utilisateurs",
        "nombre restreint d'utilisateurs",
    ):
        return False

    # 2. Vérifier les formulations positives.
    if h.contient(
        texte,
        "traitement a grande echelle",
        "grande echelle",
        "millions d'utilisateurs",
        "millions d utilisateurs",
        "milliers d'utilisateurs",
        "milliers d utilisateurs",
        "tres grand nombre de personnes",
        "grand nombre de personnes",
    ):
        return True

    # 3. Aucune indication suffisante.
    return None


# ============================================================
# 8. DÉTECTION DES FOURNISSEURS ET DES PAYS
# ============================================================

def _detecter_fournisseurs(
    texte: str,
) -> list[str]:
    """
    Repère les fournisseurs étrangers mentionnés.

    Leur présence ne prouve pas qu'un transfert de données
    hors UE est effectivement réalisé.
    """

    try:
        fournisseurs = h.fournisseurs_hors_ue(texte)

        return list(
            dict.fromkeys(fournisseurs)
        )

    except (AttributeError, TypeError):
        return []


def _detecter_pays(
    texte: str,
) -> list[str]:
    """
    Repère les pays hors UE mentionnés.

    La mention d'un pays ne prouve pas un transfert effectif.
    """

    try:
        pays = h.pays_hors_ue(texte)

        return list(
            dict.fromkeys(pays)
        )

    except (AttributeError, TypeError):
        return []


# ============================================================
# 9. MODE MOCK
# ============================================================

def _mock(
    description: DescriptionSysteme,
) -> Cartographie:
    """
    Produit une cartographie indicative sans appeler le LLM.

    Le mode mock sert aux tests techniques.
    Il ne remplace pas l'analyse complète par le modèle.
    """

    texte = _texte_heuristiques(description)

    informations_manquantes = list(
        INFORMATIONS_A_VERIFIER
    )

    # --------------------------------------------------------
    # 9.1 Détection indicative des catégories de données
    # --------------------------------------------------------

    categories = h.categories_detectees(
        texte,
        sinon_autre=False,
    )

    donnees: list[DonneeTraitee] = []

    for categorie in categories:

        donnees.append(
            DonneeTraitee(
                nom=(
                    f"Donnée potentielle de catégorie {categorie}"
                ),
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
    # 9.2 Statut des données personnelles
    # --------------------------------------------------------

    statut_donnees = "a_confirmer"

    # --------------------------------------------------------
    # 9.3 Détection des fournisseurs et des pays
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

    # Flux structurés : un fournisseur seul = flux à vérifier (hors_ue inconnu) ;
    # un hébergement hors UE DÉCLARÉ dans la fiche = flux confirmé.
    categories_flux = list(categories)
    flux: list[Flux] = []

    for fournisseur in fournisseurs:
        flux.append(
            Flux(
                origine=description.nom,
                destination=fournisseur,
                donnees=categories_flux,
                hors_ue=None,
                destination_pays=INCONNU,
                statut_transfert="a_verifier",
                description=(
                    "Fournisseur d'IA mentionné : existence du flux "
                    "et localisation à vérifier (mock)."
                ),
            )
        )

    pays_declares = h.pays_hors_ue(description.pays_hebergement or "")

    if pays_declares:
        flux.append(
            Flux(
                origine=INCONNU,
                destination=description.nom,
                donnees=categories_flux,
                hors_ue=True,
                destination_pays=pays_declares[0],
                statut_transfert="confirme",
                description="Hébergement hors UE déclaré dans la fiche d'entrée (mock).",
            )
        )

    composants_detail = [ComposantIA(nom=f, fournisseur=f) for f in fournisseurs]

    # --------------------------------------------------------
    # 9.4 Supervision humaine
    # --------------------------------------------------------

    supervision = _detecter_supervision(texte)

    # --------------------------------------------------------
    # 9.5 Décisions automatisées
    # --------------------------------------------------------

    decisions = _detecter_decisions(texte)

    # --------------------------------------------------------
    # 9.6 Personnes vulnérables
    # --------------------------------------------------------

    personnes_vulnerables = (
        _detecter_personnes_vulnerables(texte)
    )

    # --------------------------------------------------------
    # 9.7 Traitement à grande échelle
    # --------------------------------------------------------

    grande_echelle = _detecter_grande_echelle(texte)

    # Retire des informations manquantes ce que les mots-clés ont déjà établi.
    if decisions is not None:
        informations_manquantes.remove("Existence de décisions automatisées")
    if grande_echelle is not None:
        informations_manquantes.remove("Échelle réelle du traitement")
    if personnes_vulnerables is not None:
        informations_manquantes.remove("Présence éventuelle de personnes vulnérables")
    if supervision.presente != "inconnu":
        informations_manquantes.remove("Modalités de supervision humaine")
    if fournisseurs:
        informations_manquantes.remove(
            "Composants et modèles d'intelligence artificielle effectivement utilisés")

    # --------------------------------------------------------
    # 9.8 Construction de la cartographie
    # --------------------------------------------------------

    return Cartographie(
        finalites=[INCONNU],
        donnees=donnees,
        statut_donnees_personnelles=statut_donnees,
        flux=flux,
        destinataires=[],
        composants_ia=list(fournisseurs),
        decisions_automatisees=decisions,
        grande_echelle=grande_echelle,
        personnes_vulnerables=personnes_vulnerables,
        acteurs=[],
        stockage=[],
        traitements=[],
        composants_ia_detail=composants_detail,
        sorties=[],
        supervision_humaine=supervision,
        informations_manquantes=informations_manquantes,
    )


# ============================================================
# 10. GARDE-FOUS JURIDIQUES ET TECHNIQUES
# ============================================================

def _est_inconnu(valeur: str) -> bool:
    """Vrai pour une valeur vide ou « Non précisée » (remplissage)."""

    v = h.norm(valeur).strip(" .")

    # « Non précisée », « Entité recruteuse (Non précisée) », « inconnu »… : remplissage.
    return v in ("", "inconnu", "inconnue") or "non precis" in v or "(inconnu" in v


def _garde_fous(
    cartographie: Cartographie,
    description: DescriptionSysteme | None = None,
) -> Cartographie:
    """
    Vérifie certaines incohérences avant transmission
    aux autres agents.

    Cette fonction ne remplace pas une vérification juridique.
    """

    donnees_corrigees = []

    for donnee in cartographie.donnees:

        if (
            donnee.sensible
            and donnee.statut_identification == "confirmee"
            and donnee.justification.strip() in ("", INCONNU)
        ):
            donnee = donnee.model_copy(
                update={
                    "statut_identification": "a_confirmer"
                }
            )

        if (
            donnee.donnee_penale
            and donnee.statut_identification == "confirmee"
            and donnee.justification.strip() in ("", INCONNU)
        ):
            donnee = donnee.model_copy(
                update={
                    "statut_identification": "a_confirmer"
                }
            )

        donnees_corrigees.append(donnee)

    # Pas d'entrées de remplissage : « Non précisée » n'est ni un destinataire ni un acteur.
    destinataires = [d for d in cartographie.destinataires if not _est_inconnu(d)]

    texte = _texte_heuristiques(description) if description else ""
    organisation = h.norm(description.organisation) if description else ""
    acteurs = []

    for acteur in cartographie.acteurs:

        if _est_inconnu(acteur.nom):
            continue

        # Un rôle juridique non indiqué dans la description est une hypothèse :
        # il repasse à « inconnu » (le LLM ne doit pas qualifier les rôles RGPD seul).
        if description is not None:
            if (
                acteur.role == "sous_traitant"
                and not h.contient(texte, "sous-traitant", "sous traitant", "prestataire")
            ):
                acteur = acteur.model_copy(update={"role": "inconnu"})

            if (
                acteur.role == "responsable_traitement"
                and not h.contient(texte, "responsable du traitement", "responsable de traitement")
                and h.norm(acteur.nom) not in organisation
            ):
                acteur = acteur.model_copy(update={"role": "inconnu"})

        acteurs.append(acteur)

    cartographie = cartographie.model_copy(
        update={
            "donnees": donnees_corrigees,
            "destinataires": destinataires,
            "acteurs": acteurs,
        }
    )

    if description is not None:
        cartographie = exiger_preuves(
            cartographie, description,
            decisions=_detecter_decisions(texte),
            echelle=_detecter_grande_echelle(texte),
            vulnerables=_detecter_personnes_vulnerables(texte),
            supervision_citee=_detecter_supervision(texte).presente == "oui",
        )

    return Cartographie.model_validate(
        cartographie.model_dump()
    )


# ============================================================
# 11. EXÉCUTION DE L'AGENT
# ============================================================

def executer(
    etat: EtatAudit,
) -> dict[str, Any]:
    """
    Exécute l'Agent 1 — Cartographe-Flux.

    Entrée :
        EtatAudit contenant la description du système.

    Sortie :
        Dictionnaire contenant la cartographie.
    """

    description = etat.entree

    if description is None:
        raise ValueError(
            "La description du système est absente de EtatAudit."
        )

    texte = _texte_description(description)

    mode_mock = (
        getattr(config, "LLM_MODE", "mock") == "mock"
    )

    # --------------------------------------------------------
    # 11.1 Exécution en mode mock
    # --------------------------------------------------------

    if mode_mock:

        cartographie = _mock(description)

    # --------------------------------------------------------
    # 11.2 Exécution avec le modèle Gemini configuré
    # --------------------------------------------------------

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

    # --------------------------------------------------------
    # 11.3 Application des garde-fous
    # --------------------------------------------------------

    cartographie = _garde_fous(cartographie, description)

    return {
        "cartographie": cartographie
    }