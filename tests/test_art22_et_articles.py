"""Art. 22 (constat vs point à confirmer), libellés du PDF et annexe « Articles cités ».

Ces tests n'appellent aucun LLM (objets simplifiés, mode simulé).
"""
from types import SimpleNamespace as NS  # noqa: E402

import config  # noqa: E402
from agents import redacteur_aipd as r4  # noqa: E402
from reports import pdf_report as pdf  # noqa: E402


class _Criteres:
    def __init__(self, **kw):
        self.d = {k: 0 for k in ("evaluation_notation", "decision_automatique_effet_juridique",
                                 "surveillance_systematique", "donnees_sensibles", "grande_echelle",
                                 "croisement_donnees", "personnes_vulnerables", "usage_innovant",
                                 "exclusion_droit_service")}
        self.d.update(kw)
        self.evaluation_notation = self.d["evaluation_notation"]

    def model_dump(self):
        return dict(self.d)


def _etat(supervision="non", decisions=True, niveau="haut_risque", flux=None, vuln=None, manquantes=None):
    cart = NS(decisions_automatisees=decisions, grande_echelle=True, personnes_vulnerables=vuln,
              supervision_humaine=NS(presente=supervision, description="Refus automatique sans intervention humaine."),
              informations_manquantes=manquantes or [], a_transferts_hors_ue=False,
              a_donnees_sensibles=False, flux=flux or [], donnees=[])
    risque = NS(type="acces_illegitime", niveau="modéré", gravite=3, vraisemblance=2, mesures=["Chiffrer"])
    ev = NS(proposition=NS(criteres_g29=_Criteres(evaluation_notation=1), risques=[risque]),
            niveau_ai_act=niveau, niveau_risque_global="modéré", calendrier_ai_act="",
            echeance_ai_act="2 décembre 2027", total_g29=1, aipd_obligatoire=True,
            corrections_code=[], informations_insuffisantes=[], sources_consultees=[])
    base = NS(analyses=[NS(finalite="Scoring", base_legale="contrat", conforme=True)],
              transferts_encadres=None, sources=[])
    return NS(cartographie=cart, evaluation=ev, base_legale=base, entree=NS(nom="X", organisation="Y"),
              aipd=None, critiques=[], id_execution="t1")


def _aipd():
    return NS(titre="AIPD — X", articles_cites=["art. 22 RGPD"], risques_residuels="",
              sections=[NS(titre="2. Principes fondamentaux", contenu="Le traitement repose sur l'art. 6 RGPD."),
                        NS(titre="6. Conclusion et validation", contenu="Dossier prêt pour validation.")])


def test_decision_sans_intervention_humaine_est_un_constat():
    etat = _etat(supervision="non")
    assert r4.decision_exclusivement_automatisee(etat)
    note = r4.note_art22(etat)
    assert note.startswith("Constat (art. 22 RGPD)")
    assert "point de vue" in note and "contester" in note


def test_supervision_inconnue_reste_a_confirmer():
    etat = _etat(supervision="inconnu")
    assert not r4.decision_exclusivement_automatisee(etat)
    assert r4.note_art22(etat).startswith("Point à confirmer (art. 22 RGPD)")


def test_supervision_inconnue_est_a_preciser_sans_supervision_decrite():
    etat = _etat(supervision="inconnu")
    note = r4.note_art22(etat)
    assert "la supervision humaine est à préciser" in note
    assert "la supervision humaine décrite" not in note.lower()
    assert "couverture de la supervision" not in note.lower()
    pts = " ; ".join(r4.points_a_traiter(etat))
    assert "supervision humaine à préciser" in pts
    assert "couverture de la supervision" not in pts.lower()
    aipd = _aipd()
    r4.finaliser(aipd, etat)
    s2 = aipd.sections[0].contenu
    assert "la supervision humaine est à préciser" in s2
    assert "la supervision humaine décrite" not in s2.lower()
    assert "couverture de la supervision" not in s2.lower()


def test_haut_risque_sans_controle_humain_signale_art14():
    pts = r4.points_a_traiter(_etat(supervision="non"))
    assert any("art. 14 AI Act" in p for p in pts)
    assert not any("art. 14 AI Act" in p for p in r4.points_a_traiter(_etat(supervision="inconnu")))


def test_finaliser_remplace_la_note_sans_doublon():
    etat = _etat(supervision="non")
    aipd = _aipd()
    r4.finaliser(aipd, etat)
    r4.finaliser(aipd, etat)                       # idempotent
    s2 = aipd.sections[0].contenu
    assert s2.count("Constat (art. 22 RGPD)") == 1
    assert "Point à confirmer" not in s2
    assert "Statut de l'analyse à la rédaction : non validée, sous réserve." in aipd.sections[1].contenu
    assert "prêt pour validation" not in aipd.sections[1].contenu.split("Statut de l'analyse à la rédaction")[0]


