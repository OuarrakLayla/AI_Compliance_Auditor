"""Filet de sécurité de l'Agent 3 : pratique interdite évidente (notation sociale).

Lancement : python -m pytest -q tests/test_pratique_interdite.py
"""
import json
import pytest
import config  # noqa: E402

from agents.evaluateur_risque import appliquer_regles, pratique_interdite_evidente  # noqa: E402
from schemas.audit import (AnalysePratiqueInterdite, Cartographie, ConditionsDeployeur1A,  # noqa: E402
                           ConditionsFournisseur1A, ConditionsPratiqueBA, ConditionsPratiqueBB,
                           CriteresG29, DescriptionSysteme, DonneeTraitee, EtatAudit,
                           PropositionRisque, RisqueCNIL)


def _etat(description):
    carto = Cartographie(finalites=["Test"], donnees=[DonneeTraitee(
        nom="email", categorie="contact", personnes_concernees="clients", source="saisie")])
    return EtatAudit(entree=DescriptionSysteme(nom="S", description=description), cartographie=carto)


def _prop(interdit=False):
    risques = [RisqueCNIL(type=t, sources_risque=["x"], impacts=["y"], gravite=2, vraisemblance=2, mesures=["m"])
               for t in ("acces_illegitime", "modification_non_desiree", "disparition_donnees")]
    return PropositionRisque(domaine_annexe_iii="aucun", pratique_interdite=interdit,
                             interaction_directe_humains=False, genere_contenu_synthetique=False,
                             justification_ai_act="j",
                             criteres_g29=CriteresG29(**{k: 0 for k in CriteresG29.model_fields}), risques=risques)


def test_notation_sociale_forcee_par_le_code():
    """Si le LLM rate la notation sociale, le code la retient (niveau « interdit »)."""
    etat = _etat("Système de notation sociale des habitants combinant plusieurs sources de données.")
    ev = appliquer_regles(_prop(interdit=False), etat)
    assert ev.niveau_ai_act == "interdit" and ev.aipd_obligatoire
    assert any("Pratique interdite" in c for c in ev.corrections_code)


def test_notation_sociale_niee_ne_declenche_rien():
    etat = _etat("Ce système n'effectue aucune notation sociale des personnes, il classe des emails.")
    assert pratique_interdite_evidente(etat.entree.description) is None
    assert appliquer_regles(_prop(), etat).niveau_ai_act == "minimal"


def test_filet_sans_effet_si_llm_deja_aligne():
    etat = _etat("Système de notation sociale des habitants combinant plusieurs sources de données.")
    ev = appliquer_regles(_prop(interdit=True), etat)
    assert ev.niveau_ai_act == "interdit"
    assert not any("Pratique interdite" in c for c in ev.corrections_code)


def test_cas_de_reference_sans_faux_positif():
    cas = json.load(open(config.RACINE / "evaluation" / "cas_test.json", encoding="utf-8"))
    for c in cas:
        attendu = c["attendu"]["niveau_ai_act"] == "interdit"
        assert bool(pratique_interdite_evidente(c["entree"]["description"])) == attendu, c["id"]


# --- Article 5 modifié (règlement (UE) 2026/1744) : conditions exactes ---------------------------

def _etat_neutre():
    return _etat("Système d'analyse documentaire interne.")


def _prop_analyse(analyse, interdit=None):
    if interdit is None:
        interdit = analyse.statut == "interdite"
    return _prop(interdit=interdit).model_copy(update={"analyse_pratique_interdite": analyse})


def _ba(**kw):
    base = dict(statut="interdite", categorie="intime_non_consenti_ba", role_acteur="fournisseur", motif="m",
                conditions_ba=ConditionsPratiqueBA(type_operation="generation",
                                                   consentement_libre_specifique_eclaire_univoque_explicite=False),
                conditions_fournisseur_1a=ConditionsFournisseur1A(destination_interdite=True),
                conditions_deployeur_1a=ConditionsDeployeur1A())
    base.update(kw)
    return AnalysePratiqueInterdite(**base)


