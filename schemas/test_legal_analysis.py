from legal_analysis import LegalObligation, LegalAnalysis


obligation = LegalObligation(
    regulation="RGPD",
    reference="Article 13",
    obligation="Informer les personnes concernées sur le traitement de leurs données.",
    justification="Le système analyse des CV contenant des données personnelles.",
    source="RGPD_2016_679_FR.pdf",
    page=40,
    status="à vérifier"
)

analyse = LegalAnalysis(
    obligations=[obligation],
    missing_information=["Durée de conservation des CV"],
    general_observations=["Analyse préliminaire, à valider par un expert juridique."]
)

print("Test réussi !")
print(analyse.model_dump_json(indent=4))