def test_supervision_presente_ajoute_questions_ciblees_sans_conclure():
    etat = _etat(supervision="oui", decisions=False)
    etat.entree = NS(
        nom="TriCV", organisation="Atlas",
        description=(
            "Application de tri automatique des CV pour le recrutement. Les candidats envoient leur CV. "
            "Le système classe les candidats par pertinence. Un recruteur valide chaque présélection avant "
            "tout contact avec les candidats."))
    etat.cartographie.supervision_humaine = NS(
        presente="oui",
        description="Un recruteur valide chaque présélection avant tout contact avec les candidats.")
    assert r4.art22_a_confirmer(etat)
    note = r4.note_art22(etat)
    assert note.startswith("Point à confirmer (art. 22 RGPD)")
    assert "candidats écartés ou mal classés" in note
    assert "modifier ou annuler le classement" in note
    assert "réelle capacité de décision" in note
    assert "pouvoir effectif" in note
    assert "informés" in note and "contester" in note
    assert "sans présumer des réponses" in note
    assert "Constat (art. 22 RGPD)" not in note
    aipd = _aipd()
    r4.finaliser(aipd, etat)
    s2 = aipd.sections[0].contenu
    assert s2.count("Point à confirmer (art. 22 RGPD)") == 1
    assert "candidats écartés ou mal classés" in s2
    assert "Statut de l'analyse à la rédaction : non validée, sous réserve." in aipd.sections[1].contenu


def test_la_note_ne_declenche_pas_les_controles_du_critique():
    note = r4.note_art22(_etat(supervision="non"))
    assert "à compléter" not in note and "[" not in note


def test_libelle_transferts():
    assert pdf.libelle_transferts(NS(a_transferts_hors_ue=True, flux=[])) == "Localisation hors UE établie : transfert à qualifier (art. 44 et suivants)"
    assert pdf.libelle_transferts(NS(a_transferts_hors_ue=False, flux=[NS(statut_transfert="a_verifier")])) == "À vérifier"
    assert pdf.libelle_transferts(NS(
        a_transferts_hors_ue=False,
        flux=[NS(statut_transfert="confirme", hors_ue=False, destination_pays="France")],
        composants_ia_detail=[NS(fournisseur="Interne", pays_hebergement="France")],
    )) == "Non"


def test_libelle_transferts_non_determine_si_localisation_ou_fournisseur_inconnu():
    assert pdf.libelle_transferts(NS(
        a_transferts_hors_ue=False,
        flux=[NS(statut_transfert="confirme", hors_ue=None, destination_pays="Non précisée")],
        composants_ia_detail=[],
    )) == "Non déterminé"
    assert pdf.libelle_transferts(NS(
        a_transferts_hors_ue=False,
        flux=[NS(statut_transfert="confirme", hors_ue=False, destination_pays="France")],
        composants_ia_detail=[NS(fournisseur="Non précisée", pays_hebergement="France")],
    )) == "Non déterminé"
    assert pdf.libelle_transferts(NS(
        a_transferts_hors_ue=False,
        flux=[],
        composants_ia_detail=[NS(fournisseur="OpenAI", pays_hebergement="Non précisée")],
    )) == "Non déterminé"
    assert pdf.libelle_transferts(NS(
        a_transferts_hors_ue=False,
        flux=[],
        composants_ia_detail=[],
        stockage=[NS(pays="Non précisée")],
    )) == "Non déterminé"


def test_libelle_critere_non_etabli():
    c = NS(personnes_vulnerables=None, grande_echelle=False, decisions_automatisees=True)
    assert pdf.libelle_critere("personnes_vulnerables", 0, c) == "Non établi"
    assert pdf.libelle_critere("grande_echelle", 0, c) == "Non"
    assert pdf.libelle_critere("grande_echelle", 1, c) == "Oui"
    assert pdf.libelle_critere("usage_innovant", 0, c) == "Non"


def test_annexe_articles_cites_distingue_consulte_et_numero_seul():
    etat = _etat()
    etat.aipd = NS(titre="t", risques_residuels="", articles_cites=["art. 22 RGPD"],
                   sections=[NS(titre="2.", contenu="Selon l'art. 6 RGPD et l'art. 44 RGPD, voir aussi l'art. 112 RGPD.")])
    etat.base_legale.sources = [NS(source="RGPD", article="Art. 6", titre="Licéité", document="r.pdf", page=36)]
    lignes = pdf.lignes_articles_cites(etat)
    assert "• art. 6 RGPD — extrait consulté par le système" in lignes
    assert any(l.startswith("• art. 44 RGPD") and "texte non consulté" in l for l in lignes)
    assert any(l.startswith("• art. 22 RGPD") and "texte non consulté" in l for l in lignes)
    assert any("art. 112 RGPD" in l and "NON RECONNU" in l for l in lignes)


def test_generer_pdf_avec_les_nouvelles_sections(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DOSSIER_RAPPORTS", tmp_path)
    etat = _etat(supervision="non", flux=[NS(statut_transfert="a_verifier")])
    etat.aipd = _aipd()
    r4.finaliser(etat.aipd, etat)
    etat.aipd.sections.append(NS(titre="4. Conformité AI Act", contenu="Voir art. 14 AI Act."))
    chemin = pdf.generer_pdf(etat, "Sanae", "test")
    assert chemin.exists() and chemin.stat().st_size > 1500


def test_pdf_apres_validation_statut_section6_sans_contradiction(tmp_path, monkeypatch):
    from pypdf import PdfReader

    monkeypatch.setattr(config, "DOSSIER_RAPPORTS", tmp_path)
    etat = _etat(supervision="non")
    etat.aipd = _aipd()
    r4.finaliser(etat.aipd, etat)
    chemin = pdf.generer_pdf(etat, "DPO Test", "Validé après revue.", chemin_cible=tmp_path / "valide.pdf")
    texte = " ".join(" ".join(p.extract_text() or "" for p in PdfReader(str(chemin)).pages).split())
    assert "Validé par : DPO Test" in texte
    assert "Statut de l'analyse à la rédaction : non validée, sous réserve." in texte
    assert "Statut du dossier" not in texte
    assert "non validé — analyse sous réserve" not in texte
    assert "non validée — analyse sous réserve" not in texte