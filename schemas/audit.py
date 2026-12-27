"""Contrats de données Pydantic v2 entre les agents.

Chaque agent produit un objet typé et validé.
Le LLM produit du JSON et Pydantic valide les données avant utilisation.

Agents :
- Agent 1 : Cartographe-Flux
- Agent 2 : Vérificateur-Base-Légale
- Agent 3 : Évaluateur-Risque
- Agent 4 : Rédacteur-AIPD

Les contrats partagés sont conservés pour assurer la compatibilité
entre les agents.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

from schemas.legal_analysis import LegalAnalysis


# ============================================================
# ENTRÉE : DESCRIPTION DU SYSTÈME D'IA
# ============================================================


class DescriptionSysteme(BaseModel):
    """Informations fournies par l'utilisateur sur le système à auditer."""

    nom: str = Field(
        min_length=1,
        description="Nom du système d'intelligence artificielle."
    )

    description: str = Field(
        min_length=20,
        description=(
            "Description du fonctionnement, des finalités, "
            "des données traitées et des utilisateurs."
        )
    )

    organisation: str = Field(
        default="Non précisée",
        description="Organisation responsable du système."
    )

    pays_hebergement: str = Field(
        default="Non précisé",
        description="Pays dans lequel le système est hébergé."
    )


# ============================================================
# RAG : EXTRAITS RÉGLEMENTAIRES
# ============================================================


SourceTexte = Literal["RGPD", "AI Act", "CNIL"]


class Extrait(BaseModel):
    """Extrait réglementaire retourné par le système RAG."""

    source: SourceTexte
    article: str
    titre: str
    texte: str

    score: float = 0.0

    document: str = ""
    page: Optional[int] = None

    @property
    def reference(self) -> str:
        """Construit une référence documentaire lisible."""

        page = f", p. {self.page}" if self.page is not None else ""

        return (
            f"{self.source} — {self.article} "
            f"({self.document}{page})"
        )


# ============================================================
# AGENT 1 : CARTOGRAPHE-FLUX
# ============================================================


# Valeur unique utilisée quand une information est absente de la description.
INCONNU = "Non précisée"

# Réponse fermée qui autorise l'incertitude.
Incertain = Literal["oui", "non", "inconnu"]


# ------------------------------------------------------------
# Catégories de données
# ------------------------------------------------------------


CategorieDonnee = Literal[
    "identification",
    "contact",
    "professionnelle",
    "financiere",
    "localisation",
    "connexion_technique",
    "contenu_utilisateur",
    "sante",
    "biometrique",
    "origine_ethnique",
    "opinions_politiques",
    "convictions_religieuses",
    "appartenance_syndicale",
    "genetique",
    "vie_sexuelle",
    "infractions_penales",
    "autre",
]


# Catégories particulières relevant de l'article 9 du RGPD.
# Attention : les données biométriques relèvent de l'article 9
# lorsqu'elles sont traitées aux fins d'identifier une personne
# physique de manière unique.
#
# Les données relatives aux infractions pénales relèvent
# d'un régime distinct : article 10 du RGPD.

CATEGORIES_SENSIBLES = {
    "sante",
    "biometrique",
    "origine_ethnique",
    "opinions_politiques",
    "convictions_religieuses",
    "appartenance_syndicale",
    "genetique",
    "vie_sexuelle",
}


class DonneeTraitee(BaseModel):
    """Description d'une donnée traitée par le système d'IA."""

    nom: str = Field(
        min_length=1,
        description="Nom précis de la donnée."
    )

    categorie: CategorieDonnee

    personnes_concernees: str = Field(
        min_length=1,
        description="Personnes auxquelles la donnée se rapporte."
    )

    source: str = Field(
        min_length=1,
        description="Origine ou source de collecte de la donnée."
    )

    duree_conservation: str = Field(
        default=INCONNU,
        description="Durée de conservation annoncée ou constatée."
    )

    justification: str = Field(
        default=INCONNU,
        description=(
            "Élément de la description qui justifie "
            "l'identification de cette donnée."
        )
    )

    statut_identification: Literal[
        "confirmee",
        "a_confirmer",
    ] = "a_confirmer"

    @property
    def sensible(self) -> bool:
        """Indicateur de vigilance pour les catégories de l'article 9.

        Ce résultat n'est pas une conclusion juridique automatique.
        Le cas des données biométriques doit être vérifié.
        """

        return self.categorie in CATEGORIES_SENSIBLES

    @property
    def donnee_penale(self) -> bool:
        """Indique une donnée relevant potentiellement de l'article 10."""

        return self.categorie == "infractions_penales"


