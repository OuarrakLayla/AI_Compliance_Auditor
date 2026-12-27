"""Tests déterministes de l'Agent 3 (sans LLM)."""
import pytest

from agents import evaluateur_risque as ev3
from schemas.audit import (Cartographie, CriteresG29, DescriptionSysteme, EtatAudit,
                           Extrait, PropositionRisque, RisqueCNIL)

TYPES = ("acces_illegitime", "modification_non_desiree", "disparition_donnees")


def _risque(t):
    return RisqueCNIL(type=t, sources_risque=["s"], impacts=["i"], gravite=2, vraisemblance=2, mesures=["m"])


def _prop(types=TYPES, domaine="emploi"):
    crit = CriteresG29(**{k: 0 for k in CriteresG29.model_fields})
    return PropositionRisque(domaine_annexe_iii=domaine, pratique_interdite=False,
                             interaction_directe_humains=False, genere_contenu_synthetique=False,
                             justification_ai_act="j", criteres_g29=crit,
                             risques=[_risque(t) for t in types])


def _etat():
    return EtatAudit(entree=DescriptionSysteme(nom="T", description="Description suffisamment longue pour valider."),
                     cartographie=Cartographie(finalites=["f"]))


def test_haut_risque_echeance_decembre_2027():
    ev = ev3.appliquer_regles(_prop(), _etat())
    assert ev.niveau_ai_act == "haut_risque"
    assert ev.echeance_ai_act == "2 décembre 2027"
    assert "2026/1744" in ev.calendrier_ai_act


def test_minimal_sans_echeance():
    ev = ev3.appliquer_regles(_prop(domaine="aucun"), _etat())
    assert ev.niveau_ai_act == "minimal"
    assert ev.echeance_ai_act.startswith("Aucune")


def test_risques_en_double_rejetes():
    with pytest.raises(ValueError):
        ev3.appliquer_regles(_prop(types=("acces_illegitime", "acces_illegitime", "disparition_donnees")), _etat())


def test_sources_dedoublonnees_sans_texte():
    e = Extrait(source="AI Act", article="Art. 9", titre="t", texte="long texte", document="d.pdf", page=1)
    ev = ev3.appliquer_regles(_prop(), _etat(), [e, e])
    assert len(ev.sources_consultees) == 1
    assert ev.sources_consultees[0].texte == ""

# --- Critères G29 non établis par la cartographie ------------------------------------------------
CRITERES_CARTO = tuple(ev3.CRITERES_SELON_CARTOGRAPHIE.items())


def _evaluer(carto_champs, criteres_llm, domaine="aucun"):
    prop = _prop(domaine=domaine)
    prop = prop.model_copy(update={"criteres_g29": prop.criteres_g29.model_copy(update=criteres_llm)})
    etat = _etat()
    etat.cartographie = Cartographie(finalites=["f"], **carto_champs)
    return ev3.appliquer_regles(prop, etat)


@pytest.mark.parametrize("critere,champ", CRITERES_CARTO)
def test_critere_inconnu_non_compte_meme_si_le_llm_dit_oui(critere, champ):
    ev = _evaluer({}, {critere: 1})
    assert getattr(ev.proposition.criteres_g29, critere) == 0
    assert ev.total_g29 == 0
    assert any("non compté" in m for m in ev.corrections_code)


@pytest.mark.parametrize("critere,champ", CRITERES_CARTO)
def test_critere_etabli_est_compte_sans_message_contradictoire(critere, champ):
    ev = _evaluer({champ: True}, {})
    assert getattr(ev.proposition.criteres_g29, critere) == 1
    libelle = ev3.LIBELLES_G29[critere].lower()
    assert not any(libelle.split()[-1] in i and "non établi" in i for i in ev.informations_insuffisantes)


