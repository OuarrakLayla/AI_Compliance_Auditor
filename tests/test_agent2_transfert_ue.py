"""Agent 2 : transferts hors UE et localisation incertaine (mode simulé, RAG BM25).

Converti depuis l'ancien script ad-hoc test_agent2_transfert_ue.py, qui appelait Gemini
à l'import. Ici la réponse du modèle est SIMULÉE (monkeypatch de `appeler_json`) :
aucun appel réseau, aucun quota consommé. Le scénario reproduit un flux vers l'API
Gemini dont la localisation n'est pas établie. On vérifie que le code ne déclare
jamais le transfert encadré ni conforme sans preuve, neutralise les affirmations du
modèle et lui transmet le statut des transferts calculé par le code.
Lancement : python -m pytest -q tests/test_agent2_transfert_ue.py
"""
import config
from agents import verificateur_base_legale as v2
from schemas.audit import (
    AnalyseFinalite,
    Cartographie,
    DescriptionSysteme,
    DonneeTraitee,
    EtatAudit,
    Flux,
    VerificationBaseLegale,
)
from schemas.legal_analysis import LegalAnalysis


def _etat(id_exec="test_transfert"):
    return EtatAudit(
        entree=DescriptionSysteme(
            nom="TriCV",
            description=(
                "Application de recrutement qui collecte les CV des candidats et utilise une API "
                "d'intelligence artificielle fournie par Gemini pour analyser certains documents. "
                "Le pays d'hébergement et le lieu de traitement des données ne sont pas précisés."
            ),
        ),
        cartographie=Cartographie(
            finalites=["Analyse des CV"],
            donnees=[DonneeTraitee(
                nom="CV",
                categorie="professionnelle",
                personnes_concernees="Candidats",
                source="Formulaire",
                justification="Les candidats déposent leur CV.",
                statut_identification="confirmee",
            )],
            flux=[Flux(
                origine="Application",
                destination="API Gemini",
                donnees=["CV"],
                hors_ue=None,
                destination_pays="Non déterminé",
                statut_transfert="a_verifier",
                description=(
                    "Envoi des CV à l'API Gemini. "
                    "La localisation du traitement des données reste à vérifier."
                ),
            )],
            destinataires=["API Gemini"],
            composants_ia=["Gemini"],
        ),
        id_execution=id_exec,
    )


def _reponse_surconfiante():
    phrase = "Le transfert hors UE vers les États-Unis est encadré."
    return VerificationBaseLegale(
        analyses=[AnalyseFinalite(
            finalite="Analyse des CV",
            base_legale=None,
            justification=phrase,
            conforme=True,
            points_attention=[phrase],
        )],
        transferts_encadres=True,
        analyse_juridique=LegalAnalysis(
            obligations=[],
            missing_information=[phrase],
            general_observations=[phrase],
        ),
    )


def _executer(monkeypatch, reponse=None, etat=None):
    capture = {}

    def faux(**kw):
        capture.update(kw)
        return reponse.model_copy(deep=True) if reponse is not None else kw["mock"]()

    monkeypatch.setattr(v2, "appeler_json", faux)
    return v2.executer(etat or _etat())["base_legale"], capture


def test_mode_simule_ne_declare_ni_transfert_encadre_ni_conformite(monkeypatch):
    res, _ = _executer(monkeypatch)

    assert res.transferts_encadres is None
    for a in res.analyses:
        assert a.base_legale is None
        assert a.conforme is None
        assert any("articles 44 à 49 RGPD" in p for p in a.points_attention)

    assert res.analyse_juridique.obligations == []
    assert res.analyse_juridique.missing_information
    assert any("art. 44 à 49 RGPD" in m for m in res.analyse_juridique.missing_information)

    articles = {e.article for e in res.sources}
    assert "Art. 44" in articles
    assert articles & {"Art. 45", "Art. 46", "Art. 49"}


def test_affirmation_de_transfert_encadre_est_neutralisee(monkeypatch):
    res, _ = _executer(monkeypatch, _reponse_surconfiante())
    neutre = "Le transfert éventuel (localisation non établie) hors UE vers les États-Unis est encadré."

    assert res.transferts_encadres is None
    assert all(a.conforme is None for a in res.analyses)
    assert res.analyses[0].justification == neutre
    assert res.analyses[0].points_attention == [neutre]
    assert neutre in res.analyse_juridique.missing_information
    assert neutre in res.analyse_juridique.general_observations
    assert v2.NOTE_LOCALISATION in res.analyse_juridique.missing_information
    assert v2.NOTE_LOCALISATION in res.analyse_juridique.general_observations

    textes = " ".join(
        res.analyse_juridique.missing_information
        + res.analyse_juridique.general_observations
        + [a.justification for a in res.analyses]
        + [p for a in res.analyses for p in a.points_attention]
    )
    assert "transfert hors UE vers" not in textes


def test_prompt_contient_le_statut_des_transferts_calcule_par_le_code(monkeypatch):
    _, capture = _executer(monkeypatch, _reponse_surconfiante(), _etat("test_transfert_prompt"))
    u = capture["utilisateur"]

    assert "Statut des transferts (calculé par le code) :" in u
    assert "Aucune destination hors UE n'est établie par la description." in u
    assert "Localisation à vérifier pour : API Gemini." in u
    assert "La nationalité ou le nom d'un fournisseur ne prouve pas où les données sont traitées." in u
    assert "Extraits réglementaires :" in u

    assert capture["schema"] is VerificationBaseLegale
    assert capture["etape"] == "agent2_base_legale"
    assert capture["id_execution"] == "test_transfert_prompt"
    assert capture["modele"] == config.MODELE_GRAND


def test_destination_hors_ue_etablie_signalee_dans_le_prompt_et_garde_fous_maintenus(monkeypatch):
    etat = _etat()
    etat.cartographie.flux[0].hors_ue = True
    etat.cartographie.flux[0].destination_pays = "États-Unis"
    etat.cartographie.flux[0].statut_transfert = "confirme"

    res, capture = _executer(monkeypatch, _reponse_surconfiante(), etat)

    assert (
        "Destination hors UE établie par la description pour : API Gemini (États-Unis)."
        in capture["utilisateur"]
    )
    assert "Localisation à vérifier pour :" not in capture["utilisateur"]
    assert res.transferts_encadres is None
    assert all(a.conforme is None for a in res.analyses)
    # La localisation étant établie, la phrase du modèle n'est pas neutralisée.
    assert res.analyses[0].justification == "Le transfert hors UE vers les États-Unis est encadré."
