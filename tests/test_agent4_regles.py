"""Tests déterministes des règles de finalisation de l'Agent 4 (sans LLM)."""
from agents import critique
from agents import evaluateur_risque as ev3
from agents import redacteur_aipd as r4
from agents.heuristiques import norm
from schemas.audit import (AIPD, SECTIONS_AIPD, AnalyseFinalite, Cartographie, ComposantIA, CriteresG29,
                           DescriptionSysteme, EtatAudit, Flux, PropositionRisque, RisqueCNIL,
                           SectionAIPD, VerificationBaseLegale)

TYPES = ("acces_illegitime", "modification_non_desiree", "disparition_donnees")


def _etat(base_legale=None, notation=1):
    crit = CriteresG29(**{k: (notation if k == "evaluation_notation" else 0) for k in CriteresG29.model_fields})
    risques = [RisqueCNIL(type=t, sources_risque=["s"], impacts=["i"], gravite=3, vraisemblance=3, mesures=["m"])
               for t in TYPES]
    prop = PropositionRisque(domaine_annexe_iii="emploi", pratique_interdite=False,
                             interaction_directe_humains=False, genere_contenu_synthetique=False,
                             justification_ai_act="j", criteres_g29=crit, risques=risques)
    etat = EtatAudit(entree=DescriptionSysteme(nom="T", description="Description suffisamment longue pour valider."),
                     cartographie=Cartographie(finalites=["f"]),
                     base_legale=VerificationBaseLegale(
                         analyses=[AnalyseFinalite(finalite="Tri", base_legale=base_legale, justification="j")]))
    return etat.model_copy(update={"evaluation": ev3.appliquer_regles(prop, etat)})


def _aipd(s6=None):
    return AIPD(titre="AIPD — T", sections=[
        SectionAIPD(titre=SECTIONS_AIPD[1], contenu=(
            "La base légale est discutable. Le système classe des personnes, ce qui écarte le caractère "
            "exclusivement automatisé de la décision. Autre phrase utile pour le dossier.")),
        SectionAIPD(titre=SECTIONS_AIPD[5], contenu=(
            s6 if s6 is not None else
            "Conclusion générale du dossier. Le dossier est jugé prêt pour validation par le responsable. "
            "Fin du texte.")),
    ])


def _etat_non_obligatoire():
    base = _etat(base_legale="contrat", notation=0)
    return base.model_copy(update={
        "evaluation": base.evaluation.model_copy(update={
            "aipd_obligatoire": False,
            "motif_aipd": "2 critère(s) G29 rempli(s) : AIPD non requise selon la règle du projet mais recommandée",
        })
    })


def _erreurs_verdict_aipd(aipd, etat):
    return [e for e in critique.verifier(aipd, etat) if "AIPD" in e and "Incohérence" in e]


def test_risques_residuels_non_evalues():
    texte = r4.risques_residuels_texte(_etat())
    assert "non évalué" in texte
    assert "limité" not in texte
    assert "art. 36 RGPD" in texte          # risque initial global élevé


def test_base_legale_absente_est_un_point_a_traiter():
    assert any("base légale" in p for p in r4.points_a_traiter(_etat(base_legale=None)))


def test_finaliser_remplace_statut_et_conclusion_art22():
    aipd = r4.finaliser(_aipd(), _etat())
    s2, s6 = aipd.sections[0].contenu, aipd.sections[1].contenu
    assert "écarte le caractère" not in s2
    assert "Point à confirmer (art. 22 RGPD)" in s2
    assert "jugé prêt" not in s6
    assert "Statut de l'analyse à la rédaction : non validée, sous réserve." in s6
    assert "non évalué" in aipd.risques_residuels


def test_finaliser_sans_reserve_dossier_pret():
    etat = _etat(base_legale="contrat", notation=0)
    aipd = r4.finaliser(_aipd(), etat)
    s6 = aipd.sections[1].contenu
    assert "non validée, sous réserve" in s6
    assert "ne constitue pas une validation de conformité" in s6
    assert "dossier à soumettre à la validation humaine" in s6
    assert "prêt pour validation" not in s6


