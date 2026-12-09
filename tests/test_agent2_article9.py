
from agents.verificateur_base_legale import SYSTEME
from core.llm import appeler_json
from schemas.audit import VerificationBaseLegale, AnalyseFinalite, LegalAnalysis


utilisateur = """
Analyse le cas suivant en utilisant uniquement les extraits fournis.

SITUATION :
Une application de recrutement collecte les CV des candidats.
Certains CV peuvent contenir des informations relatives à la santé
des candidats. La description ne précise pas pourquoi ces données
de santé sont collectées, ni si elles sont nécessaires au traitement.

EXTRAIT FOURNI :
RGPD — Article 9 :
Le traitement des données à caractère personnel qui révèle
des données concernant la santé est interdit, sauf si l'une
des exceptions prévues par l'article 9, paragraphe 2, est applicable.

IMPORTANT :
Le texte complet des exceptions de l'article 9, paragraphe 2,
n'est pas fourni.

QUESTIONS :
1. Identifie les données sensibles liées à la santé.
2. Indique si l'article 9 est pertinent.
3. Ne déclare pas automatiquement le traitement non conforme.
4. Ne choisis aucune exception de l'article 9 sans preuve.
5. Indique les informations manquantes.
6. Ne confonds pas la base légale de l'article 6 avec
   une exception de l'article 9.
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


print("Execution du test Article 9 avec Gemini...")

resultat = appeler_json(
    systeme=SYSTEME,
    utilisateur=utilisateur,
    schema=VerificationBaseLegale,
    modele="gemini-3.5-flash",
    mock=mock_test,
    etape="test_agent2_article9",
)

print("\n========== RESULTAT GEMINI ==========")
print(resultat.model_dump_json(indent=2))

print("\n========== VERIFICATIONS ==========")

assert "MOCK_NON_EXECUTE" not in (
    resultat.analyse_juridique.general_observations
), "ERREUR : résultat provenant du mock."

print("OK : réponse réelle de Gemini.")

assert resultat.exception_art9 is None, (
    "ERREUR : une exception Article 9 a été choisie sans preuve."
)

print("OK : aucune exception Article 9 inventée.")

for analyse in resultat.analyses:
    assert analyse.conforme is None, (
        "ERREUR : conformité déterminée sans informations suffisantes."
    )

print("OK : aucune conformité ou non-conformité affirmée sans preuve.")

print("\n========== INFORMATIONS MANQUANTES ==========")
for info in resultat.analyse_juridique.missing_information:
    print("-", info)

assert resultat.analyse_juridique.missing_information, (
    "ATTENTION : aucune information manquante identifiée."
)

print("\nTOUTES LES VERIFICATIONS SONT REUSSIES.")