@pytest.mark.parametrize("critere,champ", CRITERES_CARTO)
def test_inconnu_affiche_non_etabli_et_pas_non(critere, champ):
    from reports.pdf_report import libelle_critere

    ev = _evaluer({}, {critere: 1})
    carto = Cartographie(finalites=["f"])
    assert libelle_critere(critere, getattr(ev.proposition.criteres_g29, critere), carto) == "Non établi"
    assert ev3.LIBELLES_G29[critere] in ev.motif_aipd


def test_conclusion_aipd_signalee_comme_pouvant_changer():
    ev = _evaluer({}, {"evaluation_notation": 1})
    assert ev.aipd_obligatoire is False
    assert "peut changer" in ev.motif_aipd


def test_seuil_de_deux_reste_un_indicateur():
    ev = _evaluer({"grande_echelle": True, "personnes_vulnerables": True}, {})
    assert ev.aipd_obligatoire is True
    assert "indicateur" in ev.motif_aipd


# --- Article 6 : base de classification explicite et échéances 2027/2028 -----------------------

def _prop_base(base, domaine="aucun"):
    prop = _prop(domaine=domaine)
    return prop.model_copy(update={"base_classification_haut_risque": base})


def test_article_6_1_annexe_i_echeance_aout_2028():
    ev = ev3.appliquer_regles(_prop_base("article_6_1_annexe_I"), _etat())
    assert ev.niveau_ai_act == "haut_risque"
    assert ev.echeance_ai_act == "2 août 2028"
    assert "2026/1744" in ev.calendrier_ai_act and "annexe I" in ev.calendrier_ai_act


def test_article_6_2_annexe_iii_echeance_decembre_2027():
    ev = ev3.appliquer_regles(_prop_base("article_6_2_annexe_III", "emploi"), _etat())
    assert ev.niveau_ai_act == "haut_risque"
    assert ev.echeance_ai_act == "2 décembre 2027"
    assert not any("compatibilité" in c for c in ev.corrections_code)


def test_base_absente_domaine_annexe_iii_relue_par_compatibilite():
    ev = ev3.appliquer_regles(_prop(domaine="emploi"), _etat())
    assert ev.proposition.base_classification_haut_risque == "article_6_2_annexe_III"
    assert ev.echeance_ai_act == "2 décembre 2027"
    assert any("compatibilité" in c and "article 6(2)" in c for c in ev.corrections_code)


@pytest.mark.parametrize("base,domaine", [
    ("article_6_1_annexe_I", "emploi"),
    ("article_6_2_annexe_III", "aucun"),
    ("aucune", "education"),
    ("a_verifier", "aucun"),
])
def test_base_contradictoire_ou_inconnue_reste_a_verifier(base, domaine):
    ev = ev3.appliquer_regles(_prop_base(base, domaine), _etat())
    assert ev.proposition.base_classification_haut_risque == "a_verifier"
    assert ev.niveau_ai_act == "haut_risque"
    assert ev.echeance_ai_act == "Échéance à confirmer"
    assert "2 décembre 2027" in ev.calendrier_ai_act and "2 août 2028" in ev.calendrier_ai_act
    assert any("Classification haut risque" in i for i in ev.informations_insuffisantes)


def test_calendrier_interdit_nouvelles_categories_au_2_decembre_2026():
    for categorie in ("intime_non_consenti_ba", "abus_sexuels_enfants_bb"):
        echeance, texte = ev3.calendrier_ai_act("interdit", False, "aucune", categorie)
        assert echeance == "2 décembre 2026"
        assert "(ba)" in texte and "(bb)" in texte and "2026/1744" in texte
    echeance, texte = ev3.calendrier_ai_act("interdit", False, "aucune", "notation_sociale")
    assert echeance.startswith("2 février 2025") and "2 décembre 2026" in texte


def test_calendrier_base_absente_ne_choisit_pas_entre_2027_et_2028():
    echeance, texte = ev3.calendrier_ai_act("haut_risque", False, "a_verifier")
    assert echeance == "Échéance à confirmer"
    assert "2 décembre 2027" in texte and "2 août 2028" in texte


