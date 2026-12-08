"""Tests unitaires des blocs VERTS (déterministes) + test de bout en bout en mode mock.

Lancement : pytest -q
"""
import os

os.environ["LLM_MODE"] = "mock"

import pytest  # noqa: E402
from pydantic import ValidationError  # noqa: E402

import config  # noqa: E402

config.LLM_MODE = "mock"

from agents.critique import extraire_references, verifier  # noqa: E402
from agents.evaluateur_risque import appliquer_regles  # noqa: E402
from schemas.audit import (AIPD, SECTIONS_AIPD, Cartographie, CriteresG29, DescriptionSysteme,  # noqa: E402
                          DonneeTraitee, EtatAudit, PropositionRisque, RisqueCNIL, SectionAIPD)
from orchestration.graph import auditer  # noqa: E402
from rag.search import articles_connus, rechercher  # noqa: E402
from reports import file_revue  # noqa: E402
from reports.pdf_report import generer_pdf  # noqa: E402


def _carto(**kw):
    base = dict(finalites=["Test"], donnees=[DonneeTraitee(nom="email", categorie="contact",
                                                            personnes_concernees="clients", source="saisie")])
    base.update(kw)
    return Cartographie(**base)


def _prop(domaine="aucun", interdit=False, g=2, v=2, **crit):
    c = {k: 0 for k in CriteresG29.model_fields}
    c.update(crit)
    risques = [RisqueCNIL(type=t, sources_risque=["x"], impacts=["y"], gravite=g, vraisemblance=v, mesures=["m"])
               for t in ("acces_illegitime", "modification_non_desiree", "disparition_donnees")]
    return PropositionRisque(domaine_annexe_iii=domaine, pratique_interdite=interdit, interaction_directe_humains=False,
                             genere_contenu_synthetique=False, justification_ai_act="j",
                             criteres_g29=CriteresG29(**c), risques=risques)


def _etat(carto=None):
    return EtatAudit(entree=DescriptionSysteme(nom="S", description="x" * 30), cartographie=carto or _carto())


# --- Schémas -----------------------------------------------------------------
def test_categorie_inconnue_rejetee():
    with pytest.raises(ValidationError):
        DonneeTraitee(nom="a", categorie="inconnue", personnes_concernees="b", source="c")


def test_g29_valeurs_binaires():
    with pytest.raises(ValidationError):
        CriteresG29(**{k: 2 for k in CriteresG29.model_fields})


def test_niveau_risque_cnil():
    r = RisqueCNIL(type="acces_illegitime", sources_risque=[], impacts=[], gravite=3, vraisemblance=3, mesures=["m"])
    assert r.niveau == "élevé"


# --- Règles de l'Agent 3 -----------------------------------------------------
def test_annexe_iii_donne_haut_risque():
    ev = appliquer_regles(_prop(domaine="emploi"), _etat())
    assert ev.niveau_ai_act == "haut_risque" and ev.aipd_obligatoire


def test_pratique_interdite_prioritaire():
    assert appliquer_regles(_prop(domaine="emploi", interdit=True), _etat()).niveau_ai_act == "interdit"


def test_seuil_g29_deux_criteres():
    assert not appliquer_regles(_prop(usage_innovant=1), _etat()).aipd_obligatoire
    assert appliquer_regles(_prop(usage_innovant=1, grande_echelle=1), _etat()).aipd_obligatoire


def test_code_corrige_le_llm_sur_donnees_sensibles():
    carto = _carto(donnees=[DonneeTraitee(nom="dossier", categorie="sante", personnes_concernees="p", source="s")])
    ev = appliquer_regles(_prop(), _etat(carto))
    assert ev.proposition.criteres_g29.donnees_sensibles == 1


# --- RAG et critique ---------------------------------------------------------
def test_rag_trouve_art35():
    assert any(e.article == "Art. 35" for e in rechercher("analyse d'impact AIPD risque élevé", k=3))


def test_referentiel_plages():
    connus = articles_connus()
    assert ("RGPD", "46") in connus and ("AI Act", "14") in connus and ("RGPD", "112") not in connus


def test_extraction_references():
    refs = extraire_references("(art. 22 RGPD, art. 14 AI Act) et (AI Act, art. 9)")
    assert refs == {("RGPD", "22"), ("AI Act", "14"), ("AI Act", "9")}


def test_critique_detecte_section_et_article():
    etat = _etat()
    etat.evaluation = appliquer_regles(_prop(), etat)
    aipd = AIPD(titre="t", sections=[SectionAIPD(titre=SECTIONS_AIPD[0], contenu="Voir art. 112 RGPD. " * 3)])
    erreurs = " ".join(verifier(aipd, etat))
    assert "Section manquante" in erreurs and "art. 112 RGPD" in erreurs


# --- Bout en bout ------------------------------------------------------------
def test_pipeline_complet_et_reflexion(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FICHIER_REVUE", tmp_path / "revue.json")
    monkeypatch.setattr(config, "DOSSIER_RAPPORTS", tmp_path)
    etat = auditer(DescriptionSysteme(nom="TriCV", description="Tri automatique des CV des candidats pour le recrutement."))
    assert etat.erreur is None
    assert etat.evaluation.niveau_ai_act == "haut_risque"
    assert etat.critiques[0].erreurs_deterministes and etat.critiques[-1].ok   # la réflexion corrige

    id_exec = file_revue.soumettre(etat)
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"
    pdf = generer_pdf(etat, "DPO test")
    file_revue.decider(id_exec, "valide", "DPO test", pdf=pdf.name)
    assert pdf.exists() and pdf.stat().st_size > 2000
    with pytest.raises(ValueError):
        file_revue.decider(id_exec, "rejete", "autre")   # une décision ne peut pas être modifiée


# --- fusion avec le dépôt (PDF réels, LegalAnalysis, façade RAG) -------------
def test_rag_trouve_art35_rgpd_dans_les_pdf():
    from rag.search import rechercher
    refs = [e.reference for e in rechercher("analyse d'impact AIPD risque élevé", k=5, sources=["RGPD"])]
    assert any("Art. 35" in r for r in refs)


def test_referentiel_articles_depuis_pdf():
    from rag.search import articles_connus
    assert ("RGPD", "35") in articles_connus() and ("RGPD", "9999") not in articles_connus()


def test_ancrage_obligation_non_sourcee():
    from agents.verificateur_base_legale import ancrer
    from schemas.audit import Extrait
    from schemas.legal_analysis import LegalAnalysis, LegalObligation
    ex = [Extrait(source="RGPD", article="Art. 6", titre="t", texte="x", document="RGPD.pdf", page=10)]
    ok = LegalObligation(regulation="RGPD", reference="Art. 6", obligation="o", justification="j",
                         source="RGPD.pdf", page=10, status="applicable")
    faux = ok.model_copy(update={"page": 99})
    res = ancrer(LegalAnalysis(obligations=[ok, faux]), ex)
    assert res.obligations[0].status == "applicable" and res.obligations[1].status == "non déterminé"


def test_repli_bm25_si_vectoriel_en_panne(monkeypatch):
    import rag.search as rs
    monkeypatch.setattr(rs, "backend_actif", lambda: "vectoriel")
    monkeypatch.setattr(rs, "_vectoriel", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("modèle absent")))
    with pytest.warns(UserWarning):
        assert rs.rechercher("consentement", k=2)
