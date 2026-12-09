
from agents.verificateur_base_legale import SYSTEME
from core.llm import appeler_json
from schemas.audit import (
    VerificationBaseLegale,
    AnalyseFinalite,
    LegalAnalysis,
)

# Deux extraits réels issus du corpus documentaire
utilisateur = """
Analyse cette situation :

Une application collecte directement les CV des candidats
lors de leur inscription pour gérer les candidatures.

EXTRAIT 1 — RGPD, Article 13, page 40 :
Lorsque des données à caractère personnel relatives à une personne
concernée sont collectées auprès de cette personne, le responsable
du traitement lui fournit notamment son identité et ses coordonnées,
les finalités du traitement et la base juridique du traitement.

EXTRAIT 2 — CNIL, Checklist, Fiche 7, page 3 :
Veiller à informer les personnes concernées de manière claire
et aisément accessible de l'ensemble des informations prévues
aux articles 13 et 14 du RGPD.

QUESTIONS :
1. Identifie l'obligation juridique issue du RGPD.
2. Identifie séparément la recommandation pratique de la CNIL.
3. Ne présente pas la recommandation CNIL comme une obligation
   légale autonome.
4. N'invente aucune autre référence juridique.
5. Ne déduis pas que l'application respecte effectivement
   l'obligation sans preuve de sa mise en œuvre.
6. L'article 6 du RGPD n'étant pas fourni dans les extraits,
   ne détermine pas de base légale.
"""

# Réponse de secours identifiable si Gemini échoue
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

print("Execution du test Agent 2 : RGPD vs CNIL...")

resultat = appeler_json(
    systeme=SYSTEME,
    utilisateur=utilisateur,
    schema=VerificationBaseLegale,
    modele="gemini-3.5-flash",
    mock=mock_test,
    etape="test_agent2_distinction_cnil",
)

print("\n========== RESULTAT GEMINI ==========")
print(resultat.model_dump_json(indent=2))

print("\n========== VERIFICATIONS ==========")

assert "MOCK_NON_EXECUTE" not in (
    resultat.analyse_juridique.general_observations
), "ERREUR : le résultat provient du mock et non de Gemini."

obligations = resultat.analyse_juridique.obligations

# Vérifier la présence de l'obligation RGPD Article 13
rgpd_13 = [
    o for o in obligations
    if "13" in o.reference and "RGPD" in o.regulation.upper()
]

assert rgpd_13, "ERREUR : Article 13 du RGPD non identifié."

print("OK : Article 13 du RGPD identifié.")

# Vérifier le traitement de la recommandation CNIL
cnil = [
    o for o in obligations
    if "CNIL" in o.regulation.upper()
]

for o in cnil:
    texte = (
        o.obligation + " " + o.justification
    ).lower()

    marqueurs = [
        "recommandation",
        "guide pratique",
        "non contraignante",
        "conseil pratique",
    ]

    assert any(m in texte for m in marqueurs), (
        "ERREUR : la référence CNIL est présentée sans distinction "
        "claire entre recommandation et obligation légale."
    )

print("OK : les références CNIL sont identifiées comme recommandations.")

# Vérifier qu'aucune base légale n'est inventée
for analyse in resultat.analyses:
    assert analyse.base_legale is None, (
        "ERREUR : une base légale a été affirmée sans extrait de l'article 6."
    )

print("OK : aucune base légale non justifiée.")

# Vérifier que la conformité n'est pas affirmée sans preuve
for analyse in resultat.analyses:
    assert analyse.conforme is None, (
        "ERREUR : la conformité a été affirmée sans preuve."
    )

print("OK : aucune conformité déclarée sans preuve.")

print("\nTOUTES LES VERIFICATIONS SONT REUSSIES.")
