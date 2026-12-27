"""Agent 2 : provenance et qualité des sources réglementaires (mode simulé, RAG BM25).

Converti depuis l'ancien script ad-hoc test_agent2_sources.py, qui appelait Gemini et
ne contenait aucune assertion. Ici la réponse du modèle est SIMULÉE (monkeypatch de
`appeler_json`) : aucun appel réseau. On vérifie que les sources conservées sont réelles,
dédoublonnées, et que `ancrer()` refuse une obligation dont la source ou la page n'a pas
été récupérée par le RAG.
Lancement : python -m pytest -q tests/test_agent2_sources.py
"""
import config
from agents import verificateur_base_legale as v2
from schemas.audit import (
    AnalyseFinalite,
    Cartographie,
    DescriptionSysteme,
    DonneeTraitee,
    EtatAudit,
    VerificationBaseLegale,
)
from schemas.legal_analysis import LegalAnalysis, LegalObligation


def _etat():
    return EtatAudit(
        entree=DescriptionSysteme(
            nom="Recrutement",
            description=(
                "Application de recrutement : les candidats fournissent eux-mêmes leurs CV "
                "lors de leur inscription pour gérer les candidatures."
            ),
        ),
        cartographie=Cartographie(
            finalites=["Gestion des candidatures"],
            donnees=[DonneeTraitee(
                nom="CV",
                categorie="professionnelle",
                personnes_concernees="Candidats",
                source="Formulaire d'inscription",
                justification="Les candidats déposent leur CV.",
                statut_identification="confirmee",
            )],
        ),
        id_execution="test_sources",
    )


def _executer(monkeypatch, reponse=None):
    capture = {}

    def faux(**kw):
        capture.update(kw)
        return reponse.model_copy(deep=True) if reponse is not None else kw["mock"]()

    monkeypatch.setattr(v2, "appeler_json", faux)
    return v2.executer(_etat())["base_legale"], capture


def _obligation(reference="Article 13", source="RGPD_2016_679_FR.pdf", page=40, status="applicable"):
    return LegalObligation(
        regulation="RGPD",
        reference=reference,
        obligation="Informer les personnes concernées.",
        justification="Parce que l'extrait le prévoit.",
        source=source,
        page=page,
        status=status,
    )


def _reponse(*obligations):
    return VerificationBaseLegale(
        analyses=[AnalyseFinalite(
            finalite="Gestion des candidatures",
            base_legale=None,
            justification="Base légale à confirmer.",
            conforme=None,
        )],
        analyse_juridique=LegalAnalysis(
            obligations=list(obligations),
            missing_information=["Informations complémentaires non fournies"],
        ),
    )


def test_sources_reelles_completes_et_documents_existants(monkeypatch):
    res, _ = _executer(monkeypatch)

    assert res.sources
    fichiers = {p.name for p in config.DOSSIER_DOCUMENTS.rglob("*") if p.is_file()}
    for e in res.sources:
        assert e.document and e.document in fichiers
        assert e.article and e.texte.strip()
        if e.document.lower().endswith(".pdf"):
            assert e.page is not None, f"Source PDF sans numéro de page : {e.document}"

    extraits_rgpd = {(e.article, e.page) for e in res.sources if e.document == "RGPD_2016_679_FR.pdf"}
    assert {("Art. 13", 40), ("Art. 13", 41)} <= extraits_rgpd
    assert ("CNIL_Checklist.pdf", 3) in {(e.document, e.page) for e in res.sources}


def test_sources_sans_doublon_et_prompt_formate(monkeypatch):
    res, capture = _executer(monkeypatch)

    cles = [(e.document, e.page, e.article, e.texte[:100]) for e in res.sources]
    assert len(cles) == len(set(cles))
    assert "[RGPD — Art. 13 (RGPD_2016_679_FR.pdf, p. 40)]" in capture["utilisateur"]
    assert "[CNIL — Checklist (CNIL_Checklist.pdf, p. 3)]" in capture["utilisateur"]


def test_obligation_ancree_sur_un_extrait_recupere_conserve_son_statut(monkeypatch):
    res, _ = _executer(monkeypatch, _reponse(_obligation()))

    obligations = res.analyse_juridique.obligations
    assert len(obligations) == 1
    assert obligations[0].status == "applicable"
    assert not any("Source non vérifiable" in o for o in res.analyse_juridique.general_observations)
    assert res.analyse_juridique.missing_information == ["Informations complémentaires non fournies"]


def test_obligation_avec_page_inventee_est_degrades_et_signalee(monkeypatch):
    res, _ = _executer(monkeypatch, _reponse(_obligation(reference="Article 99", page=999)))

    ob = res.analyse_juridique.obligations[0]
    assert ob.status == "non déterminé"
    message = (
        "Source non vérifiable pour « Article 99 » "
        "(RGPD_2016_679_FR.pdf, p. 999) : obligation à confirmer."
    )
    assert message in res.analyse_juridique.general_observations


def test_obligation_citant_un_document_sans_cette_page_est_degrades(monkeypatch):
    # La page 40 existe dans le RGPD mais pas dans la checklist CNIL récupérée (pages 1 et 3).
    res, _ = _executer(monkeypatch, _reponse(_obligation(source="CNIL_Checklist.pdf", page=40)))

    ob = res.analyse_juridique.obligations[0]
    assert ob.status == "non déterminé"
    assert any("Source non vérifiable" in o for o in res.analyse_juridique.general_observations)
