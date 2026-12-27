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
from agents.preuves import INFO_INDICE_ECHELLE, _ABSENCE_SUPERVISION, _preuve_supervision, exiger_preuves

from schemas.audit import (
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
- Ne présume pas qu'une supervision humaine décrite couvre
  aussi les personnes écartées ou mal classées.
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
- destination_pays : n'indique un pays que si la description relie explicitement CE flux à ce
  pays. Le pays où sont stockées les données n'est pas celui des destinataires (parents,
  candidats, utilisateurs…) : pour eux, hors_ue = null et destination_pays = "Non précisée".
- decisions_automatisees, grande_echelle, personnes_vulnerables : true si établi,
  false si l'absence est explicite, null si inconnu. Ne jamais déduire false d'une absence.
  Ne jamais déduire true : un statut (patient, candidat, salarié) ne rend pas vulnérable ;
  le calcul d'un score n'est pas une décision ; un ordre de grandeur n'est qu'un indice.
  Si la description se contredit, retourne null.
- Un flux technique qui ne transporte aucune donnée personnelle (textes publics, résultats
  de calcul) reste un flux, mais n'est pas un flux de données personnelles.
- hors_ue se décide flux par flux : le pays d'hébergement du système ne localise ni les
  personnes (médecins, parents, candidats) ni un fournisseur externe. Un fournisseur
  identifié ne prouve pas son pays : hors_ue = null.
- Pour une information textuelle inconnue, écris exactement "Non précisée".
- donnees : inclus aussi les données calculées sur des personnes (score, classement,
  profil) citées dans la description, et pas seulement les données collectées.
- flux : inclus les flux de collecte vers le système quand la collecte est décrite.
  N'invente pas la source : si elle n'est pas écrite, origine = "Non précisée".
- Si la description ne dit pas quelles données reçoit un modèle ou un fournisseur,
  ne les présente pas comme certaines : signale-le dans informations_manquantes.
- destinataires : n'ajoute pas de rôle juridique (sous-traitant…) non écrit.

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

# Marqueurs d'une localisation dans l'UE (hors pays déjà listés dans heuristiques).
# « refuse automatiquement », « rejette automatiquement »… : décision explicite
_VERBE_DECISION_AUTO = r"\b(?:refus|accept|rejet|approuv|elimin|exclu|selectionn|attribu|bloqu|suspend)\w*\s+automatiquement"

# « hors Union européenne », « Europe de l'Est » : ne prouvent pas une localisation dans l'UE
_NON_UE = re.compile(r"hors (?:de )?(?:l'|l )?(?:union europeenne|ue\b|europe)|europe (?:de l'est|orientale)")

# Action automatique déclenchant une alerte ou une sanction (≠ simple notification).
_ACTION_AUTO_ALERTE = (
    r"\b(?:envoi|envoie|envoient|declench|notifi)\w*\s+automatiquement"
    r"[^.;\n]{0,40}\b(?:alerte|signalement|sanction|exclusion|blocage|refus)"
)

_PERSONNES = (
    r"(?:utilisateurs|eleves|clients|patients|candidats|employes|salaries|etudiants|citoyens|usagers|"
    r"abonnes|personnes|beneficiaires|assures|agents|enfants|mineurs|habitants|visiteurs|membres)"
)

# Indices de grande échelle : un ordre de grandeur n'est pas une qualification juridique (G29).
_INDICES_ECHELLE = (
    rf"\b(?:plusieurs |des |dizaines de |centaines de )?(?:milliers|millions) d[e']\s*{_PERSONNES}\b",
    rf"\b\d{{1,3}}(?:[  .]\d{{3}})+\s+{_PERSONNES}\b",
    rf"\b\d{{4,}}\s+{_PERSONNES}\b",
    r"\bechelle (?:nationale|regionale|europeenne|mondiale)\b",
)

# Doublé négation : « aucune décision n'est prise sans validation humaine » = supervision présente.
_DOUBLE_NEGATION = re.compile(r"\b(?:aucune?|jamais|pas|ne|n')\b[^.;\n]{0,40}\bsans\b")

