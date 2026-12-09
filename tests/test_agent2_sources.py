
from agents.verificateur_base_legale import SYSTEME
from core.llm import appeler_json
from schemas.audit import VerificationBaseLegale
from schemas.legal_analysis import LegalAnalysis


utilisateur = """
Finalité : collecter directement les CV des candidats
dans une application de recrutement.
Les candidats fournissent eux-mêmes leurs données.

Analyse uniquement les obligations relatives à la transparence.

EXTRAIT 1 :
Document : RGPD_2016_679_FR.pdf
Page : 40
Article 13 :

Lorsque des données à caractère personnel sont collectées
auprès de la personne concernée, le responsable du traitement
lui fournit, au moment où les données sont obtenues :

a) l'identité et les coordonnées du responsable du traitement ;
b) les coordonnées du délégué à la protection des données,
le cas échéant ;
c) les finalités du traitement et la base juridique du traitement.

EXTRAIT 2 :
Document : CNIL_Checklist.pdf
Page : 3

Fiche 7 : assurer la transparence des traitements.
Informer les personnes concernées de manière claire et
aisément accessible de l'ensemble des informations prévues
aux articles 13 et 14 du RGPD.

QUESTION :

Identifie les obligations soutenues par ces extraits.
Distingue les obligations du RGPD des recommandations
pratiques de la CNIL.
N'ajoute aucune information absente des extraits.
"""

resultat = appeler_json(
    systeme=SYSTEME,
    utilisateur=utilisateur,
    schema=VerificationBaseLegale,
    modele="gemini-3.5-flash",
    mock=lambda: VerificationBaseLegale(
        analyse_juridique=LegalAnalysis(
            obligations=[],
            missing_information=["Informations complémentaires non fournies"]
        )
    ),
    etape="test_agent2_sources_reelles",
)

print(resultat.model_dump_json(indent=2))
