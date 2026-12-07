
from pydantic import BaseModel, Field
from typing import List


class LegalObligation(BaseModel):
    regulation: str = Field(
        description="Nom de la réglementation : RGPD, AI Act ou CNIL"
    )

    reference: str = Field(
        description="Article ou référence réglementaire"
    )

    obligation: str = Field(
        description="Description de l'obligation"
    )

    justification: str = Field(
        description="Pourquoi cette obligation peut s'appliquer"
    )

    source: str = Field(
        description="Nom du document réglementaire"
    )

    page: int = Field(
        description="Numéro de page du document"
    )

    status: str = Field(
        description="Statut : applicable, à vérifier ou non déterminé"
    )


class LegalAnalysis(BaseModel):
    obligations: List[LegalObligation] = Field(
        description="Liste des obligations réglementaires identifiées"
    )

    missing_information: List[str] = Field(
        default_factory=list,
        description="Informations manquantes pour confirmer l'analyse"
    )

    general_observations: List[str] = Field(
        default_factory=list,
        description="Observations et limites de l'analyse"
    )