MARQUEURS_UE = (
    "union europeenne", "europe", "france", "allemagne", "espagne", "italie", "belgique",
    "pays-bas", "irlande", "portugal", "luxembourg", "autriche", "suede", "danemark",
    "finlande", "pologne", "grece", "roumanie", "hongrie",
)

# Indices d'un traitement biométrique au sens du RGPD (art. 4.14 et 9) : identification unique.
MOTS_BIOMETRIE = (
    "biometr", "reconnaissance faciale", "empreinte", "iris",
    "identifier de maniere unique", "identification unique", "reconnaissance vocale",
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
    Détecte les indications de supervision humaine, phrase par phrase.

    - oui     : une action humaine est décrite (aucune phrase ne l'exclut).
    - non     : l'absence de supervision est écrite (aucune phrase ne la décrit).
    - inconnu : rien d'explicite, ou description contradictoire.

    La détection reste indicative : une mention ne prouve pas
    l'existence d'un dispositif opérationnel.
    """

    negatif = False
    positif = False

    for phrase in _phrases(texte):
        phrase = phrase.replace("’", "'")
        double_negation = bool(_DOUBLE_NEGATION.search(phrase))

        niee = not double_negation and (
            bool(_ABSENCE_SUPERVISION.search(phrase))
            or h.contient(
                phrase,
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
            )
        )

        if niee:
            negatif = True
        elif _preuve_supervision(phrase) or h.contient(phrase, *MOTS_SUPERVISION_HUMAINE):
            positif = True

    if negatif and positif:
        return SupervisionHumaine(
            presente="inconnu",
            description="Description contradictoire : supervision humaine à clarifier.",
        )

    if negatif:
        return SupervisionHumaine(
            presente="non",
            description=(
                "La description indique explicitement "
                "une absence de supervision ou de contrôle humain."
            ),
        )

    if positif:
        return SupervisionHumaine(
            presente="oui",
            description=(
                "Une supervision ou une intervention humaine "
                "est mentionnée. Ses modalités opérationnelles "
                "restent à vérifier."
            ),
        )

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
    Détecte prudemment les décisions ou actions automatisées.

    True  : une décision ou une action automatisée est explicitement mentionnée.
            Ce n'est PAS une qualification au titre de l'art. 22 RGPD (effets
            juridiques ou significatifs, absence d'intervention humaine effective).
    False : son absence est explicitement mentionnée.
    None  : informations insuffisantes, ou description contradictoire.

    Une simple recommandation ou le calcul d'un score ne suffisent pas.
    """

    t = h.norm(texte).replace("’", "'")

    niee_explicite = h.contient(
        t,
        "aucune decision automatisee",
        "aucune decision automatique",
        "pas de decision automatisee",
        "pas de decision automatique",
        "ne prend aucune decision automatisee",
        "ne prend aucune decision automatique",
        "aucune decision n'est automatisee",
        "aucune decision n'est prise automatiquement",
        "pas de decision prise automatiquement",
    )

    positif = False
    mention_niee = False

    motifs = [h._motif(mot) for mot in MOTS_DECISION_AUTOMATIQUE]
    motifs += [_VERBE_DECISION_AUTO, _ACTION_AUTO_ALERTE]

    for motif in motifs:
        for m in re.finditer(motif, t):
            if h._mention_nie(t, m.start(), m.end()):
                mention_niee = True
            else:
                positif = True

    # Affirmation et négation à la fois : on ne tranche pas.
    if positif and (niee_explicite or mention_niee):
        return None

    if positif:
        return True

    if niee_explicite or mention_niee:
        return False

    # Une recommandation seule ne prouve pas une décision.
    return None


# ============================================================
# 6. DÉTECTION DES PERSONNES VULNÉRABLES
# ============================================================

def _echelle_etablie(texte: str) -> bool | None:
    """Valeur retenue : True seulement si la grande échelle est écrite, pas pour un ordre de grandeur."""
    detecte = _detecter_grande_echelle(texte)
    if detecte is True and not h.contient(texte, "grande echelle"):
        return None
    return detecte


def _indice_echelle(texte: str) -> bool:
    return _detecter_grande_echelle(texte) is True and _echelle_etablie(texte) is None


# « erreurs mineures » ou « incident mineur » ne désignent pas des personnes
_VULNERABLES_EXPLICITES = re.compile(
    r"\benfants?\b"
    r"|\b(?:eleves|utilisateurs|patients|personnes|candidats|clients|etudiants|usagers) mineure?s\b"
    r"|\b(?:des|les|aux|de) mineurs\b"
    r"|\bpersonnes? (?:agees?|dependantes?|handicapees?)\b"
)


def _detecter_personnes_vulnerables(
    texte: str,
) -> bool | None:
    """
    Détecte des indices de présence de personnes vulnérables.

    True  : présence explicitement mentionnée (enfants, mineurs, personnes âgées…).
    False : absence explicitement mentionnée.
    None  : aucune information suffisante, ou description contradictoire.

    Ne déduit pas la vulnérabilité d'un statut (patient, candidat, salarié) : cette
    qualification relève de l'analyse de risque (critère G29), pas de la cartographie.
    """

    t = h.norm(texte).replace("’", "'")

    niee_explicite = h.contient(
        t,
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
    )

    positif = False
    mention_niee = False

    for mot in MOTS_VULNERABLES:
        for m in re.finditer(h._motif(mot), t):
            if h._mention_nie(t, m.start(), m.end()):
                mention_niee = True
            else:
                positif = True

    if positif and (niee_explicite or mention_niee):
        return None

    if positif:
        return True

    if niee_explicite or mention_niee:
        return False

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

    # 2. Vérifier les formulations positives (un ordre de grandeur est un indice,
    #    pas une qualification : le critère G29 reste à établir).
    t = h.norm(texte).replace("’", "'")
    if any(re.search(motif, t) for motif in _INDICES_ECHELLE):
        return True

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

    return list(dict.fromkeys(h.fournisseurs_hors_ue(texte)))


def _detecter_pays(
    texte: str,
) -> list[str]:
    """
    Repère les pays hors UE mentionnés.

    La mention d'un pays ne prouve pas un transfert effectif.
    """

    return list(dict.fromkeys(h.pays_hors_ue(texte)))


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

    grande_echelle = _echelle_etablie(texte)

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


def _phrases(texte: str) -> list[str]:
    """Découpe le texte (normalisé) en phrases."""

    return [p for p in re.split(r"(?<=[.!?])\s+|\n+", h.norm(texte)) if p.strip()]


def _meme_pays(a: str, b: str) -> bool:
    na, nb = h.norm(a).strip(), h.norm(b).strip()
    return bool(na and nb and (na == nb or na in nb or nb in na))


def _localisation_composant_explicite(
    flux: Flux,
    cartographie: Cartographie,
) -> bool | None:
    """Preuve de localisation issue du pays d'hébergement explicite du composant de destination."""

    destination = h.norm(flux.destination).strip()
    if not destination:
        return None

    for composant in cartographie.composants_ia_detail:
        if h.norm(composant.nom).strip() != destination:
            continue

        pays_composant = str(composant.pays_hebergement or "").strip()
        if _est_inconnu(pays_composant):
            continue

        pays_flux = str(flux.destination_pays or "").strip()
        if not _est_inconnu(pays_flux) and not _meme_pays(pays_flux, pays_composant):
            return False

        if flux.hors_ue is True:
            return bool(h.pays_hors_ue_confirme(pays_composant))
        if flux.hors_ue is False:
            return not h.pays_hors_ue_confirme(pays_composant)

    return None


def _noms_propres(cartographie: Cartographie, description: DescriptionSysteme) -> set[str]:
    """Composants que le pays d'hébergement déclaré localise : le système lui-même, ses
    composants d'IA et ses lieux de stockage. Ni les personnes (patients, médecins, parents,
    candidats…), ni les fournisseurs externes : leur localisation doit être écrite."""

    noms = {h.norm(description.nom).strip()}
    noms |= {h.norm(n).strip() for n in cartographie.composants_ia}
    noms |= {h.norm(st.lieu).strip() for st in cartographie.stockage}

    return {n for n in noms if n and not h.fournisseurs_hors_ue(n)}


def _fournisseur_externe(destination: str, cartographie: Cartographie, organisation: str) -> bool:
    """Vrai si la destination désigne un fournisseur externe. Ne dit rien de sa localisation.

    Indices : « fournisseur » ou « prestataire » dans le nom, fournisseur connu, ou composant
    d'IA dont le fournisseur est nommé et n'est ni interne ni l'organisation elle-même.
    """

    nom = h.norm(destination).strip()

    if "interne" in nom:
        return False

    if re.search(r"\b(?:fournisseur|prestataire)\b", nom) or h.fournisseurs_hors_ue(destination):
        return True

    for composant in cartographie.composants_ia_detail:
        fournisseur = h.norm(composant.fournisseur).strip()
        if (
            h.norm(composant.nom).strip() == nom
            and not _est_inconnu(composant.fournisseur)
            and "interne" not in fournisseur
            and fournisseur not in h.norm(organisation)
        ):
            return True

    return False


def _localisation_etayee(
    flux: Flux,
    texte: str,
    pays_declare: str,
    propres: set[str],
    cartographie: Cartographie | None = None,
) -> bool:
    """Vrai si la localisation affirmée pour CE flux (hors_ue True ou False) est étayée.

    Étayée si :
    1. la destination est un composant propre du système (système, composant d'IA, stockage)
       et le pays du flux est le pays d'hébergement déclaré dans la fiche ; ou
    2. la phrase qui cite la destination la localise : pays hors UE ou « hors UE » pour
       hors_ue=True ; pays ou UE pour hors_ue=False.

    Le pays d'hébergement général ne localise jamais des personnes ni un fournisseur externe,
    et un fournisseur identifié ne prouve pas sa localisation. « Hors Union européenne » et
    « Europe de l'Est » ne comptent pas comme preuve d'une localisation dans l'UE.
    """

    pays = h.norm(flux.destination_pays).strip()
    destination = h.norm(flux.destination).strip()

    if (
        destination in propres
        and pays
        and pays == h.norm(pays_declare).strip()
        and (h.pays_hors_ue_confirme(pays_declare) == bool(flux.hors_ue))
    ):
        return True

    if cartographie is not None:
        preuve_composant = _localisation_composant_explicite(flux, cartographie)
        if preuve_composant is not None:
            return preuve_composant

    # Lieu de stockage interne (« Stockage », « Base PostgreSQL ») : la phrase peut
    # dire « les données sont stockées en France » sans reprendre ce nom.
    if (
        flux.hors_ue is False
        and pays
        and not _est_inconnu(pays)
        and re.match(r"(?:base|stockage|serveur|entrepot)\b", destination)
        and not _DESTINATION_IA.search(destination)
        and not h.fournisseurs_hors_ue(destination)
        and any(
            re.search(r"\b(?:stocke|conserve)\w*", p) and pays in _NON_UE.sub("", p)
            for p in _phrases(texte)
        )
    ):
        return True

    mots = [destination] + [m for m in re.findall(r"[a-z]{5,}", destination)]

    for phrase in _phrases(texte):
        phrase = phrase.replace("’", "'")
        if not any(m in phrase for m in mots):
            continue

        if flux.hors_ue is True:
            if h.pays_hors_ue_confirme(phrase):
                return True
            continue

        phrase = _NON_UE.sub("", phrase)
        if (pays and not _est_inconnu(pays) and pays in phrase) or any(m in phrase for m in MARQUEURS_UE):
            return True

    return False


def _sans_donnee_personnelle_declaree(texte: str) -> bool:
    """Vrai si la description DÉCLARE qu'aucune donnée personnelle n'est traitée."""

    return h.contient(
        texte,
        "aucune donnee personnelle",
        "sans donnee personnelle",
        "sans aucune donnee personnelle",
        "pas de donnee personnelle",
        "ne traite aucune donnee personnelle",
        "ne traite pas de donnee personnelle",
        "donnees non personnelles",
        "donnees anonymes",
    )


_DESTINATION_IA = re.compile(r"\b(?:fournisseur|prestataire|modele|api)\b")


def _ajouter_score(cartographie: Cartographie, texte: str) -> list[DonneeTraitee]:
    """Ajoute à `donnees` un score que le LLM n'a placé que dans les flux ou les sorties.

    Conditions : « score » est écrit dans la description, d'autres données sont
    recensées, et aucune d'elles n'est déjà un score.
    """

    donnees = list(cartographie.donnees)

    if (
        not donnees
        or cartographie.statut_donnees_personnelles == "non_identifiees"
        or not re.search(r"\bscores?\b", h.norm(texte))
        or any("score" in h.norm(d.nom) for d in donnees)
    ):
        return donnees

    candidats = list(cartographie.sorties) + [n for f in cartographie.flux for n in f.donnees]

    for nom in candidats:
        if h.norm(nom).startswith("score"):
            donnees.append(DonneeTraitee(
                nom=nom,
                categorie="autre",
                personnes_concernees=INCONNU,
                source="Calculée par le système",
                justification="Score mentionné dans la description (donnée dérivée).",
                statut_identification="a_confirmer",
            ))
            break

    return donnees


_CV_MANIFESTE = re.compile(r"\b(?:cv|curriculum vitae)\b")
_COORDONNEES_MANIFESTES = re.compile(
    r"\b(?:coordonnees?|contact|donnees? de contact|courriel|e-?mails?|telephone|"
    r"numero de telephone|adresse (?:postale|e-?mail|electronique)|adresses? (?:postales?|e-?mails?))\b"
)
_CLASSEMENT = re.compile(r"\b(?:classement|ranking|palmares)\b")
_NOMINATIF = re.compile(r"\bnominatif\w*\b")
_ANONYMISATION = re.compile(r"\banonym\w*\b")


def _cv_manifestement_personnel(donnee: DonneeTraitee, texte: str) -> bool:
    cible = h.norm(f"{donnee.nom} {donnee.justification}")
    if not _CV_MANIFESTE.search(cible) or _ANONYMISATION.search(cible):
        return False
    if re.search(r"\b(?:cv|curriculum vitae)\b[^.;!?\n]{0,35}\banonym", h.norm(texte)):
        return False
    return True


def _coordonnees_manifestement_personnelles(donnee: DonneeTraitee) -> bool:
    cible = h.norm(f"{donnee.nom} {donnee.justification}")
    if re.search(r"\badresse\s+ip\b", cible):
        return False
    return bool(_COORDONNEES_MANIFESTES.search(cible))


def _classement_nominatif_candidats(donnee: DonneeTraitee, texte: str) -> bool:
    cible = h.norm(f"{donnee.nom} {donnee.justification}")
    if not _CLASSEMENT.search(cible) and not _NOMINATIF.search(cible):
        return False
    contexte = h.norm(f"{donnee.personnes_concernees} {donnee.source}") + " " + cible
    if "candidat" in contexte:
        return True
    return bool(_NOMINATIF.search(cible) and "candidat" in h.norm(texte))


def questions_supervision_humaine(texte: str) -> list[str]:
    """Questions ciblées sur la portée de la supervision, sans présumer des réponses."""
    t = h.norm(texte or "")
    recrutement = bool(re.search(
        r"\b(?:recrut\w*|candidats?|curriculum vitae|cv|classement|preselection|emploi)\b", t))
    if recrutement:
        return [
            "Le recruteur examine-t-il aussi les candidats écartés ou mal classés ?",
            "Le recruteur peut-il modifier ou annuler le classement ?",
            "Le recruteur dispose-t-il d'une réelle capacité de décision, c'est-à-dire d'un pouvoir effectif de décision ?",
            "Les candidats sont-ils informés et peuvent-ils contester une décision ?",
        ]
    return [
        "La personne chargée de la supervision examine-t-elle aussi les personnes écartées ou mal classées ?",
        "Peut-elle modifier ou annuler la décision ou le classement ?",
        "Dispose-t-elle d'une réelle capacité de décision, c'est-à-dire d'un pouvoir effectif de décision ?",
        "Les personnes concernées sont-elles informées et peuvent-elles contester une décision ?",
    ]


def _informations_a_qualifier(cartographie: Cartographie, texte: str) -> list[str]:
    """Informations que le code exige de signaler quand le LLM les a affirmées ou oubliées.

    Ce sont des points de vérification, jamais des conclusions juridiques.
    """

    infos: list[str] = []

    # Un fournisseur sans localisation écrite : la localisation reste à établir.
    for f in cartographie.flux:
        if f.hors_ue is None:
            for nom in (f.destination, f.origine):
                if h.fournisseurs_hors_ue(nom):
                    infos.append(f"Localisation du destinataire « {nom} »")

    # Localisation hors UE établie ≠ transfert international qualifié (art. 44 s.).
    if any(f.hors_ue is True for f in cartographie.flux):
        infos.append(
            "Flux hors UE établi : qualification du transfert (exportateur, importateur, "
            "art. 44 RGPD et suivants) et garanties à documenter"
        )

    # Ce qu'un modèle ou un fournisseur reçoit réellement est rarement écrit.
    for f in cartographie.flux:
        if f.donnees and (
            _DESTINATION_IA.search(h.norm(f.destination))
            or h.fournisseurs_hors_ue(f.destination)
        ):
            infos.append(f"Données effectivement transmises à « {f.destination} » : à confirmer")

    # Action ou décision automatisée ≠ décision relevant de l'art. 22.
    if cartographie.decisions_automatisees is True:
        infos.append(
            "Art. 22 RGPD : effets juridiques ou significatifs de la décision ou de l'action "
            "automatisée, et intervention humaine effective, à qualifier"
        )

    # « Plusieurs milliers » est un indice, pas la qualification de grande échelle.
    if _indice_echelle(texte):
        infos.append(INFO_INDICE_ECHELLE)

    # Une donnée recensée n'est pas forcément une donnée personnelle.
    personnelles_ecrites = (
        h.contient(texte, "donnee personnelle", "donnees personnelles")
        and not h.contient(texte, "aucune donnee personnelle", "sans donnee personnelle",
                           "sans aucune donnee personnelle", "pas de donnee personnelle")
    )
    if cartographie.statut_donnees_personnelles != "non_identifiees" and not personnelles_ecrites:
        for d in cartographie.donnees:
            if d.categorie in ("contenu_utilisateur", "connexion_technique", "autre"):
                if (_cv_manifestement_personnel(d, texte)
                        or _coordonnees_manifestement_personnelles(d)
                        or _classement_nominatif_candidats(d, texte)):
                    continue
                infos.append(f"Confirmer si les données « {d.nom} » contiennent des données personnelles")

    if cartographie.supervision_humaine.presente == "oui":
        infos.extend(questions_supervision_humaine(texte))

    return infos


def _garde_fous(
    cartographie: Cartographie,
    description: DescriptionSysteme | None = None,
) -> Cartographie:
    """
    Vérifie certaines incohérences avant transmission
    aux autres agents.

    Cette fonction ne remplace pas une vérification juridique.
    """

    texte = _texte_heuristiques(description) if description else ""
    donnees_corrigees = []

    for donnee in cartographie.donnees:

        # Une photo ou un visage n'est pas une donnée biométrique de l'art. 9 sans traitement
        # technique d'identification unique : sans indice dans la description, on la reclasse.
        if (
            description is not None
            and donnee.categorie == "biometrique"
            and not h.contient(texte, *MOTS_BIOMETRIE)
        ):
            donnee = donnee.model_copy(update={
                "categorie": "identification",
                "justification": (donnee.justification + " " if donnee.justification != INCONNU else "")
                + "Reclassée : aucune identification biométrique unique n'est décrite (RGPD art. 4.14 et 9).",
            })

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

    # Même règle que pour les acteurs : pas de rôle « sous-traitant » non écrit.
    if description is not None and not h.contient(
        texte, "sous-traitant", "sous traitant", "prestataire"
    ):
        destinataires = [
            re.sub(r"\s*\([^)]*sous[- ]traitant[^)]*\)", "", d, flags=re.IGNORECASE)
            for d in destinataires
        ]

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

    # Toute localisation (hors_ue True ou False) doit être étayée flux par flux ;
    # sinon elle est inconnue (None) : ni le pays d'hébergement général, ni un fournisseur
    # identifié ne localisent un flux.
    flux_corriges = []
    propres = _noms_propres(cartographie, description) if description is not None else set()
    manquantes = list(cartographie.informations_manquantes)

    for f in cartographie.flux:
        if (
            description is not None
            and f.hors_ue is not None
            and not _localisation_etayee(
                f, texte, description.pays_hebergement or "", propres, cartographie=cartographie)
        ):
            maj_flux = {"hors_ue": None, "destination_pays": INCONNU}
            if f.hors_ue is True:
                # Le flux existe, mais sa destination hors UE n'est pas établie.
                maj_flux["statut_transfert"] = "a_verifier"
                manquantes.append(f"Localisation du destinataire « {f.destination} »")
            f = f.model_copy(update=maj_flux)

        # Localisation inconnue mais pays affirmé : même exigence de preuve.
        elif (
            description is not None
            and f.hors_ue is None
            and not _est_inconnu(f.destination_pays)
            and not _localisation_etayee(
                f.model_copy(update={"hors_ue": h.pays_hors_ue_confirme(f.destination_pays)}),
                texte, description.pays_hebergement or "", propres, cartographie=cartographie)
        ):
            f = f.model_copy(update={"destination_pays": INCONNU})

        # Fournisseur externe non localisé : le flux reste recensé et hors_ue reste None,
        # mais la question du transfert (art. 44 à 49) est à vérifier.
        if (
            description is not None
            and f.hors_ue is None
            and cartographie.statut_donnees_personnelles != "non_identifiees"
            and not _sans_donnee_personnelle_declaree(texte)
            and _fournisseur_externe(f.destination, cartographie, description.organisation)
        ):
            f = f.model_copy(update={"statut_transfert": "a_verifier"})
            manquantes.append(
                f"Flux vers « {f.destination} » : localisation inconnue ; vérifier s'il existe "
                "un transfert hors UE (art. 44 à 49 RGPD)"
            )
        flux_corriges.append(f)

    cartographie = cartographie.model_copy(
        update={
            "donnees": donnees_corrigees,
            "flux": flux_corriges,
            "destinataires": destinataires,
            "acteurs": acteurs,
            "informations_manquantes": list(dict.fromkeys(manquantes)),
        }
    )

    if description is not None:
        cartographie = cartographie.model_copy(
            update={"donnees": _ajouter_score(cartographie, texte)}
        )

        cartographie = exiger_preuves(
            cartographie, description,
            decisions=_detecter_decisions(texte),
            echelle=_echelle_etablie(texte),
            vulnerables=_detecter_personnes_vulnerables(texte),
            supervision_citee=_detecter_supervision(texte).presente == "oui",
            vulnerables_explicites=bool(_VULNERABLES_EXPLICITES.search(h.norm(texte))),
        )

        # « non_identifiees » = absence de donnée personnelle DÉCLARÉE ; sinon a_confirmer.
        if (
            cartographie.statut_donnees_personnelles == "non_identifiees"
            and not _sans_donnee_personnelle_declaree(texte)
        ):
            cartographie = cartographie.model_copy(update={"statut_donnees_personnelles": "a_confirmer"})

        a_qualifier = _informations_a_qualifier(cartographie, texte)
        cartographie = cartographie.model_copy(update={
            "informations_manquantes": list(dict.fromkeys(
                cartographie.informations_manquantes + a_qualifier)),
        })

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

    # --------------------------------------------------------
    # 11.1 Exécution : LLM configuré, ou réponse simulée si LLM_MODE == "mock"
    #      (appeler_json trace l'étape « agent1 » dans les deux modes)
    # --------------------------------------------------------

    cartographie = appeler_json(
        systeme=SYSTEM_PROMPT,
        utilisateur=(
            "Voici la description du système à cartographier :\n\n"
            + _texte_description(description)
            + "\n\nProduis une cartographie complète et prudente."
        ),
        schema=Cartographie,
        modele=config.MODELE_PETIT,
        mock=lambda: _mock(description),
        etape="agent1",
        id_execution=etat.id_execution,
        temperature=0.0,
    )

    # --------------------------------------------------------
    # 11.2 Application des garde-fous
    # --------------------------------------------------------

    cartographie = _garde_fous(cartographie, description)

    return {
        "cartographie": cartographie
    }