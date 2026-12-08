"""Contrats de données (Pydantic v2) entre les agents.

Chaque agent produit un objet typé et validé : le LLM produit du JSON,
le code valide avant toute utilisation (Chapitre 1, §5.1).
Ce fichier est le CONTRAT partagé avec le binôme (RAG + Agent 2).
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from schemas.legal_analysis import LegalAnalysis   # contrat de l'Agent 2 (dépôt d'origine)

# ---------------------------------------------------------------------------
# Entrée : description du système d'IA à auditer (bloc ROUGE)
# ---------------------------------------------------------------------------


class DescriptionSysteme(BaseModel):
    nom: str = Field(min_length=1)
    description: str = Field(min_length=20, description="Finalité, fonctionnement, données, utilisateurs")
    organisation: str = "Non précisée"
    pays_hebergement: str = "Non précisé"


# ---------------------------------------------------------------------------
# RAG (binôme) : extrait de texte réglementaire
# ---------------------------------------------------------------------------

SourceTexte = Literal["RGPD", "AI Act", "CNIL"]


class Extrait(BaseModel):
    source: SourceTexte
    article: str            # ex. "Art. 35", "Annexe III", "Considérants" ou nom d'un guide CNIL
    titre: str
    texte: str
    score: float = 0.0
    document: str = ""      # fichier d'origine, ex. "RGPD_2016_679_FR.pdf"
    page: Optional[int] = None   # page du PDF (1 = première page)

    @property
    def reference(self) -> str:
        page = f", p. {self.page}" if self.page else ""
        return f"{self.source} — {self.article} ({self.document}{page})"


# ---------------------------------------------------------------------------
# Agent 1 : Cartographe-Flux
# ---------------------------------------------------------------------------

CategorieDonnee = Literal[
    "identification", "contact", "professionnelle", "financiere",
    "localisation", "connexion_technique", "contenu_utilisateur",
    "sante", "biometrique", "origine_ethnique", "opinions_politiques",
    "convictions_religieuses", "appartenance_syndicale", "genetique",
    "vie_sexuelle", "infractions_penales", "autre",
]

CATEGORIES_SENSIBLES = {
    "sante", "biometrique", "origine_ethnique", "opinions_politiques",
    "convictions_religieuses", "appartenance_syndicale", "genetique",
    "vie_sexuelle",
}


class DonneeTraitee(BaseModel):
    nom: str
    categorie: CategorieDonnee
    personnes_concernees: str
    source: str
    duree_conservation: str = "Non précisée"

    @property
    def sensible(self) -> bool:
        return self.categorie in CATEGORIES_SENSIBLES


class Flux(BaseModel):
    origine: str
    destination: str
    donnees: list[str]
    hors_ue: bool = False
    description: str = ""


class Cartographie(BaseModel):
    finalites: list[str] = Field(min_length=1)
    donnees: list[DonneeTraitee] = Field(min_length=1)
    flux: list[Flux] = Field(default_factory=list)
    destinataires: list[str] = Field(default_factory=list)
    composants_ia: list[str] = Field(default_factory=list)
    decisions_automatisees: bool = False
    grande_echelle: bool = False
    personnes_vulnerables: bool = False

    @property
    def a_donnees_sensibles(self) -> bool:
        return any(d.sensible for d in self.donnees)

    @property
    def a_transferts_hors_ue(self) -> bool:
        return any(f.hors_ue for f in self.flux)


# ---------------------------------------------------------------------------
# Agent 2 : Vérificateur-Base-Légale (binôme)
# ---------------------------------------------------------------------------

BaseLegale = Literal[
    "consentement", "contrat", "obligation_legale",
    "interets_vitaux", "mission_interet_public", "interets_legitimes",
]


class AnalyseFinalite(BaseModel):
    finalite: str
    base_legale: BaseLegale
    justification: str
    articles: list[str] = Field(default_factory=list)
    conforme: bool
    points_attention: list[str] = Field(default_factory=list)


class VerificationBaseLegale(BaseModel):
    analyses: list[AnalyseFinalite] = Field(min_length=1)
    exception_art9: Optional[str] = None   # si données sensibles
    transferts_encadres: Optional[bool] = None
    analyse_juridique: Optional[LegalAnalysis] = None   # obligations sourcées (document + page), schéma du dépôt
    sources: list[Extrait] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Agent 3 : Évaluateur-Risque
# ---------------------------------------------------------------------------

NiveauAIAct = Literal["interdit", "haut_risque", "transparence", "minimal"]

DomaineAnnexeIII = Literal[
    "aucun", "biometrie", "infrastructures_critiques", "education",
    "emploi", "services_essentiels", "repression", "migration",
    "justice_democratie",
]


class CriteresG29(BaseModel):
    """Les 9 critères du G29 (WP248), notés 0/1 par le LLM ; le CODE fait la somme."""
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
        return sum(self.model_dump().values())


Echelle = Literal[1, 2, 3, 4]   # 1 négligeable, 2 limitée, 3 importante, 4 maximale

TypeRisque = Literal["acces_illegitime", "modification_non_desiree", "disparition_donnees"]


class RisqueCNIL(BaseModel):
    type: TypeRisque
    sources_risque: list[str]
    impacts: list[str]
    gravite: Echelle
    vraisemblance: Echelle
    mesures: list[str] = Field(min_length=1)

    @property
    def score(self) -> int:
        return self.gravite * self.vraisemblance

    @property
    def niveau(self) -> str:
        # Convention du projet (documentée dans le README) : calculée par le code.
        if self.gravite >= 3 and self.vraisemblance >= 3:
            return "élevé"
        if self.score >= 6:
            return "modéré"
        return "faible"


class PropositionRisque(BaseModel):
    """Sortie brute du LLM (avant application des règles déterministes)."""
    domaine_annexe_iii: DomaineAnnexeIII
    pratique_interdite: bool
    interaction_directe_humains: bool
    genere_contenu_synthetique: bool
    justification_ai_act: str
    criteres_g29: CriteresG29
    risques: list[RisqueCNIL] = Field(min_length=3, max_length=3)


class EvaluationRisque(BaseModel):
    """Sortie finale de l'Agent 3 : proposition LLM + verdicts calculés par le code."""
    proposition: PropositionRisque
    niveau_ai_act: NiveauAIAct
    obligations_ai_act: list[str]
    total_g29: int
    aipd_obligatoire: bool
    motif_aipd: str
    niveau_risque_global: Literal["faible", "modéré", "élevé"]


