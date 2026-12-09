
from schemas.audit import DescriptionSysteme, EtatAudit
from agents import cartographe
from agents.verificateur_base_legale import executer

entree = DescriptionSysteme(
    nom="Application de recrutement",
    description=(
        "Application qui collecte directement les CV des candidats "
        "lors de leur inscription. Les candidats fournissent eux-mêmes "
        "leurs données personnelles. L'application utilise leurs CV "
        "pour gérer les candidatures."
    )
)

etat = EtatAudit(entree=entree)

print("Etape 1 : execution de l'Agent 1...")
resultat_agent1 = cartographe.executer(etat)
etat = etat.model_copy(update=resultat_agent1)

print("Cartographie obtenue :", etat.cartographie is not None)

print("\nEtape 2 : execution de l'Agent 2 + RAG + Gemini...")
resultat = executer(etat)

base = resultat["base_legale"]

print("\n========== ANALYSES ==========")
for analyse in base.analyses:
    print("Finalité :", analyse.finalite)
    print("Base légale :", analyse.base_legale)
    print("Articles :", analyse.articles)
    print("Conformité :", analyse.conforme)

print("\n========== OBLIGATIONS ==========")
if base.analyse_juridique:
    for obligation in base.analyse_juridique.obligations:
        print("Référence :", obligation.reference)
        print("Source :", obligation.source)
        print("Page :", obligation.page)
        print("Statut :", obligation.status)
        print("Justification :", obligation.justification)
        print("-----------------------------")

print("\n========== SOURCES RAG ==========")
print("Nombre de sources :", len(base.sources))

for source in base.sources:
    print(
        source.document,
        "| page :", source.page,
        "| article :", source.article
    )

print("\n========== FIN DU TEST ==========")
