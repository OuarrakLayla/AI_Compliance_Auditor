"""Agent 2 sur le cas d'auto-évaluation du projet (mode simulé, RAG BM25).

Converti depuis l'ancien script ad-hoc test_agent2_manual.py, qui chargeait
cas/auto_evaluation.json puis exécutait l'Agent 2 avec le vrai mode (Gemini) et
écrivait dans les vrais dossiers. Ici la réponse du modèle est SIMULÉE (monkeypatch
de `appeler_json`), le RAG est BM25 et les sorties sont isolées par conftest.py.
Lancement : python -m pytest -q tests/test_agent2_manual.py
"""
import json

import config
from agents import verificateur_base_legale as v2
from schemas.audit import (
    Cartographie,
    DescriptionSysteme,
    DonneeTraitee,
    EtatAudit,
    Flux,
    VerificationBaseLegale,
)

FINALITE = "Auditer la conformité réglementaire des systèmes d'IA."


def _etat():
    with open(config.RACINE / "cas" / "auto_evaluation.json", encoding="utf-8") as f:
        entree = DescriptionSysteme.model_validate(json.load(f))

    cartographie = Cartographie(
        finalites=[FINALITE],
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
    return EtatAudit(entree=entree, cartographie=cartographie, id_execution="TEST_AGENT_2")


def _executer(monkeypatch, etat):
    capture = {}

    def faux(**kw):
        capture.update(kw)
        return kw["mock"]()

    monkeypatch.setattr(v2, "appeler_json", faux)
    return v2.executer(etat)["base_legale"], capture


def test_agent_2_sur_le_cas_auto_evaluation(monkeypatch):
    etat = _etat()
    assert etat.entree.nom == "Agent de vérification de conformité (auto-évaluation)"

    res, _ = _executer(monkeypatch, etat)

    assert res is not None
    assert len(res.analyses) == 1
    assert res.analyses[0].finalite == FINALITE
    assert res.analyses[0].base_legale is None
    assert res.analyses[0].conforme is None
    assert res.transferts_encadres is None
    assert any("articles 44 à 49 RGPD" in p for p in res.analyses[0].points_attention)

    assert len(res.sources) >= 1
    fichiers = {p.name for p in config.DOSSIER_DOCUMENTS.rglob("*") if p.is_file()}
    for source in res.sources:
        assert source.document, "Source sans document"
        assert source.document in fichiers
        if source.document.lower().endswith(".pdf"):
            assert source.page is not None, f"Source PDF sans numéro de page : {source.document}"
    assert "Art. 44" in {s.article for s in res.sources}


def test_analyse_juridique_simulee_et_appel_configure(monkeypatch):
    res, capture = _executer(monkeypatch, _etat())
    aj = res.analyse_juridique

    assert aj is not None
    assert aj.obligations == []
    assert aj.missing_information
    assert any("Mode simulé" in o for o in aj.general_observations)
    assert v2.NOTE_LOCALISATION in aj.missing_information

    assert capture["systeme"] == v2.SYSTEME
    assert capture["schema"] is VerificationBaseLegale
    assert capture["etape"] == "agent2_base_legale"
    assert capture["id_execution"] == "TEST_AGENT_2"
    assert capture["modele"] == config.MODELE_GRAND
    assert "Cartographie :" in capture["utilisateur"]
    assert "Statut des transferts (calculé par le code) :" in capture["utilisateur"]
    assert "Localisation à vérifier pour : API Gemini." in capture["utilisateur"]
    assert "Extraits réglementaires :" in capture["utilisateur"]