# ------------------------------------------------------------
# Acteurs du système
# ------------------------------------------------------------


RoleActeur = Literal[
    "utilisateur",
    "personne_concernee",
    "responsable_traitement",
    "sous_traitant",
    "destinataire",
    "inconnu",
]


class Acteur(BaseModel):
    """Personne ou organisation intervenant autour du système."""

    nom: str = Field(
        min_length=1,
        description="Nom ou rôle de l'acteur."
    )

    role: RoleActeur = "inconnu"


# ------------------------------------------------------------
# Stockage des données
# ------------------------------------------------------------


class Stockage(BaseModel):
    """Lieu de conservation des données."""

    lieu: str = Field(
        min_length=1,
        description="Système ou base de stockage."
    )

    pays: str = Field(
        default=INCONNU,
        description="Pays dans lequel les données sont stockées."
    )

    donnees: list[str] = Field(
        default_factory=list,
        description="Données conservées à cet endroit."
    )


# ------------------------------------------------------------
# Composants d'intelligence artificielle
# ------------------------------------------------------------


class ComposantIA(BaseModel):
    """Modèle ou API d'IA, avec son fournisseur et son hébergement."""

    nom: str = Field(
        min_length=1,
        description="Nom du modèle ou de l'API d'IA."
    )

    fournisseur: str = Field(
        default=INCONNU,
        description="Organisation qui fournit le modèle."
    )

    pays_hebergement: str = Field(
        default=INCONNU,
        description="Pays dans lequel le modèle est exécuté."
    )


# ------------------------------------------------------------
# Supervision humaine
# ------------------------------------------------------------


class SupervisionHumaine(BaseModel):
    """Intervention humaine dans le fonctionnement du système."""

    presente: Incertain = "inconnu"

    description: str = INCONNU


# ------------------------------------------------------------
# Flux de données
# ------------------------------------------------------------


class Flux(BaseModel):
    """Représente un flux de données entre deux composants.

    Le statut du flux et sa localisation géographique
    sont deux informations indépendantes.

    Statuts (aucun ne qualifie juridiquement un transfert international) :
    - statut_transfert = "confirme"      : l'existence du flux est établie ou découle de la
                                           description (ex. « interroge l'API X »).
    - statut_transfert = "a_verifier"    : l'existence ou la localisation du flux est à vérifier.
    - statut_transfert = "non_identifie" : aucun flux établi.
    - hors_ue = True  : destination hors UE établie PAR LA DESCRIPTION pour CE flux.
    - hors_ue = False : destination dans l'UE établie par la description pour CE flux.
    - hors_ue = None  : localisation inconnue (un fournisseur identifié ne la prouve pas ;
                        le pays d'hébergement du système ne localise ni personnes ni prestataires).

    Qualifier un transfert au sens des art. 44 et suivants du RGPD (exportateur soumis au RGPD,
    importateur en pays tiers, communication des données) relève de l'analyse juridique,
    pas de la cartographie.

    Exemple :
    - statut_transfert = confirme
    - hors_ue = None

    Cela signifie que le flux est identifié, mais que sa destination
    géographique reste inconnue.

    La localisation géographique ne permet pas, à elle seule,
    de confirmer l'existence ou le statut d'un transfert.
    """

    origine: str = Field(
        min_length=1,
        description="Composant ou acteur à l'origine du flux."
    )

    destination: str = Field(
        min_length=1,
        description="Composant ou acteur qui reçoit les données."
    )

    donnees: list[str] = Field(
        default_factory=list,
        description="Données transportées par ce flux."
    )

    hors_ue: Optional[bool] = Field(
        default=None,
        description=(
            "True si la destination hors UE est confirmée, "
            "False si la destination dans l'UE est confirmée, "
            "None si la localisation est inconnue."
        )
    )

    destination_pays: str = Field(
        default=INCONNU,
        description="Pays de destination des données."
    )

    statut_transfert: Literal[
        "confirme",
        "a_verifier",
        "non_identifie",
    ] = Field(
        default="non_identifie",
        description=(
            "Indique si le flux ou transfert est confirmé, "
            "à vérifier ou non identifié."
        )
    )

    description: str = ""

    @model_validator(mode="after")
    def _coherence_transfert(self):
        """La localisation et le statut du transfert sont indépendants.

        Ne modifie pas automatiquement le statut en fonction
        de la localisation géographique.
        """
        return self


# ------------------------------------------------------------
# Cartographie globale
# ------------------------------------------------------------


