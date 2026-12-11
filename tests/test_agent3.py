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