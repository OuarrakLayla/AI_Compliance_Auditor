"""Filet de sécurité de l'Agent 3 : pratique interdite évidente (notation sociale).

Lancement : python -m pytest -q tests/test_pratique_interdite.py
"""
import json
import os

os.environ["LLM_MODE"] = "mock"

import config  # noqa: E402

config.LLM_MODE = "mock"

from agents.evaluateur_risque import appliquer_regles, pratique_interdite_evidente  # noqa: E402
from schemas.audit import (Cartographie, CriteresG29, DescriptionSysteme, DonneeTraitee,  # noqa: E402
                          EtatAudit, PropositionRisque, RisqueCNIL)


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