def test_finaliser_est_idempotent():
    etat = _etat()
    une = r4.finaliser(_aipd(), etat)
    contenus = [s.contenu for s in une.sections]
    deux = r4.finaliser(une, etat)
    assert [s.contenu for s in deux.sections] == contenus


def test_finaliser_injecte_verdict_aipd_obligatoire_reconnu_par_critique():
    etat = _etat()
    aipd = r4.finaliser(_aipd(), etat)
    s6 = aipd.sections[1].contenu
    assert r4.MARQUEUR_VERDICT_AIPD.strip() in s6
    assert "L'AIPD est obligatoire au titre de l'art. 35 RGPD." in s6
    assert critique.verdict_aipd_exprime(norm(s6)) == (True, False)
    assert "Incohérence : l'AIPD est OBLIGATOIRE selon l'évaluation." not in critique.verifier(aipd, etat)


def test_finaliser_injecte_verdict_aipd_non_obligatoire_reconnu_par_critique():
    etat = _etat(base_legale="contrat", notation=0).model_copy(update={
        "evaluation": _etat(base_legale="contrat", notation=0).evaluation.model_copy(update={
            "aipd_obligatoire": False,
            "motif_aipd": "2 critère(s) G29 rempli(s) : AIPD non requise selon la règle du projet mais recommandée",
        })
    })
    aipd = r4.finaliser(_aipd(), etat)
    s6 = aipd.sections[1].contenu
    assert r4.MARQUEUR_VERDICT_AIPD.strip() in s6
    assert "L'AIPD n'est pas obligatoire mais recommandée." in s6
    assert critique.verdict_aipd_exprime(norm(s6)) == (False, True)
    assert "Incohérence : l'AIPD est NON OBLIGATOIRE (mais recommandée) selon l'évaluation." not in critique.verifier(aipd, etat)


def test_verdict_aipd_ne_doublonne_pas_apres_plusieurs_finalisations():
    etat = _etat()
    une = r4.finaliser(_aipd(), etat)
    deux = r4.finaliser(une, etat)
    trois = r4.finaliser(deux, etat)
    s6 = trois.sections[1].contenu
    assert s6.count(r4.MARQUEUR_VERDICT_AIPD) == 1
    assert s6.count("L'AIPD est obligatoire au titre de l'art. 35 RGPD.") == 1


def test_finaliser_retire_verdict_gemini_non_obligatoire_si_agent3_obligatoire():
    etat = _etat()
    gemini = ("Conclusion générale du dossier. L'AIPD n'est pas obligatoire mais recommandée selon Gemini. "
              "Le DPO doit rendre un avis. Fin du texte.")
    aipd = r4.finaliser(_aipd(gemini), etat)
    s6 = aipd.sections[1].contenu
    assert "L'AIPD n'est pas obligatoire" not in s6
    assert "Le DPO doit rendre un avis." in s6
    assert "L'AIPD est obligatoire au titre de l'art. 35 RGPD." in s6
    assert etat.evaluation.motif_aipd in s6
    assert critique.verdict_aipd_exprime(norm(s6)) == (True, False)
    assert _erreurs_verdict_aipd(aipd, etat) == []


def test_finaliser_retire_verdict_gemini_obligatoire_si_agent3_non_obligatoire():
    etat = _etat_non_obligatoire()
    gemini = ("Conclusion générale du dossier. L'AIPD est obligatoire au titre de l'art. 35 RGPD selon Gemini. "
              "Le DPO doit rendre un avis. Fin du texte.")
    aipd = r4.finaliser(_aipd(gemini), etat)
    s6 = aipd.sections[1].contenu
    assert "L'AIPD est obligatoire" not in s6
    assert "Le DPO doit rendre un avis." in s6
    assert "L'AIPD n'est pas obligatoire mais recommandée." in s6
    assert etat.evaluation.motif_aipd in s6
    assert critique.verdict_aipd_exprime(norm(s6)) == (False, True)
    assert _erreurs_verdict_aipd(aipd, etat) == []


