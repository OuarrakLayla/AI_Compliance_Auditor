"""Traçabilité de l'Agent 1 (mode simulé et réel) et de l'appel du juge (sans réseau)."""
import re

import config
from agents import cartographe
from core import llm
from core.tracing import lire_traces
from evaluation import run_eval
from interface.app import _etapes, app
from orchestration.graph import auditer
from schemas.audit import DescriptionSysteme, EtatAudit

DESCRIPTION = "Tri automatique des CV des candidats pour le recrutement."


def _desc():
    return DescriptionSysteme(nom="TriCV", description=DESCRIPTION)


# --- Agent 1 : trace en mode simulé ------------------------------------------------------------
def test_agent1_trace_en_mode_mock_sans_reseau(monkeypatch):
    def interdit():
        raise AssertionError("aucun client LLM ne doit être créé en mode mock")

    monkeypatch.setattr(llm, "_gemini", interdit)
    etat = EtatAudit(entree=_desc(), id_execution="execmock1")
    cartographie = cartographe.executer(etat)["cartographie"]

    # Même résultat qu'avant : _mock puis garde-fous, sans aucun changement métier
    assert cartographie == cartographe._garde_fous(cartographe._mock(_desc()), _desc())
    lignes = lire_traces("execmock1")
    assert len(lignes) == 1
    assert lignes[0]["etape"] == "agent1"
    assert lignes[0]["composant"] == "mock" and lignes[0]["statut"] == "ok"
    assert len(lignes[0]["sortie"]["donnees"]) == len(cartographie.donnees)
    assert len(lignes[0]["sortie"]["flux"]) == len(cartographie.flux)


# --- Agent 1 : trace en mode réel simulé (faux client Gemini, aucun réseau) -------------------
class _Reponse:
    def __init__(self, texte):
        self.text = texte
        self.usage_metadata = None


class _FauxGemini:
    def __init__(self, texte):
        self.texte = texte
        self.appels = []
        self.models = self

    def generate_content(self, model, contents, config):
        self.appels.append(model)
        return _Reponse(self.texte)


def test_agent1_trace_en_mode_reel_simule(monkeypatch):
    sortie = cartographe._mock(_desc())
    faux = _FauxGemini(sortie.model_dump_json())
    monkeypatch.setattr(config, "LLM_MODE", "reel")
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(config, "MODELE_SECOURS", "")
    monkeypatch.setattr(llm, "_gemini", lambda: faux)

    etat = EtatAudit(entree=_desc(), id_execution="execreel1")
    cartographie = cartographe.executer(etat)["cartographie"]

    assert len(faux.appels) == 1 and faux.appels[0] == config.MODELE_PETIT
    assert cartographie.finalites == sortie.finalites
    lignes = lire_traces("execreel1")
    assert len(lignes) == 1
    assert lignes[0]["etape"] == "agent1"
    assert lignes[0]["composant"] == config.MODELE_PETIT and lignes[0]["statut"] == "ok"


# --- Panneau de traces : une seule entrée Agent 1 ----------------------------------------------
def test_panneau_mock_une_seule_entree_agent1():
    etat = auditer(_desc())
    assert etat.erreur is None
    traces = lire_traces(etat.id_execution)
    assert traces[0]["etape"] == "agent1"   # l'Agent 1 est tracé en mode mock
    etapes = _etapes(etat, traces)
    agent1 = [e for e in etapes if e["titre"].startswith("Agent 1")]
    assert len(agent1) == 1
    assert agent1[0]["titre"] == "Agent 1 — Cartographe-Flux"
    assert f"{len(etat.cartographie.donnees)} donnée(s)" in agent1[0]["resume"]
    assert f"{len(etat.cartographie.flux)} flux identifié(s)" in agent1[0]["resume"]
    assert not any(e["titre"] == "cartographe" for e in etapes)


def test_panneau_ancienne_trace_cartographe_lisible_sans_doublon():
    etat = auditer(_desc())
    traces = lire_traces(etat.id_execution)
    ancienne = {"etape": "cartographe", "statut": "ok", "duree_s": 1.2, "tokens": 10,
                "sortie": etat.cartographie.model_dump(), "entree": {}}
    traces = [ancienne] + [t for t in traces if t["etape"] != "agent1"]
    etapes = _etapes(etat, traces)
    agent1 = [e for e in etapes if e["titre"].startswith("Agent 1")]
    assert len(agent1) == 1
    assert etapes[0]["titre"] == "Agent 1 — Cartographe-Flux"
    assert f"{len(etat.cartographie.donnees)} donnée(s)" in agent1[0]["resume"]
    assert "flux identifié(s)" in agent1[0]["resume"]


def test_panneau_ancienne_trace_mock_sans_agent1_garde_une_entree():
    etat = auditer(_desc())
    traces = [t for t in lire_traces(etat.id_execution) if t["etape"] != "agent1"]
    etapes = _etapes(etat, traces)
    assert len([e for e in etapes if e["titre"].startswith("Agent 1")]) == 1


def test_assistant_affiche_une_seule_etape_agent1():
    app.config["TESTING"] = True
    client = app.test_client()
    html = client.get("/assistant").get_data(as_text=True)
    jeton = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    r = client.post("/assistant/auditer", data={"nom": "TriCV", "description": DESCRIPTION,
                                                "csrf_token": jeton})
    assert r.status_code == 200
    droite = r.get_json()["droite"]
    assert droite.count("Agent 1 — Cartographe-Flux") == 1
    assert "cartographe —" not in droite


# --- Juge de l'évaluation ----------------------------------------------------------------------
def test_juge_est_trace_avec_l_id_execution_de_l_audit():
    etat = auditer(_desc())
    assert etat.id_execution
    note = run_eval.juger(etat)   # mode mock : grille par règles, aucun appel réseau
    assert 0 <= note <= 5
    juges = [t for t in lire_traces(etat.id_execution) if t["etape"] == "juge"]
    assert len(juges) == 1 and juges[0]["composant"] == "mock" and juges[0]["statut"] == "ok"