def _bb(**kw):
    base = dict(statut="interdite", categorie="abus_sexuels_enfants_bb", role_acteur="fournisseur", motif="m",
                conditions_bb=ConditionsPratiqueBB(defense_sans_droit_applicable=False),
                conditions_fournisseur_1a=ConditionsFournisseur1A(destination_interdite=True),
                conditions_deployeur_1a=ConditionsDeployeur1A())
    base.update(kw)
    return AnalysePratiqueInterdite(**base)


def test_ba_fournisseur_destination_interdite_meme_avec_garanties():
    analyse = _ba(conditions_fournisseur_1a=ConditionsFournisseur1A(
        destination_interdite=True, garanties_adequates=True))
    ev = appliquer_regles(_prop_analyse(analyse), _etat_neutre())
    assert ev.niveau_ai_act == "interdit" and ev.proposition.pratique_interdite is True
    assert ev.echeance_ai_act == "2 décembre 2026"
    assert "(ba)" in ev.calendrier_ai_act and "2026/1744" in ev.calendrier_ai_act


def test_ba_fournisseur_branche_ii_exige_previsibilite_sans_modification_et_absence_de_garanties():
    cond = ConditionsFournisseur1A(destination_interdite=False,
                                   resultat_raisonnablement_previsible_et_reproductible=True,
                                   sans_modification_technique_importante=True, garanties_adequates=True)
    ev = appliquer_regles(_prop_analyse(_ba(conditions_fournisseur_1a=cond)), _etat_neutre())
    assert ev.niveau_ai_act != "interdit" and ev.proposition.pratique_interdite is False

    cond = cond.model_copy(update={"garanties_adequates": False})
    ev = appliquer_regles(_prop_analyse(_ba(conditions_fournisseur_1a=cond)), _etat_neutre())
    assert ev.niveau_ai_act == "interdit"
    assert any("art. 5(1a)(a)(ii)" in c for c in ev.corrections_code) is False  # déjà interdit par le modèle


def test_ba_consentement_etabli_ecarte_point_ba():
    analyse = _ba(conditions_ba=ConditionsPratiqueBA(
        type_operation="generation", consentement_libre_specifique_eclaire_univoque_explicite=True))
    ev = appliquer_regles(_prop_analyse(analyse), _etat_neutre())
    assert ev.niveau_ai_act != "interdit" and ev.proposition.pratique_interdite is False
    assert any("Pratique interdite non retenue" in c for c in ev.corrections_code)


def test_ba_consentement_inconnu_donne_a_verifier_avec_avertissement():
    analyse = _ba(conditions_ba=ConditionsPratiqueBA(type_operation="generation"))
    ev = appliquer_regles(_prop_analyse(analyse), _etat_neutre())
    assert ev.niveau_ai_act != "interdit" and ev.proposition.pratique_interdite is False
    assert ev.proposition.analyse_pratique_interdite.statut == "a_verifier"
    assert any("article 5" in i and "à vérifier" in i for i in ev.informations_insuffisantes)


def test_ba_exclusion_1b_limitee_a_la_manipulation_sans_aggravation_ni_modification():
    cond_ok = ConditionsPratiqueBA(type_operation="manipulation",
                                   manipulation_sans_aggravation_visibilite=True,
                                   manipulation_sans_modification_nature=True)
    ev = appliquer_regles(_prop_analyse(_ba(conditions_ba=cond_ok)), _etat_neutre())
    assert ev.niveau_ai_act != "interdit"

    cond_generation = cond_ok.model_copy(update={"type_operation": "generation"})
    ev = appliquer_regles(_prop_analyse(_ba(conditions_ba=cond_generation)), _etat_neutre())
    assert ev.proposition.analyse_pratique_interdite.statut == "a_verifier"

    cond_inconnu = cond_ok.model_copy(update={"manipulation_sans_modification_nature": None})
    ev = appliquer_regles(_prop_analyse(_ba(conditions_ba=cond_inconnu)), _etat_neutre())
    assert ev.proposition.analyse_pratique_interdite.statut == "a_verifier"


