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
