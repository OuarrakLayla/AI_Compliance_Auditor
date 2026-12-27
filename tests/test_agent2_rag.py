"""Chaîne Agent 1 (Cartographe) puis Agent 2 (Vérificateur) avec RAG BM25, en mode simulé.

Converti depuis l'ancien script ad-hoc test_agent2_rag.py, qui appelait les agents
réels et ne contenait aucune assertion. Ici les réponses des deux agents sont SIMULÉES
(monkeypatch de `appeler_json` sur chaque module) : aucun appel réseau ni quota API.
Lancement : python -m pytest -q tests/test_agent2_rag.py
"""
import config
from agents import cartographe
from agents import verificateur_base_legale as v2
from schemas.audit import DescriptionSysteme, EtatAudit

DESCRIPTION = (
    "Application qui collecte directement les CV des candidats "
    "lors de leur inscription. Les candidats fournissent eux-mêmes "
    "leurs données personnelles. L'application utilise leurs CV "
    "pour gérer les candidatures."
)


def _chaine(monkeypatch, id_exec="TEST_AGENT_2"):
    """Exécute Agent 1 puis Agent 2 en mode simulé et retourne l'état, le résultat et les arguments."""
    monkeypatch.setattr(cartographe, "appeler_json", lambda **kw: kw["mock"]())
    etat = EtatAudit(
        entree=DescriptionSysteme(nom="Application de recrutement", description=DESCRIPTION),
        id_execution=id_exec,
    )
    etat = etat.model_copy(update=cartographe.executer(etat))

    capture = {}

    def faux(**kw):
        capture.update(kw)
        return kw["mock"]()

    monkeypatch.setattr(v2, "appeler_json", faux)
    return etat, v2.executer(etat)["base_legale"], capture


def test_chaine_agent1_agent2_produit_une_analyse_fondee_sur_la_cartographie(monkeypatch):
    etat, base, _ = _chaine(monkeypatch)

    assert etat.cartographie is not None and etat.cartographie.finalites
    assert base is not None
    assert len(base.analyses) >= 1
    assert [a.finalite for a in base.analyses] == etat.cartographie.finalites
    for a in base.analyses:
        assert a.base_legale is None
        assert a.conforme is None

    assert base.sources
    assert base.analyse_juridique is not None
    assert base.analyse_juridique.obligations == []
    assert base.analyse_juridique.missing_information
    assert any("Mode simulé" in o for o in base.analyse_juridique.general_observations)

    for source in base.sources:
        assert source.document, "Source sans document"
        if source.document.lower().endswith(".pdf"):
            assert source.page is not None, f"Source PDF sans numéro de page : {source.document}"


def test_sources_rag_reelles_et_sans_doublon(monkeypatch):
    _, base, _ = _chaine(monkeypatch)

    fichiers = {p.name for p in config.DOSSIER_DOCUMENTS.rglob("*") if p.is_file()}
    cles = [(s.document, s.page, s.article, s.texte[:100]) for s in base.sources]
    assert len(cles) == len(set(cles))
    for s in base.sources:
        assert s.document in fichiers
        assert s.article and s.texte.strip()
        assert s.source in ("RGPD", "AI Act", "CNIL")


def test_prompt_agent_2_contient_la_cartographie_et_les_extraits(monkeypatch):
    etat, _, capture = _chaine(monkeypatch, id_exec="TEST_AGENT_2_RAG")
    u = capture["utilisateur"]

    assert DESCRIPTION in u
    assert "Cartographie :" in u
    assert etat.cartographie.finalites[0] in u
    assert "Statut des transferts (calculé par le code) :" in u
    assert "Extraits réglementaires :" in u

    assert capture["schema"] is v2.VerificationBaseLegale
    assert capture["etape"] == "agent2_base_legale"
    assert capture["id_execution"] == "TEST_AGENT_2_RAG"
    assert capture["modele"] == config.MODELE_GRAND