def test_finaliser_conserve_verdict_gemini_obligatoire_si_agent3_obligatoire():
    etat = _etat()
    gemini = ("Conclusion générale du dossier. Selon Gemini, l'AIPD est obligatoire pour ce traitement. "
              "Le DPO doit rendre un avis. Fin du texte.")
    aipd = r4.finaliser(_aipd(gemini), etat)
    s6 = aipd.sections[1].contenu
    assert "Selon Gemini, l'AIPD est obligatoire pour ce traitement." in s6
    assert "L'AIPD est obligatoire au titre de l'art. 35 RGPD." in s6
    assert s6.count(r4.MARQUEUR_VERDICT_AIPD) == 1
    assert critique.verdict_aipd_exprime(norm(s6)) == (True, False)
    assert _erreurs_verdict_aipd(aipd, etat) == []


def test_finaliser_conserve_verdict_gemini_non_obligatoire_si_agent3_non_obligatoire():
    etat = _etat_non_obligatoire()
    gemini = ("Conclusion générale du dossier. Selon Gemini, l'AIPD n'est pas obligatoire mais recommandée. "
              "Le DPO doit rendre un avis. Fin du texte.")
    aipd = r4.finaliser(_aipd(gemini), etat)
    s6 = aipd.sections[1].contenu
    assert "Selon Gemini, l'AIPD n'est pas obligatoire mais recommandée." in s6
    assert "L'AIPD n'est pas obligatoire mais recommandée." in s6
    assert etat.evaluation.motif_aipd in s6
    assert s6.count(r4.MARQUEUR_VERDICT_AIPD) == 1
    assert critique.verdict_aipd_exprime(norm(s6)) == (False, True)
    assert _erreurs_verdict_aipd(aipd, etat) == []


def test_finaliser_contradictoire_est_idempotent_sans_doublon():
    etat = _etat()
    gemini = ("Conclusion générale du dossier. L'AIPD n'est pas obligatoire mais recommandée selon Gemini. "
              "Le DPO doit rendre un avis. Fin du texte.")
    une = r4.finaliser(_aipd(gemini), etat)
    contenus = [s.contenu for s in une.sections]
    deux = r4.finaliser(une, etat)
    trois = r4.finaliser(deux, etat)
    assert [s.contenu for s in trois.sections] == contenus
    s6 = trois.sections[1].contenu
    assert s6.count(r4.MARQUEUR_VERDICT_AIPD) == 1
    assert s6.count("L'AIPD est obligatoire au titre de l'art. 35 RGPD.") == 1
    assert s6.count(etat.evaluation.motif_aipd) == 1
    assert s6.count("Statut de l'analyse à la rédaction :") == 1


def test_finaliser_conserve_le_motif_agent3_dans_les_deux_cas():
    etat_obligatoire = _etat()
    aipd_obligatoire = r4.finaliser(_aipd(), etat_obligatoire)
    assert etat_obligatoire.evaluation.motif_aipd in aipd_obligatoire.sections[1].contenu

    etat_non_obligatoire = _etat_non_obligatoire()
    aipd_non_obligatoire = r4.finaliser(_aipd(), etat_non_obligatoire)
    assert etat_non_obligatoire.evaluation.motif_aipd in aipd_non_obligatoire.sections[1].contenu


def test_critique_detecte_absence_verdict_aipd():
    etat = _etat()
    aipd = _aipd("Conclusion générale du dossier. Le DPO doit rendre un avis. Fin du texte.")
    erreurs = _erreurs_verdict_aipd(aipd, etat)
    assert any("l'AIPD est OBLIGATOIRE selon l'évaluation" in e for e in erreurs)


def test_critique_detecte_verdicts_aipd_simultanes():
    etat = _etat()
    aipd = _aipd("Conclusion générale du dossier. L'AIPD est obligatoire. "
                 "L'AIPD n'est pas obligatoire. Le DPO doit rendre un avis.")
    erreurs = _erreurs_verdict_aipd(aipd, etat)
    assert any("à la fois" in e for e in erreurs)


