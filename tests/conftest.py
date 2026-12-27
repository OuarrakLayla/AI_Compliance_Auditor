"""Configuration pytest.

Les tests tournent toujours en mode simulé (LLM_MODE=mock), avec le RAG BM25 et des
dossiers temporaires : aucun appel réseau ou à Gemini, aucune écriture dans les vrais
dossiers du projet (reports/, traces/).

Cette configuration ne s'applique qu'à pytest. Les audits réels (Flask, ligne de
commande) gardent le comportement défini par .env et config.
"""
import os

os.environ["RAG_BACKEND"] = "bm25"
os.environ["LLM_MODE"] = "mock"

import pytest  # noqa: E402

import config  # noqa: E402

config.RAG_BACKEND = "bm25"


@pytest.fixture(autouse=True)
def environnement_isole(tmp_path, monkeypatch):
    """Isole chaque test : mode simulé et sorties dans tmp_path (restaurés après le test)."""
    monkeypatch.setattr(config, "LLM_MODE", "mock")
    monkeypatch.setattr(config, "FICHIER_REVUE", tmp_path / "file_revue.json")
    monkeypatch.setattr(config, "DOSSIER_RAPPORTS", tmp_path / "rapports")
    monkeypatch.setattr(config, "DOSSIER_TRACES", tmp_path / "traces")