# ---------------------------------------------------------------------------
# Agent 4 : Rédacteur-AIPD (+ Critique)
# ---------------------------------------------------------------------------

SECTIONS_AIPD = [
    "1. Contexte du traitement",
    "2. Principes fondamentaux",
    "3. Risques sur la vie privée",
    "4. Conformité AI Act",
    "5. Plan d'action",
    "6. Conclusion et validation",
]


class SectionAIPD(BaseModel):
    titre: str
    contenu: str = Field(min_length=30)


class AIPD(BaseModel):
    titre: str
    sections: list[SectionAIPD] = Field(min_length=1)
    articles_cites: list[str] = Field(default_factory=list)
    risques_residuels: str = ""


class Critique(BaseModel):
    erreurs_deterministes: list[str]   # rétroaction externe (code)
    remarques_llm: list[str] = Field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.erreurs_deterministes


# ---------------------------------------------------------------------------
# État partagé LangGraph
# ---------------------------------------------------------------------------


class EtatAudit(BaseModel):
    entree: DescriptionSysteme
    cartographie: Optional[Cartographie] = None
    base_legale: Optional[VerificationBaseLegale] = None
    evaluation: Optional[EvaluationRisque] = None
    aipd: Optional[AIPD] = None
    critiques: list[Critique] = Field(default_factory=list)
    iteration: int = 0
    erreur: Optional[str] = None
    id_execution: str = ""