def test_bb_defense_sans_droit_et_absence_de_generalisation_du_consentement():
    ev = appliquer_regles(_prop_analyse(_bb(
        conditions_bb=ConditionsPratiqueBB(defense_sans_droit_applicable=True))), _etat_neutre())
    assert ev.niveau_ai_act != "interdit"

    ev = appliquer_regles(_prop_analyse(_bb(
        conditions_bb=ConditionsPratiqueBB(defense_sans_droit_applicable=None))), _etat_neutre())
    assert ev.proposition.analyse_pratique_interdite.statut == "a_verifier"
    assert ev.niveau_ai_act != "interdit"

    ev = appliquer_regles(_prop_analyse(_bb()), _etat_neutre())
    assert ev.niveau_ai_act == "interdit" and ev.echeance_ai_act == "2 décembre 2026"
    assert "(bb)" in ev.calendrier_ai_act


@pytest.mark.parametrize("role,conditions,attendu", [
    ("deployeur", ConditionsDeployeur1A(but_deployeur=True), "interdite"),
    ("deployeur", ConditionsDeployeur1A(but_deployeur=False), "aucune"),
    ("deployeur", ConditionsDeployeur1A(but_deployeur=None), "a_verifier"),
    ("deployeur", ConditionsDeployeur1A(but_deployeur=True, situation_accidentelle=True), "a_verifier"),
    ("deployeur", ConditionsDeployeur1A(but_deployeur=False, situation_accidentelle=True), "aucune"),
    ("inconnu", ConditionsDeployeur1A(but_deployeur=True), "a_verifier"),
])
def test_1a_deployeur_but_et_situation_accidentelle(role, conditions, attendu):
    analyse = _ba(role_acteur=role, conditions_deployeur_1a=conditions)
    ev = appliquer_regles(_prop_analyse(analyse), _etat_neutre())
    assert ev.proposition.analyse_pratique_interdite.statut == attendu
    assert (ev.niveau_ai_act == "interdit") == (attendu == "interdite")
    assert ev.proposition.pratique_interdite == (attendu == "interdite")


def test_modele_interdit_sans_faits_suffisants_est_requalifie_a_verifier():
    analyse = _ba(role_acteur="fournisseur",
                  conditions_ba=ConditionsPratiqueBA(type_operation="generation",
                                                     consentement_libre_specifique_eclaire_univoque_explicite=None),
                  conditions_fournisseur_1a=ConditionsFournisseur1A())
    ev = appliquer_regles(_prop_analyse(analyse), _etat_neutre())
    assert ev.niveau_ai_act != "interdit" and ev.proposition.pratique_interdite is False
    assert any("Pratique interdite non retenue" in c for c in ev.corrections_code)


def test_description_ba_fournisseur_destination_interdite_force_interdiction():
    description = ("Un fournisseur commercialise un outil destiné à générer des images intimes "
                   "d'une personne identifiable sans consentement.")
    ev = appliquer_regles(_prop(interdit=False), _etat(description))
    assert ev.niveau_ai_act == "interdit"
    assert ev.echeance_ai_act == "2 décembre 2026"
    assert any("Pratique interdite" in c for c in ev.corrections_code)


def test_description_bb_sans_defense_etablie_reste_a_verifier():
    description = ("Un fournisseur met sur le marché un outil qui génère du matériel d'abus sexuel "
                   "sur des enfants.")
    ev = appliquer_regles(_prop(interdit=False), _etat(description))
    assert ev.niveau_ai_act != "interdit" and ev.proposition.pratique_interdite is False
    assert ev.proposition.analyse_pratique_interdite.categorie == "abus_sexuels_enfants_bb"
    assert ev.proposition.analyse_pratique_interdite.statut == "a_verifier"