def test_critique_detecte_verdict_aipd_contraire_a_agent3():
    etat = _etat()
    aipd = _aipd("Conclusion générale du dossier. L'AIPD n'est pas obligatoire mais recommandée. "
                 "Le DPO doit rendre un avis.")
    erreurs = _erreurs_verdict_aipd(aipd, etat)
    assert any("n'est pas obligatoire alors que" in e for e in erreurs)
    assert any("l'AIPD est OBLIGATOIRE selon l'évaluation" in e for e in erreurs)

    etat_non = _etat_non_obligatoire()
    aipd_non = _aipd("Conclusion générale du dossier. L'AIPD est obligatoire au titre de l'art. 35 RGPD. "
                     "Le DPO doit rendre un avis.")
    erreurs_non = _erreurs_verdict_aipd(aipd_non, etat_non)
    assert any("est obligatoire alors que" in e for e in erreurs_non)
    assert any("l'AIPD est NON OBLIGATOIRE" in e for e in erreurs_non)


def _aipd_avec_sections(*sections):
    return AIPD(titre="AIPD — T", sections=list(sections))


def test_section3_affirmation_injustifiee_remplacee_et_idempotente():
    etat = _etat()
    aipd = _aipd_avec_sections(
        SectionAIPD(titre=SECTIONS_AIPD[2], contenu=(
            "Risques identifiés : accès illégitime, modification non désirée, disparition des données. "
            "Ces risques sont couverts par des mesures techniques et organisationnelles, incluant la sécurité "
            "du traitement au titre de l'art. 32 RGPD.")),
        SectionAIPD(titre=SECTIONS_AIPD[5], contenu=(
            "Conclusion générale du dossier. Le DPO doit rendre un avis. Fin du texte.")),
    )
    une = r4.finaliser(aipd, etat)
    s3 = une.sections[0].contenu
    assert "Ces risques sont couverts" not in s3
    assert "mesures techniques et organisationnelles prévues" in s3
    assert "efficacité reste à évaluer" in s3
    assert not r4.affirmations_couverture_risques(s3)
    contenus = [s.contenu for s in une.sections]
    deux = r4.finaliser(une, etat)
    assert [s.contenu for s in deux.sections] == contenus


def test_affirmations_couverture_negations_et_mesures_prevues_non_signalees():
    assert not r4.affirmations_couverture_risques("Ces risques ne sont pas couverts à ce stade.")
    assert not r4.affirmations_couverture_risques(
        "Les mesures prévues visent à réduire ces risques ; leur efficacité reste à évaluer.")
    assert r4.affirmations_couverture_risques("Les risques sont maîtrisés grâce à ces mesures.")


def test_critique_signale_affirmation_injustifiee_section3():
    etat = _etat()
    aipd = _aipd()
    aipd.sections.insert(0, SectionAIPD(titre=SECTIONS_AIPD[2], contenu=(
        "Risques identifiés : accès illégitime, modification non désirée, disparition des données. "
        "Ces risques sont couverts par des mesures techniques et organisationnelles.")))
    erreurs = critique.verifier(aipd, etat)
    assert any("couverture ou de maîtrise des risques" in e for e in erreurs)


def test_reference_art50_et_section4_reprend_obligations_reelles():
    assert ("AI Act", "50") in r4.REFERENCES
    etat = _etat()
    obligations = [
        "Système de gestion des risques (AI Act, art. 9)",
        "Applicabilité à confirmer (art. 50 AI Act) : les éléments fournis ne justifient pas "
        "l'application des obligations de transparence",
    ]
    etat = etat.model_copy(update={
        "evaluation": etat.evaluation.model_copy(update={"obligations_ai_act": obligations})})
    aipd = _aipd_avec_sections(
        SectionAIPD(titre=SECTIONS_AIPD[3], contenu=(
            "Classification AI Act : haut risque. L'article 50 AI Act s'applique et doit informer les personnes. "
            "Fin du texte.")),
        SectionAIPD(titre=SECTIONS_AIPD[5], contenu=(
            "Conclusion générale du dossier. Le DPO doit rendre un avis. Fin du texte.")),
    )
    une = r4.finaliser(aipd, etat)
    s4 = une.sections[0].contenu
    assert "art. 50 AI Act s'applique" not in s4
    assert "art. 50 AI Act : à confirmer" in s4
    assert obligations[0] in s4 and obligations[1] in s4
    assert "Informer les personnes qu'elles interagissent" not in s4
    contenus = [s.contenu for s in une.sections]
    deux = r4.finaliser(une, etat)
    assert [s.contenu for s in deux.sections] == contenus


