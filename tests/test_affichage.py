"""Le rapport PDF et la page d'audit exposent les limites de l'analyse (cahier §9.6, §9.7)."""
import os

os.environ["LLM_MODE"] = "mock"

import subprocess  # noqa: E402

import pytest  # noqa: E402

import config  # noqa: E402
from orchestration import graph  # noqa: E402
from reports.pdf_report import generer_pdf  # noqa: E402
from schemas.audit import Critique, DescriptionSysteme  # noqa: E402


@pytest.fixture
def etat(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FICHIER_REVUE", tmp_path / "revue.json")
    monkeypatch.setattr(config, "DOSSIER_RAPPORTS", tmp_path)
    e = graph.auditer(DescriptionSysteme(nom="TriCV", description="Tri automatique des CV des candidats pour le recrutement."))
    e.id_execution = e.id_execution or "x"
    return e


def _texte(pdf) -> str:
    try:
        from pypdf import PdfReader
        return " ".join(p.extract_text() for p in PdfReader(str(pdf)).pages)
    except ImportError:
        return subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True).stdout


def test_pdf_affiche_informations_insuffisantes(etat):
    etat.evaluation.informations_insuffisantes = ["Base légale non déterminée pour : Audit"]
    assert "Informations insuffisantes pour conclure" in _texte(generer_pdf(etat, "DPO"))


def test_pdf_signale_erreurs_non_resolues(etat):
    etat.critiques.append(Critique(erreurs_deterministes=["erreur persistante"]))
    assert "non résolue" in _texte(generer_pdf(etat, "DPO"))


def test_pdf_sans_erreur_pas_d_alerte(etat):
    etat.critiques.append(Critique(erreurs_deterministes=[]))
    assert "non résolue" not in _texte(generer_pdf(etat, "DPO"))