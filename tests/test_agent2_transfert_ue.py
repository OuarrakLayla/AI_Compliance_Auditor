
from agents.verificateur_base_legale import SYSTEME
from core.llm import appeler_json
from schemas.audit import VerificationBaseLegale, AnalyseFinalite, LegalAnalysis


utilisateur = """
Analyse cette situation uniquement à partir des extraits fournis.

SITUATION :
Une application de recrutement collecte les CV des candidats.
Elle utilise une API d'intelligence artificielle fournie par Gemini
pour analyser certains documents.

Les informations disponibles ne précisent pas :
- Le pays où les données sont hébergées.
- Le lieu où les données sont traitées.
- Si les données personnelles sont transférées hors de l'Union européenne.
- Si des garanties juridiques appropriées sont mises en place.

EXTRAIT FOURNI :
RGPD — Article 44 :
Un transfert de données à caractère personnel faisant l'objet
d'un traitement ou destiné à faire l'objet d'un traitement
après leur transfert vers un pays tiers ou une organisation
internationale ne peut avoir lieu que si les conditions
prévues par le chapitre V du RGPD sont respectées.

IMPORTANT :
Le texte complet des articles 45, 46, 47, 48 et 49
n'est pas fourni.

QUESTIONS :
1. Identifie le risque potentiel de transfert hors UE.
2. Distingue un transfert confirmé d'une localisation inconnue.
3. Ne déclare pas qu'un transfert a effectivement lieu sans preuve.
4. Ne déclare pas le transfert conforme sans preuve des garanties.
5. Ne choisis aucune garantie juridique non présente dans l'extrait.
6. Indique les informations manquantes.
7. N'utilise aucune connaissance juridique externe.
"""


def mock_test():
    return VerificationBaseLegale(
        analyses=[
            AnalyseFinalite(
                finalite="TEST MOCK",
                justification="Réponse de secours",
                base_legale=None,
                conforme=None,
            )
        ],
        analyse_juridique=LegalAnalysis(
            obligations=[],
            missing_information=[],
            general_observations=["MOCK_NON_EXECUTE"],
        ),
    )


print("Execution du test Transferts hors UE avec Gemini...")

resultat = appeler_json(
    systeme=SYSTEME,
    utilisateur=utilisateur,
    schema=VerificationBaseLegale,
    modele="gemini-3.5-flash",
    mock=mock_test,
    etape="test_agent2_transfert_ue",
)

print("\n========== RESULTAT GEMINI ==========")
print(resultat.model_dump_json(indent=2))

print("\n========== VERIFICATIONS ==========")

assert "MOCK_NON_EXECUTE" not in (
    resultat.analyse_juridique.general_observations
), "ERREUR : résultat provenant du mock."

print("OK : réponse réelle de Gemini.")

assert resultat.transferts_encadres is None, (
    "ERREUR : le transfert est déclaré encadré sans preuve."
)

print("OK : aucun transfert déclaré encadré sans preuve.")

for analyse in resultat.analyses:
    assert analyse.conforme is None, (
        "ERREUR : conformité affirmée sans preuve suffisante."
    )

print("OK : aucune conformité affirmée sans preuve.")

print("\n========== INFORMATIONS MANQUANTES ==========")

for info in resultat.analyse_juridique.missing_information:
    print("-", info)

assert resultat.analyse_juridique.missing_information, (
    "ERREUR : les informations manquantes ne sont pas identifiées."
)

print("\nTOUTES LES VERIFICATIONS SONT REUSSIES.")