class Cartographie(BaseModel):
    """Résultat structuré de l'Agent 1 : Cartographe-Flux."""

    finalites: list[str] = Field(
        min_length=1,
        description="Finalités du traitement des données."
    )

    donnees: list[DonneeTraitee] = Field(
        default_factory=list,
        description="Données personnelles identifiées ou à confirmer."
    )

    # « identifiees » = toutes les données recensées sont confirmées par la description ;
    # ce n'est PAS la confirmation que ces données sont personnelles (voir
    # informations_manquantes). « non_identifiees » = aucune donnée recensée et l'absence
    # de donnée personnelle est déclarée. « a_confirmer » = tout le reste.
    statut_donnees_personnelles: Literal[
        "identifiees",
        "non_identifiees",
        "a_confirmer",
    ] = "a_confirmer"

    flux: list[Flux] = Field(
        default_factory=list,
        description="Flux de données entre les composants."
    )

    destinataires: list[str] = Field(
        default_factory=list,
        description="Destinataires des données."
    )

    composants_ia: list[str] = Field(
        default_factory=list,
        description="Modèles, API et composants d'intelligence artificielle."
    )

    # None signifie que la description ne permet pas de conclure.
    # True  : une décision OU une action automatisée est mentionnée (ex. alerte envoyée
    #         automatiquement au-delà d'un seuil). Ce n'est pas une qualification au titre
    #         de l'art. 22 RGPD (effets juridiques ou significatifs, intervention humaine
    #         effective), signalée dans informations_manquantes.
    # False : absence explicitement écrite. None : inconnu ou description contradictoire.
    decisions_automatisees: Optional[bool] = None

    # True : un INDICE de grande échelle est écrit (ex. « plusieurs milliers d'élèves ») ;
    #        le critère G29 (nombre, volume, durée, étendue) reste à qualifier.
    grande_echelle: Optional[bool] = None

    # True : des personnes vulnérables sont citées (mineurs, enfants, personnes âgées…).
    #        Un statut (patient, candidat, salarié) ne suffit pas : None, à qualifier au G29.
    personnes_vulnerables: Optional[bool] = None

    # Informations complémentaires de l'Agent 1.

    acteurs: list[Acteur] = Field(
        default_factory=list,
        description="Utilisateurs, personnes concernées et autres acteurs."
    )

    stockage: list[Stockage] = Field(
        default_factory=list,
        description="Lieux de stockage des données."
    )

    traitements: list[str] = Field(
        default_factory=list,
        description="Étapes de traitement réalisées."
    )

    composants_ia_detail: list[ComposantIA] = Field(
        default_factory=list,
        description="Détails des modèles, fournisseurs et pays d'hébergement."
    )

    sorties: list[str] = Field(
        default_factory=list,
        description="Résultats produits par le système."
    )

    supervision_humaine: SupervisionHumaine = Field(
        default_factory=SupervisionHumaine,
        description="Intervention humaine dans le système."
    )

    informations_manquantes: list[str] = Field(
        default_factory=list,
        description=(
            "Informations nécessaires à la cartographie "
            "mais absentes de la description."
        )
    )

    @model_validator(mode="after")
    def verifier_coherence_donnees(self):
        """Vérifie la cohérence du statut des données personnelles."""

        if not self.donnees:
            # Aucune donnée recensée ne permet pas de conclure
            # que des données personnelles ont été identifiées.
            if self.statut_donnees_personnelles == "identifiees":
                self.statut_donnees_personnelles = "a_confirmer"
            return self

        if all(d.statut_identification == "confirmee" for d in self.donnees):
            self.statut_donnees_personnelles = "identifiees"
        else:
            self.statut_donnees_personnelles = "a_confirmer"

        return self

    @property
    def a_donnees_sensibles(self) -> bool:
        """Indicateur de vigilance pour les catégories de l'article 9."""

        return any(d.sensible for d in self.donnees)

    @property
    def a_donnees_penales(self) -> bool:
        """Indique si des données pénales ont été identifiées."""

        return any(d.donnee_penale for d in self.donnees)

    @property
    def a_transferts_hors_ue(self) -> bool:
        """Vrai si au moins un flux confirmé a une destination hors UE établie
        ET que le traitement porte sur des données personnelles (ou n'est pas déclaré
        sans donnée personnelle).

        Indicateur de vigilance : c'est une LOCALISATION établie, pas la qualification
        juridique d'un transfert (art. 44 et suivants), qui reste à faire. Un flux
        sans donnée personnelle ne relève pas du chapitre V du RGPD.
        """

        if self.statut_donnees_personnelles == "non_identifiees":
            return False

        return any(
            f.hors_ue is True and f.statut_transfert == "confirme"
            for f in self.flux
        )

    @property
    def transferts_a_verifier(self) -> bool:
        """Indique si au moins un transfert doit être vérifié."""

        return any(
            f.statut_transfert == "a_verifier"
            for f in self.flux
        )


