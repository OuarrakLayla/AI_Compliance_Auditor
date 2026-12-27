"""Agent 2 : données sensibles et article 9 RGPD (mode simulé, RAG BM25).

Converti depuis l'ancien script ad-hoc test_agent2_article9.py, qui appelait Gemini
à l'import. Ici la réponse du modèle est SIMULÉE (monkeypatch de `appeler_json`) :
aucun appel réseau, aucun quota consommé. On vérifie ce que le code garantit : aucune
exception de l'article 9 ni conformité inventée sans preuve, et récupération des
extraits de l'article 9 uniquement pour des données sensibles.
Lancement : python -m pytest -q tests/test_agent2_article9.py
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
from schemas.legal_analysis import LegalAnalysis


def _etat_sante(id_exec="test_art9"):
    return EtatAudit(
        entree=DescriptionSysteme(
            nom="TriCV Santé",
            description=(
                "Application de recrutement qui collecte les CV des candidats ; certains CV "
                "peuvent contenir des informations relatives à la santé des candidats."
            ),
        ),
        cartographie=Cartographie(
            finalites=["Sélection des candidats"],
            donnees=[DonneeTraitee(
                nom="Données de santé",
                categorie="sante",
                personnes_concernees="Candidats",
                source="CV",
                justification="Certains CV peuvent mentionner des informations de santé.",
                statut_identification="confirmee",
            )],
        ),
        id_execution=id_exec,
    )


def _etat_sans_sante():
    return EtatAudit(
        entree=DescriptionSysteme(
            nom="TriCV",
            description="Application de recrutement qui collecte les CV des candidats pour gérer les candidatures.",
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
        id_execution="test_sans_sante",
    )


def _executer(monkeypatch, etat, reponse=None):
    """Exécute l'Agent 2 avec une réponse simulée (ou le mock interne) et capture les arguments."""
    capture = {}

    def faux(**kw):
        capture.update(kw)
        return reponse.model_copy(deep=True) if reponse is not None else kw["mock"]()

    monkeypatch.setattr(v2, "appeler_json", faux)
    return v2.executer(etat)["base_legale"], capture


def test_mode_simule_signale_l_article_9_sans_inventer_d_exception_ni_de_conformite(monkeypatch):
    res, _ = _executer(monkeypatch, _etat_sante())

    assert res.exception_art9 is not None
    assert "article 9" in res.exception_art9.lower()
    assert "identifier" in res.exception_art9.lower() and "justifier" in res.exception_art9.lower()

    for a in res.analyses:
        assert a.base_legale is None
        assert a.conforme is None
        assert any("article 9" in p.lower() for p in a.points_attention)

    assert res.analyse_juridique.obligations == []
    assert res.analyse_juridique.missing_information
    assert any("mode simulé" in o.lower() for o in res.analyse_juridique.general_observations)


def test_mode_simule_recupere_les_extraits_de_l_article_9(monkeypatch):
    res, _ = _executer(monkeypatch, _etat_sante())

    art9 = [e for e in res.sources if e.article == "Art. 9"]
    assert art9 and all(e.document for e in art9)
    pages = {(e.document, e.page) for e in art9}
    assert ("RGPD_2016_679_FR.pdf", 38) in pages
    assert ("RGPD_2016_679_FR.pdf", 39) in pages


def test_reponse_simulee_prudente_preservee_et_appel_configure(monkeypatch):
    reponse = VerificationBaseLegale(
        analyses=[AnalyseFinalite(
            finalite="Sélection des candidats",
            base_legale=None,
            justification=(
                "Données de santé : aucune exception de l'article 9 n'est établie "
                "par les informations fournies."
            ),
            conforme=None,
            points_attention=["Exception de l'article 9 à vérifier."],
        )],
        exception_art9=None,
        analyse_juridique=LegalAnalysis(
            obligations=[],
            missing_information=[
                "Exception de l'article 9 non établie : finalité des données de santé et base légale à préciser."
            ],
            general_observations=["Analyse simulée."],
        ),
    )
    etat = _etat_sante("test_art9_simule")
    res, capture = _executer(monkeypatch, etat, reponse)

    assert res.exception_art9 is None
    for a in res.analyses:
        assert a.base_legale is None
        assert a.conforme is None
    assert res.analyse_juridique.missing_information == reponse.analyse_juridique.missing_information
    assert res.analyse_juridique.general_observations == ["Analyse simulée."]

    assert capture["systeme"] == v2.SYSTEME
    assert capture["schema"] is VerificationBaseLegale
    assert capture["etape"] == "agent2_base_legale"
    assert capture["id_execution"] == "test_art9_simule"
    assert capture["modele"] == config.MODELE_GRAND
    assert "Extraits réglementaires" in capture["utilisateur"]
    assert "[RGPD — Art. 9 (RGPD_2016_679_FR.pdf, p. 39)]" in capture["utilisateur"]


def test_article_9_recherche_seulement_pour_des_donnees_sensibles(monkeypatch):
    avec, _ = _executer(monkeypatch, _etat_sante())
    sans, _ = _executer(monkeypatch, _etat_sans_sante())

    assert any(e.article == "Art. 9" for e in avec.sources)
    assert not any(e.article == "Art. 9" for e in sans.sources)


def test_prompt_systeme_encadre_l_article_9_et_la_conformite():
    assert "identifie l'exception applicable de l'article 9" in v2.SYSTEME
    assert "uniquement parce qu'il utilise des données sensibles" in v2.SYSTEME
    assert "renseigne base_legale = null" in v2.SYSTEME
    assert "renseigne conforme = null" in v2.SYSTEME