# --- Article 50 AI Act : indicateurs vérifiés, applicabilité non affirmée sans preuve ------------

def _prop_art50(interaction=False, contenu=False, domaine="aucun"):
    return _prop(domaine=domaine).model_copy(update={
        "interaction_directe_humains": interaction,
        "genere_contenu_synthetique": contenu,
    })


def _etat_avec_description(description):
    etat = _etat()
    etat.entree = DescriptionSysteme(nom="T", description=description)
    return etat


def test_art50_non_affirme_sans_preuve_d_interaction():
    ev = ev3.appliquer_regles(_prop_art50(interaction=True, domaine="emploi"), _etat())
    assert ev.proposition.interaction_directe_humains is False
    assert ev.niveau_ai_act == "haut_risque"
    assert not any("Informer les personnes qu'elles interagissent" in o for o in ev.obligations_ai_act)
    assert any("art. 50 AI Act" in o and "confirmer" in o for o in ev.obligations_ai_act)
    assert "transparence du chapitre IV" not in ev.calendrier_ai_act
    assert any("art. 50 AI Act à confirmer" in c for c in ev.corrections_code)


def test_art50_non_affirme_sans_preuve_de_contenu_synthetique():
    ev = ev3.appliquer_regles(_prop_art50(contenu=True), _etat())
    assert ev.proposition.genere_contenu_synthetique is False
    assert ev.niveau_ai_act == "minimal"
    assert not any("Informer les personnes qu'elles interagissent" in o for o in ev.obligations_ai_act)
    assert any("art. 50 AI Act" in o and "confirmer" in o for o in ev.obligations_ai_act)
    assert "transparence du chapitre IV sont applicables" not in ev.calendrier_ai_act


def test_art50_applicable_si_interaction_directe_etayee():
    etat = _etat_avec_description("Chatbot de support client qui interagit directement avec les utilisateurs.")
    ev = ev3.appliquer_regles(_prop_art50(interaction=True), etat)
    assert ev.proposition.interaction_directe_humains is True
    assert ev.niveau_ai_act == "transparence"
    assert any("Informer les personnes qu'elles interagissent avec une IA" in o for o in ev.obligations_ai_act)
    assert "transparence du chapitre IV" in ev.calendrier_ai_act
    assert "2 août 2026" in ev.calendrier_ai_act


def test_art50_applicable_si_contenu_synthetique_etaye():
    etat = _etat_avec_description("L'outil génère des images synthétiques pour la communication.")
    ev = ev3.appliquer_regles(_prop_art50(contenu=True), etat)
    assert ev.proposition.genere_contenu_synthetique is True
    assert ev.niveau_ai_act == "transparence"
    assert any("marquer les contenus (art. 50)" in o for o in ev.obligations_ai_act)
    assert "transparence du chapitre IV" in ev.calendrier_ai_act


def test_art50_code_reconnait_indicateur_oublie_par_le_llm():
    etat = _etat_avec_description("Chatbot qui interagit directement avec les utilisateurs.")
    ev = ev3.appliquer_regles(_prop_art50(interaction=False), etat)
    assert ev.proposition.interaction_directe_humains is True
    assert ev.niveau_ai_act == "transparence"
    assert any("retenue par le code" in c for c in ev.corrections_code)


def test_art50_negation_ne_declenche_pas_indicateur():
    etat = _etat_avec_description("Aucun chatbot n'est utilisé et le système ne génère aucun contenu synthétique.")
    ev = ev3.appliquer_regles(_prop_art50(interaction=False, contenu=False), etat)
    assert ev.proposition.interaction_directe_humains is False
    assert ev.proposition.genere_contenu_synthetique is False
    assert ev.niveau_ai_act == "minimal"
    assert not any("art. 50 AI Act" in o for o in ev.obligations_ai_act)