# ============================================================
# AGENT 2 : VÉRIFICATEUR-BASE-LÉGALE
# ============================================================


BaseLegale = Optional[Literal[
    "consentement",
    "contrat",
    "obligation_legale",
    "interets_vitaux",
    "mission_interet_public",
    "interets_legitimes",
]]


class AnalyseFinalite(BaseModel):
    """Analyse juridique d'une finalité de traitement."""

    finalite: str

    # None signifie que les informations sont insuffisantes
    # pour déterminer la base légale.
    base_legale: BaseLegale = None

    justification: str

    articles: list[str] = Field(
        default_factory=list
    )

    # None signifie que la conformité ne peut pas encore
    # être déterminée avec les informations disponibles.
    conforme: Optional[bool] = None

    points_attention: list[str] = Field(
        default_factory=list
    )


class VerificationBaseLegale(BaseModel):
    """Résultat de la vérification juridique de l'Agent 2."""

    analyses: list[AnalyseFinalite] = Field(
        min_length=1
    )

    exception_art9: Optional[str] = None

    transferts_encadres: Optional[bool] = None

    analyse_juridique: Optional[LegalAnalysis] = None

    sources: list[Extrait] = Field(
        default_factory=list
    )


# ============================================================
# AGENT 3 : ÉVALUATEUR-RISQUE
# ============================================================


NiveauAIAct = Literal[
    "interdit",
    "haut_risque",
    "transparence",
    "minimal",
]


DomaineAnnexeIII = Literal[
    "aucun",
    "biometrie",
    "infrastructures_critiques",
    "education",
    "emploi",
    "services_essentiels",
    "repression",
    "migration",
    "justice_democratie",
]


BaseClassificationHautRisque = Literal[
    "aucune",
    "article_6_1_annexe_I",
    "article_6_2_annexe_III",
    "a_verifier",
]


StatutPratiqueInterdite = Literal[
    "aucune",
    "interdite",
    "a_verifier",
]


CategoriePratiqueInterdite = Literal[
    "aucune",
    "notation_sociale",
    "intime_non_consenti_ba",
    "abus_sexuels_enfants_bb",
    "a_verifier",
]


RoleActeurPratiqueInterdite = Literal["fournisseur", "deployeur", "inconnu"]


class ConditionsPratiqueBA(BaseModel):
    """Conditions propres au point (ba) de l'article 5 modifié (matériel intime)."""

    type_operation: Literal["generation", "manipulation", "generation_et_manipulation", "inconnu"] = "inconnu"
    consentement_libre_specifique_eclaire_univoque_explicite: bool | None = None
    manipulation_sans_aggravation_visibilite: bool | None = None
    manipulation_sans_modification_nature: bool | None = None


class ConditionsPratiqueBB(BaseModel):
    """Condition propre au point (bb) de l'article 5 modifié (abus sexuels sur mineurs)."""

    defense_sans_droit_applicable: bool | None = None


class ConditionsFournisseur1A(BaseModel):
    """Conditions du fournisseur au titre de l'article 5(1a)(a), communes à (ba) et (bb)."""

    destination_interdite: bool | None = None
    resultat_raisonnablement_previsible_et_reproductible: bool | None = None
    sans_modification_technique_importante: bool | None = None
    garanties_adequates: bool | None = None


class ConditionsDeployeur1A(BaseModel):
    """Conditions du déployeur au titre de l'article 5(1a)(b), communes à (ba) et (bb)."""

    but_deployeur: bool | None = None
    situation_accidentelle: bool | None = None


class AnalysePratiqueInterdite(BaseModel):
    """Analyse structurée de l'article 5 modifié, sans booléen universel de consentement ou de garanties."""

    statut: StatutPratiqueInterdite = "aucune"
    categorie: CategoriePratiqueInterdite = "aucune"
    role_acteur: RoleActeurPratiqueInterdite = "inconnu"
    motif: str = ""
    conditions_ba: ConditionsPratiqueBA | None = None
    conditions_bb: ConditionsPratiqueBB | None = None
    conditions_fournisseur_1a: ConditionsFournisseur1A | None = None
    conditions_deployeur_1a: ConditionsDeployeur1A | None = None


class CriteresG29(BaseModel):
    """Les neuf critères du G29 (WP248).

    Le LLM fournit les valeurs 0/1.
    Le code calcule le total.
    """

    evaluation_notation: Literal[0, 1]

    decision_automatique_effet_juridique: Literal[0, 1]

    surveillance_systematique: Literal[0, 1]

    donnees_sensibles: Literal[0, 1]

    grande_echelle: Literal[0, 1]

    croisement_donnees: Literal[0, 1]

    personnes_vulnerables: Literal[0, 1]

    usage_innovant: Literal[0, 1]

    exclusion_droit_service: Literal[0, 1]

    def total(self) -> int:
        """Calcule le nombre de critères satisfaits."""

        return sum(self.model_dump().values())


