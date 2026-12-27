"""Isolation des tests (conftest.py) et lecture dynamique des chemins de configuration."""
import config
from core.tracing import lire_traces, tracer
from orchestration.graph import auditer
from schemas.audit import DescriptionSysteme

DESCRIPTION = "Tri automatique des CV des candidats pour le recrutement."


def test_mode_simule_et_dossiers_dans_tmp_path(tmp_path):
    assert config.LLM_MODE == "mock"
    for chemin in (config.FICHIER_REVUE, config.DOSSIER_RAPPORTS, config.DOSSIER_TRACES):
        assert tmp_path in chemin.parents
        assert config.RACINE not in chemin.parents


def test_tracer_suit_le_dossier_de_traces_courant(tmp_path, monkeypatch):
    ailleurs = tmp_path / "ailleurs" / "traces"   # dossier inexistant : créé par tracer
    monkeypatch.setattr(config, "DOSSIER_TRACES", ailleurs)
    tracer("exec1", "agent1", "mock", {"a": 1}, {"b": 2})
    assert (ailleurs / "exec1.jsonl").exists()
    lignes = lire_traces("exec1")
    assert len(lignes) == 1 and lignes[0]["etape"] == "agent1" and lignes[0]["sortie"] == {"b": 2}


def _instantane():
    """Noms et tailles des fichiers des vrais dossiers de sortie du projet (lecture seule)."""
    etat = {}
    for dossier in (config.RACINE / "traces", config.RACINE / "reports" / "output"):
        etat[str(dossier)] = sorted((p.name, p.stat().st_size) for p in dossier.glob("*")) if dossier.exists() else []
    revue = config.RACINE / "reports" / "file_revue.json"
    etat[str(revue)] = revue.stat().st_size if revue.exists() else None
    return etat


def test_audit_en_test_n_ecrit_pas_dans_les_vrais_dossiers():
    avant = _instantane()
    etat = auditer(DescriptionSysteme(nom="TriCV", description=DESCRIPTION))
    assert etat.erreur is None and etat.id_execution
    assert (config.DOSSIER_TRACES / f"{etat.id_execution}.jsonl").exists()
    assert not config.FICHIER_REVUE.exists()
    assert _instantane() == avant