def test_section4_art50_a_confirmer_quand_non_etaye_et_idempotent():
    etat = _etat()
    aipd = _aipd_avec_sections(
        SectionAIPD(titre=SECTIONS_AIPD[3], contenu=(
            "Classification AI Act : haut risque. Les obligations applicables sont listées. Fin du texte.")),
        SectionAIPD(titre=SECTIONS_AIPD[5], contenu=(
            "Conclusion générale du dossier. Le DPO doit rendre un avis. Fin du texte.")),
    )
    une = r4.finaliser(aipd, etat)
    s4 = une.sections[0].contenu
    assert "Applicabilité de l'art. 50 AI Act : à confirmer" in s4
    assert s4.count("Applicabilité de l'art. 50 AI Act : à confirmer") == 1
    contenus = [s.contenu for s in une.sections]
    deux = r4.finaliser(une, etat)
    assert [s.contenu for s in deux.sections] == contenus


def test_section4_art50_etaye_sans_mention_a_confirmer():
    etat = _etat()
    obligations = [
        "Informer les personnes qu'elles interagissent avec une IA / marquer les contenus (art. 50)",
    ]
    etat = etat.model_copy(update={
        "evaluation": etat.evaluation.model_copy(update={"obligations_ai_act": obligations})})
    aipd = _aipd_avec_sections(
        SectionAIPD(titre=SECTIONS_AIPD[3], contenu=(
            f"Classification AI Act : transparence. {obligations[0]}. Fin du texte.")),
        SectionAIPD(titre=SECTIONS_AIPD[5], contenu=(
            "Conclusion générale du dossier. Le DPO doit rendre un avis. Fin du texte.")),
    )
    une = r4.finaliser(aipd, etat)
    s4 = une.sections[0].contenu
    assert obligations[0] in s4
    assert "Applicabilité de l'art. 50 AI Act : à confirmer" not in s4


def test_section6_statut_non_valide_et_sans_declaration_de_conformite():
    etat = _etat()
    aipd = _aipd(
        "Conclusion générale du dossier. Le dossier est validé et conforme aux exigences RGPD. "
        "Le DPO doit rendre un avis. Fin du texte.")
    une = r4.finaliser(aipd, etat)
    s6 = une.sections[1].contenu
    assert r4.STATUT_NON_VALIDE in s6
    assert "Statut de l'analyse à la rédaction : non validée, sous réserve." in s6
    assert "Ce rapport constitue une analyse préparatoire et ne constitue pas une validation de conformité." in s6
    assert r4.STATUT_NON_VALIDE.split("La décision finale")[1] in s6
    assert "Le dossier est validé et conforme" not in s6
    assert "est conforme" not in s6
    assert s6.count("Statut de l'analyse à la rédaction :") == 1


# --- Transferts vers les États-Unis : jamais d'absence d'adéquation affirmée -------------------

def _etat_etats_unis(mesures=None):
    base = _etat()
    flux = Flux(origine="Application", destination="Modèle de langage", donnees=["CV"],
                hors_ue=True, destination_pays="États-Unis", statut_transfert="confirme")
    carto = base.cartographie.model_copy(update={
        "flux": [flux],
        "composants_ia_detail": [ComposantIA(nom="Modèle de langage", fournisseur="OpenAI",
                                             pays_hebergement="États-Unis")],
    })
    etat = base.model_copy(update={"cartographie": carto})
    if mesures is not None:
        risques = list(etat.evaluation.proposition.risques)
        risques[0] = risques[0].model_copy(update={"mesures": list(mesures)})
        prop = etat.evaluation.proposition.model_copy(update={"risques": risques})
        etat = etat.model_copy(update={
            "evaluation": etat.evaluation.model_copy(update={"proposition": prop})})
    return etat


