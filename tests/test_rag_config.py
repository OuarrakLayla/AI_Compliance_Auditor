"""Cohérence du RAG : chemin Chroma centralisé (config.DOSSIER_CHROMA) et retriever paresseux.

Aucun embedding réel n'est chargé et aucune base n'est créée par ces tests.
Lancement : python -m pytest -q tests/test_rag_config.py
"""
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import config
import rag.retriever as retriever
import rag.search as rs


# --- 1. Chemin Chroma centralisé dans config.py ---------------------------------------------

def test_dossier_chroma_pointe_sur_la_base_structuree():
    assert Path(config.DOSSIER_CHROMA) == config.RACINE / "chroma_db_structured"


def test_les_modules_rag_utilisent_config_dossier_chroma_sans_chemin_en_dur():
    for rel in ("rag/search.py", "rag/retriever.py", "rag/build_structured_vector_db.py"):
        source = (config.RACINE / rel).read_text(encoding="utf-8")
        assert "config.DOSSIER_CHROMA" in source, rel
        assert "chroma_db_" not in source, f"chemin Chroma en dur restant dans {rel}"


def test_vectoriel_disponible_suit_le_dossier_configure(tmp_path, monkeypatch):
    absent = tmp_path / "absente"
    vide = tmp_path / "vide"
    vide.mkdir()
    pleine = tmp_path / "pleine"
    pleine.mkdir()
    (pleine / "chroma.sqlite3").write_bytes(b"x")

    monkeypatch.setattr(config, "DOSSIER_CHROMA", absent)
    assert rs._vectoriel_disponible() is False
    monkeypatch.setattr(config, "DOSSIER_CHROMA", vide)
    assert rs._vectoriel_disponible() is False
    monkeypatch.setattr(config, "DOSSIER_CHROMA", pleine)
    assert rs._vectoriel_disponible() is True


# --- 2. Backends réellement utilisés : bm25, vectoriel, hybride, auto -----------------------

@pytest.mark.parametrize("valeur", ["bm25", "vectoriel", "hybride"])
def test_backend_explicite_respecte(tmp_path, monkeypatch, valeur):
    monkeypatch.setattr(config, "RAG_BACKEND", valeur)
    monkeypatch.setattr(config, "DOSSIER_CHROMA", tmp_path)   # dossier vide
    assert rs.backend_actif() == valeur


def test_backend_auto_hybride_si_base_presente_sinon_bm25(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RAG_BACKEND", "auto")
    dossier = tmp_path / "base"
    dossier.mkdir()
    monkeypatch.setattr(config, "DOSSIER_CHROMA", dossier)
    assert rs.backend_actif() == "bm25"
    (dossier / "chroma.sqlite3").write_bytes(b"x")
    assert rs.backend_actif() == "hybride"
    monkeypatch.setattr(config, "DOSSIER_CHROMA", tmp_path / "absente")
    assert rs.backend_actif() == "bm25"


# --- 3. Chargement paresseux du retriever ------------------------------------------------------

def test_import_du_retriever_ne_charge_ni_embeddings_ni_chroma(tmp_path):
    code = (
        "import os, sys\n"
        "from pathlib import Path\n"
        "import config\n"
        "base = Path(os.environ['ACA_BASE_TEST'])\n"
        "config.DOSSIER_CHROMA = base\n"
        "import rag.search, rag.retriever\n"
        "fuites = [m for m in ('fastembed', 'langchain_chroma', 'chromadb') if m in sys.modules]\n"
        "assert not fuites, fuites\n"
        "assert not base.exists(), 'la base a ete creee a l import'\n"
        "assert not hasattr(rag.retriever, 'db') and not hasattr(rag.retriever, 'embeddings')\n"
    )
    env = dict(os.environ, ACA_BASE_TEST=str(tmp_path / "base_absente"))
    r = subprocess.run([sys.executable, "-c", code], cwd=str(config.RACINE), env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr


def test_search_regulations_ouvre_la_base_du_dossier_configure(tmp_path, monkeypatch):
    appels = []
    document = SimpleNamespace(
        page_content="texte du passage",
        metadata={"source": "RGPD", "article": "Art. 35", "titre": "AIPD",
                  "document": "RGPD.pdf", "page": 12},
    )

    class _FausseBase:
        def similarity_search(self, question, k=5):
            appels.append(("recherche", question, k))
            return [document]

    def _fausse_ouverture(dossier):
        appels.append(("ouverture", Path(dossier)))
        return _FausseBase()

    monkeypatch.setattr(config, "DOSSIER_CHROMA", tmp_path / "base")
    monkeypatch.setattr(retriever, "_ouvrir_base", _fausse_ouverture)

    passages = retriever.search_regulations("AIPD", k=2)

    assert appels == [("ouverture", tmp_path / "base"), ("recherche", "AIPD", 2)]
    assert passages == [{"content": "texte du passage", "source": "RGPD", "article": "Art. 35",
                         "titre": "AIPD", "document": "RGPD.pdf", "page": 12}]


def test_recherche_vectorielle_passe_par_le_retriever_sans_embeddings(monkeypatch):
    appels = []

    def _faux_search(question, k=5):
        appels.append((question, k))
        return [{"content": "c", "source": "RGPD", "article": "Art. 6", "titre": "t",
                 "document": "RGPD.pdf", "page": 3}]

    monkeypatch.setattr(retriever, "search_regulations", _faux_search)

    resultats = rs._vectoriel("consentement", k=2, sources=["RGPD"])
    assert appels == [("consentement", 6)]          # k*3 quand un filtre de sources est demandé
    assert len(resultats) == 1
    assert resultats[0].source == "RGPD" and resultats[0].article == "Art. 6"
    assert resultats[0].texte == "c" and resultats[0].page == 3
