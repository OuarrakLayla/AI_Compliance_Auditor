import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
import json
from pathlib import Path

from schemas.audit import (
    DescriptionSysteme,
    EtatAudit,
    Cartographie,
    DonneeTraitee,
    Flux,
)
from agents import verificateur_base_legale


# 1. Charger le scénario de test du projet
RACINE = Path(__file__).resolve().parent.parent

with open(RACINE / "cas" / "auto_evaluation.json", encoding="utf-8") as f:
    donnees_entree = json.load(f)

entree = DescriptionSysteme.model_validate(donnees_entree)


# 2. Simuler le résultat de l'Agent 1 (Cartographe)
cartographie = Cartographie(
    finalites=[
        "Auditer la conformité réglementaire des systèmes d'IA."
    ],
    donnees=[
        DonneeTraitee(
            nom="Nom de l'organisation et noms des contacts",
            categorie="identification",
            personnes_concernees="Utilisateurs et contacts",
            source="Description saisie par l'utilisateur",
            justification="La description peut contenir des noms.",
            statut_identification="confirmee",
        ),
        DonneeTraitee(
            nom="Adresses e-mail des contacts",
            categorie="contact",
            personnes_concernees="Contacts mentionnés",
            source="Description saisie par l'utilisateur",
            justification="La description peut contenir des adresses e-mail.",
            statut_identification="confirmee",
        ),
    ],
    flux=[
    Flux(
        origine="Application locale",
        destination="API Gemini",
        donnees=["Description saisie par l'utilisateur"],
        hors_ue=None,
        destination_pays="Non déterminé",
        statut_transfert="a_verifier",
        description=(
            "Envoi de la description à l'API Gemini. "
            "La localisation du traitement des données reste à vérifier."
        ),
    )
],
    destinataires=["API Gemini"],
    composants_ia=["Gemini"],
)


# 3. Construire l'état transmis à l'Agent 2
etat = EtatAudit(
    entree=entree,
    cartographie=cartographie,
    id_execution="TEST_AGENT_2",
)


# 4. Exécuter l'Agent 2
print("\n========== TEST AGENT 2 ==========\n")

resultat = verificateur_base_legale.executer(etat)
base_legale = resultat["base_legale"]

print("TEST EXECUTION : REUSSI")
print("\nNombre de sources récupérées :", len(base_legale.sources))

print("\n--- SOURCES JURIDIQUES ---")
for source in base_legale.sources:
    print(
        source.model_dump().get("document"),
        "|",
        source.model_dump().get("article"),
        "| page",
        source.model_dump().get("page"),
    )

print("\n--- RESULTAT DE L'AGENT 2 ---")
print(base_legale.model_dump_json(indent=2))

# 5. Vérifications automatiques
assert base_legale is not None, "Résultat Agent 2 absent"
assert len(base_legale.analyses) >= 1, "Aucune analyse juridique"
assert len(base_legale.sources) >= 1, "Aucune source réglementaire"

for source in base_legale.sources:
    assert source.document, "Source sans document"

    if source.document.lower().endswith(".pdf"):
        assert source.page is not None, (
            f"Source PDF sans numéro de page : {source.document}"
        )

print("\nTOUTES LES VERIFICATIONS AGENT 2 : OK")

print("\n========== FIN DU TEST ==========\n")