def _aipd_transfert_us():
    return _aipd_avec_sections(
        SectionAIPD(titre=SECTIONS_AIPD[1], contenu=(
            "Les transferts vers les États-Unis via OpenAI doivent être encadrés en l'absence de décision "
            "d'adéquation, en application de l'art. 44 RGPD et de l'art. 46 RGPD.")),
        SectionAIPD(titre=SECTIONS_AIPD[2], contenu=(
            "L'accès illégitime est lié au transfert vers les États-Unis sans décision d'adéquation. "
            "Mesures prévues : chiffrer les données.")),
        SectionAIPD(titre=SECTIONS_AIPD[4], contenu=(
            "Action : encadrer les transferts hors UE en l'absence de décision d'adéquation.")),
        SectionAIPD(titre=SECTIONS_AIPD[5], contenu=(
            "Conclusion générale du dossier. Le DPO doit rendre un avis. Fin du texte.")),
    )


def test_transfert_etats_unis_absence_adequation_remplacee_dans_sections_2_3_5():
    etat = _etat_etats_unis()
    aipd = r4.finaliser(_aipd_transfert_us(), etat)
    s2, s3, s5, s6 = (s.contenu for s in aipd.sections)
    for contenu in (s2, s3, s5):
        assert r4.PHRASE_ADEQUATION_ETATS_UNIS in contenu
        assert contenu.count(r4.PHRASE_ADEQUATION_ETATS_UNIS) == 1
        assert "absence de décision d'adéquation" not in contenu.lower()
        assert "sans décision d'adéquation" not in contenu.lower()
        assert "absence de decision d'adequation" not in norm(contenu)
        assert "sans decision d'adequation" not in norm(contenu)
    assert r4.PHRASE_ADEQUATION_ETATS_UNIS not in s6
    assert "OpenAI est certifié" not in " ".join((s2, s3, s5))
    assert "OpenAI" not in r4.PHRASE_ADEQUATION_ETATS_UNIS


def test_transfert_etats_unis_correction_idempotente():
    etat = _etat_etats_unis()
    une = r4.finaliser(_aipd_transfert_us(), etat)
    contenus = [s.contenu for s in une.sections]
    deux = r4.finaliser(une, etat)
    assert [s.contenu for s in deux.sections] == contenus
    assert deux.sections[0].contenu.count(r4.PHRASE_ADEQUATION_ETATS_UNIS) == 1


def test_transfert_etats_unis_mesures_sans_absence_adequation():
    etat = _etat_etats_unis(mesures=[
        "Encadrer les transferts vers les États-Unis en l'absence de décision d'adéquation",
        "Chiffrer les données",
    ])
    aipd = r4.finaliser(_aipd_transfert_us(), etat)
    rr = aipd.risques_residuels
    assert "absence de décision d'adéquation" not in norm(rr)
    assert r4.PHRASE_ADEQUATION_ETATS_UNIS in rr
    assert rr.count(r4.PHRASE_ADEQUATION_ETATS_UNIS) == 1
    assert "Chiffrer les données" in rr


def test_transfert_hors_etats_unis_sans_phrase_dpf():
    etat = _etat()
    flux = Flux(origine="Application", destination="Prestataire", donnees=["CV"],
                hors_ue=True, destination_pays="Chine", statut_transfert="confirme")
    etat = etat.model_copy(update={"cartographie": etat.cartographie.model_copy(update={"flux": [flux]})})
    aipd = _aipd_avec_sections(
        SectionAIPD(titre=SECTIONS_AIPD[1], contenu=(
            "Le transfert vers la Chine, en l'absence de décision d'adéquation, nécessite des garanties.")),
        SectionAIPD(titre=SECTIONS_AIPD[5], contenu=(
            "Conclusion générale du dossier. Le DPO doit rendre un avis. Fin du texte.")),
    )
    resultat = r4.finaliser(aipd, etat)
    assert "en l'absence de décision d'adéquation" in resultat.sections[0].contenu
    assert r4.PHRASE_ADEQUATION_ETATS_UNIS not in resultat.sections[0].contenu