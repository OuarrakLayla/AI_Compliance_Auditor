"""Agent 2 : distinction obligation RGPD et recommandation CNIL (mode simulé, RAG BM25).

Converti depuis l'ancien script ad-hoc test_agent2_distinction_cnil.py, qui appelait
Gemini à l'import. Ici la réponse du modèle est SIMULÉE (monkeypatch de `appeler_json`) :
aucun appel réseau, aucun quota consommé. On vérifie que le code ne transforme pas une
recommandation CNIL en obligation contraignante, n'invente ni base légale ni conformité,
et conserve les obligations correctement ancrées sur des extraits réellement récupérés.
Lancement : python -m pytest -q tests/test_agent2_distinction_cnil.py
"""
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


def _etat(id_exec="test_cnil"):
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
        id_execution=id_exec,
    )


def _executer(monkeypatch, reponse=None, etat=None):
    capture = {}

    def faux(**kw):
        capture.update(kw)
        return reponse.model_copy(deep=True) if reponse is not None else kw["mock"]()

    monkeypatch.setattr(v2, "appeler_json", faux)
    return v2.executer(etat or _etat())["base_legale"], capture


def _reponse_cnil():
    return VerificationBaseLegale(
        analyses=[AnalyseFinalite(
            finalite="Gestion des candidatures",
            base_legale=None,
            justification=(
                "L'article 6 du RGPD n'étant pas fourni dans les extraits, "
                "la base légale ne peut pas être déterminée."
            ),
            conforme=None,
            points_attention=["Vérifier la mise en œuvre effective de l'information des candidats."],
        )],
        transferts_encadres=None,
        analyse_juridique=LegalAnalysis(
            obligations=[
                LegalObligation(
                    regulation="RGPD",
                    reference="Article 13",
                    obligation=(
                        "Informer les personnes concernées de l'identité du responsable du traitement, "
                        "des finalités et de la base juridique du traitement."
                    ),
                    justification="Obligation légale issue du RGPD (extrait RGPD Article 13, p. 40).",
                    source="RGPD_2016_679_FR.pdf",
                    page=40,
                    status="applicable",
                ),
                LegalObligation(
                    regulation="CNIL",
                    reference="Checklist — Fiche 7",
                    obligation=(
                        "Informer les personnes concernées de manière claire et aisément accessible "
                        "de l'ensemble des informations prévues aux articles 13 et 14 du RGPD."
                    ),
                    justification="Recommandation pratique non contraignante de la CNIL.",
                    source="CNIL_Checklist.pdf",
                    page=3,
                    status="à vérifier",
                ),
            ],
            missing_information=["Modalités effectives d'information des candidats."],
            general_observations=[],
        ),
    )


def test_mode_simule_n_invente_ni_obligation_ni_base_legale_ni_conformite(monkeypatch):
    res, capture = _executer(monkeypatch)

    assert res.analyse_juridique.obligations == []
    assert res.analyse_juridique.missing_information
    assert any("mode simulé" in o.lower() for o in res.analyse_juridique.general_observations)

    for a in res.analyses:
        assert a.base_legale is None
        assert a.conforme is None

    assert any(e.source == "RGPD" and e.article == "Art. 13" for e in res.sources)
    assert any(e.source == "CNIL" and e.document == "CNIL_Checklist.pdf" for e in res.sources)
    assert "[RGPD — Art. 13 (RGPD_2016_679_FR.pdf, p. 40)]" in capture["utilisateur"]
    assert "[CNIL — Checklist (CNIL_Checklist.pdf, p. 3)]" in capture["utilisateur"]


def test_obligation_rgpd_et_recommandation_cnil_ancrees_sont_preserves(monkeypatch):
    res, _ = _executer(monkeypatch, _reponse_cnil())
    obligations = res.analyse_juridique.obligations

    rgpd_13 = [o for o in obligations if "13" in o.reference and "RGPD" in o.regulation.upper()]
    assert rgpd_13 and rgpd_13[0].status == "applicable"

    cnil = [o for o in obligations if "CNIL" in o.regulation.upper()]
    assert cnil
    marqueurs = ["recommandation", "guide pratique", "non contraignante", "conseil pratique"]
    for o in cnil:
        texte = (o.obligation + " " + o.justification).lower()
        assert any(m in texte for m in marqueurs)
        assert o.status == "à vérifier"

    assert not any("Source non vérifiable" in o for o in res.analyse_juridique.general_observations)
    assert [o.reference for o in obligations] == ["Article 13", "Checklist — Fiche 7"]
    assert res.analyse_juridique.missing_information == ["Modalités effectives d'information des candidats."]

    for a in res.analyses:
        assert a.base_legale is None
        assert a.conforme is None
    assert res.transferts_encadres is None


def test_prompt_systeme_distingue_recommandation_cnil_et_obligation_legale():
    assert "Ne considère pas une recommandation ou un conseil de la CNIL comme une" in v2.SYSTEME
    assert "obligation légale contraignante sans fondement réglementaire explicite." in v2.SYSTEME
    assert "copie exactement le nom du document source" in v2.SYSTEME
    assert "N'invente jamais une obligation, un article, une source ou une page." in v2.SYSTEME
