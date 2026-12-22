"""Tests des pages Flask (mode mock, aucun appel à Gemini).

Lancement : python -m pytest -q tests/test_interface.py
"""
import os

os.environ["LLM_MODE"] = "mock"

import pytest  # noqa: E402

import config  # noqa: E402

config.LLM_MODE = "mock"

from interface.app import app  # noqa: E402
from reports import file_revue  # noqa: E402

DESCRIPTION = "Outil de recrutement qui analyse les CV des candidats et rejette automatiquement les candidatures."


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FICHIER_REVUE", tmp_path / "revue.json")
    monkeypatch.setattr(config, "DOSSIER_RAPPORTS", tmp_path)
    app.config["TESTING"] = True
    return app.test_client()


def _creer_audit(client, nom="TriCV", **extra):
    donnees = {"nom": nom, "description": DESCRIPTION, **extra}
    r = client.post("/auditer", data=donnees)
    assert r.status_code == 302 and "/audit/" in r.headers["Location"]
    return r.headers["Location"].rsplit("/", 1)[-1]


def test_pages_vides(client):
    for url in ("/", "/nouveau", "/audits"):
        assert client.get(url).status_code == 200
    assert "Aucun audit" in client.get("/").get_data(as_text=True)


def test_formulaire_propose_les_cas_de_reference(client):
    html = client.get("/nouveau").get_data(as_text=True)
    assert "TriCV" in html and "CitoyenScore" in html


def test_compteurs_de_l_accueil(client):
    id1 = _creer_audit(client, "A")
    _creer_audit(client, "B")
    client.post(f"/audit/{id1}/decision", data={"action": "rejeter", "validateur": "DPO"})
    html = client.get("/").get_data(as_text=True)
    assert 'Audits au total</div><div class="v">2<' in html
    assert 'Rejetés</div><div class="v">1<' in html
    assert 'En attente</div><div class="v">1<' in html


def test_historique_filtre_par_statut_et_recherche(client):
    id1 = _creer_audit(client, "AlphaSys")
    _creer_audit(client, "BetaSys")
    client.post(f"/audit/{id1}/decision", data={"action": "rejeter", "validateur": "DPO"})
    assert "BetaSys" in client.get("/audits?statut=en_attente").get_data(as_text=True)
    assert "AlphaSys" not in client.get("/audits?statut=en_attente").get_data(as_text=True)
    page = client.get("/audits?q=alpha").get_data(as_text=True)
    assert "AlphaSys" in page and "BetaSys" not in page
    assert "Aucun audit ne correspond" in client.get("/audits?q=zzz").get_data(as_text=True)


def test_informations_complementaires_ajoutees_a_la_description(client):
    id_exec = _creer_audit(client, conservation="2 ans", supervision="un recruteur valide")
    desc = file_revue.etat_de(id_exec).entree.description
    assert desc.startswith(DESCRIPTION)
    assert "Durée de conservation : 2 ans" in desc and "Supervision humaine : un recruteur valide" in desc
    assert "Données traitées" not in desc            # champ vide : rien n'est ajouté


def test_description_courte_refusee_meme_avec_complements(client):
    r = client.post("/auditer", data={"nom": "X", "description": "trop court", "donnees": "a" * 60})
    assert r.status_code == 302 and r.headers["Location"].endswith("/nouveau")
    assert file_revue.lister() == []


def test_pdf_interdit_tant_que_non_valide(client):
    id_exec = _creer_audit(client)
    assert client.get(f"/audit/{id_exec}/pdf").status_code == 403
    client.post(f"/audit/{id_exec}/decision", data={"action": "valider", "validateur": ""})
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"     # nom du validateur obligatoire
    client.post(f"/audit/{id_exec}/decision", data={"action": "valider", "validateur": "DPO test"})
    assert file_revue.obtenir(id_exec)["statut"] == "valide"
    assert client.get(f"/audit/{id_exec}/pdf").status_code == 200


def test_page_assistant_et_exemples(client):
    html = client.get("/assistant").get_data(as_text=True)
    assert "Essayer un exemple" in html and "CitoyenScore" in html and "Assistant" in html


def test_assistant_auditer_renvoie_resultat_et_trace(client):
    r = client.post("/assistant/auditer", data={"nom": "TriCV", "description": DESCRIPTION})
    assert r.status_code == 200
    j = r.get_json()
    assert "Niveau AI Act" in j["centre"] and "Agent 3" in j["droite"] and "Agent 1" in j["droite"]
    assert file_revue.obtenir(j["id"])["statut"] == "en_attente"        # la validation humaine reste obligatoire


def test_assistant_refuse_description_courte(client):
    r = client.post("/assistant/auditer", data={"nom": "X", "description": "trop court"})
    assert r.status_code == 400 and "erreur" in r.get_json()
    assert file_revue.lister() == []