Echelle = Literal[1, 2, 3, 4]


TypeRisque = Literal[
    "acces_illegitime",
    "modification_non_desiree",
    "disparition_donnees",
]


class RisqueCNIL(BaseModel):
    """Risque relatif à la sécurité et à la vie privée."""

    type: TypeRisque

    sources_risque: list[str]

    impacts: list[str]

    gravite: Echelle

    vraisemblance: Echelle

    mesures: list[str] = Field(
        min_length=1
    )

    @property
    def score(self) -> int:
        """Score calculé à partir de la gravité et de la vraisemblance."""

        return self.gravite * self.vraisemblance

    @property
    def niveau(self) -> str:
        """Détermine le niveau selon la convention du projet."""

        if self.gravite >= 3 and self.vraisemblance >= 3:
            return "élevé"

        if self.score >= 6:
            return "modéré"

        return "faible"


class PropositionRisque(BaseModel):
    """Proposition initiale produite par le LLM."""

    domaine_annexe_iii: DomaineAnnexeIII

    base_classification_haut_risque: BaseClassificationHautRisque = "aucune"

    pratique_interdite: bool = False

    analyse_pratique_interdite: AnalysePratiqueInterdite | None = None

    interaction_directe_humains: bool

    genere_contenu_synthetique: bool

    justification_ai_act: str

    criteres_g29: CriteresG29

    risques: list[RisqueCNIL] = Field(
        min_length=3,
        max_length=3
    )


class EvaluationRisque(BaseModel):
    """Évaluation finale produite par l'Agent 3."""

    proposition: PropositionRisque

    niveau_ai_act: NiveauAIAct

    obligations_ai_act: list[str]

    total_g29: int

    aipd_obligatoire: bool

    motif_aipd: str

    niveau_risque_global: Literal[
        "faible",
        "modéré",
        "élevé",
    ]

    # Calculés par le code (jamais par le LLM).
    # Échéance courte, affichée dans la synthèse du PDF.
    echeance_ai_act: str = ""

    # Paragraphe de calendrier d'application, ajouté à la section 4 de l'AIPD.
    calendrier_ai_act: str = ""

    # Extraits consultés par l'Agent 3 (métadonnées seules, texte vidé).
    sources_consultees: list[Extrait] = Field(
        default_factory=list
    )

    # Corrections apportées par le code à la proposition du LLM
    # (critères G29 déduits de la cartographie, indicateurs non corroborés).
    corrections_code: list[str] = Field(
        default_factory=list
    )

    # Informations absentes qui empêchent de conclure avec certitude (calculées par le code).
    informations_insuffisantes: list[str] = Field(
        default_factory=list
    )


# ============================================================
# AGENT 4 : RÉDACTEUR-AIPD ET CRITIQUE
# ============================================================


SECTIONS_AIPD = [
    "1. Contexte du traitement",
    "2. Principes fondamentaux",
    "3. Risques sur la vie privée",
    "4. Conformité AI Act",
    "5. Plan d'action",
    "6. Conclusion et validation",
]


class SectionAIPD(BaseModel):
    """Une section du rapport AIPD."""

    titre: str

    contenu: str = Field(
        min_length=30
    )


class AIPD(BaseModel):
    """Rapport final d'analyse d'impact."""

    titre: str

    sections: list[SectionAIPD] = Field(
        min_length=1
    )

    articles_cites: list[str] = Field(
        default_factory=list
    )

    risques_residuels: str = ""


class Critique(BaseModel):
    """Résultat de la vérification du rapport."""

    erreurs_deterministes: list[str]

    remarques_llm: list[str] = Field(
        default_factory=list
    )

    @property
    def ok(self) -> bool:
        return not self.erreurs_deterministes


# ============================================================
# ÉTAT PARTAGÉ LANGGRAPH
# ============================================================


class EtatAudit(BaseModel):
    """État partagé entre les différents agents."""

    entree: DescriptionSysteme

    cartographie: Optional[Cartographie] = None

    base_legale: Optional[VerificationBaseLegale] = None

    evaluation: Optional[EvaluationRisque] = None

    aipd: Optional[AIPD] = None

    critiques: list[Critique] = Field(
        default_factory=list
    )

    iteration: int = 0

    erreur: Optional[str] = None

    id_execution: str = ""