"""Sécurité de l'interface Flask (démonstration locale) : clé, debug, CSRF, décision définitive.

Les tests utilisent le mode simulé et des dossiers temporaires (voir conftest.py) : aucun appel réseau.
Lancement : python -m pytest -q tests/test_securite_flask.py
"""
import hashlib
import json
import re

import pytest

import config
from interface.app import _cle_secrete, app
from reports import file_revue

DESCRIPTION = "Outil de recrutement qui analyse les CV des candidats et rejette automatiquement les candidatures."


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FICHIER_REVUE", tmp_path / "revue.json")
    monkeypatch.setattr(config, "DOSSIER_RAPPORTS", tmp_path)
    app.config["TESTING"] = True
    return app.test_client()


def _jeton_creation(client, url="/nouveau"):
    html = client.get(url).get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert m, f"jeton CSRF absent de {url}"
    return m.group(1)


def _creer_audit(client, nom="TriCV"):
    r = client.post("/auditer", data={"nom": nom, "description": DESCRIPTION,
                                      "csrf_token": _jeton_creation(client)})
    assert r.status_code == 302 and "/audit/" in r.headers["Location"]
    return r.headers["Location"].rsplit("/", 1)[-1]


def _jeton(client, id_exec):
    html = client.get(f"/audit/{id_exec}").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert m, "jeton CSRF absent du formulaire de décision"
    return m.group(1)


def _poster(client, id_exec, **champs):
    return client.post(f"/audit/{id_exec}/decision", data=champs)


def _pdfs():
    dossier = config.DOSSIER_RAPPORTS
    return sorted(p.name for p in dossier.glob("*.pdf")) if dossier.exists() else []


# --- 1. Clé secrète et mode debug -----------------------------------------------------------

def test_cle_secrete_aleatoire_si_non_configuree(monkeypatch):
    monkeypatch.setattr(config, "FLASK_SECRET_KEY", "")
    a, b = _cle_secrete(), _cle_secrete()
    assert len(a) == 64 and a != b
    assert app.secret_key != "projet50-dev" and len(app.secret_key) >= 32


def test_cle_secrete_prise_dans_l_environnement(monkeypatch):
    monkeypatch.setattr(config, "FLASK_SECRET_KEY", "cle-de-test-" + "x" * 20)
    assert _cle_secrete() == config.FLASK_SECRET_KEY


def test_debug_desactive_par_defaut():
    assert config.FLASK_DEBUG is False
    assert config._booleen("") is False and config._booleen("0") is False
    assert config._booleen("1") is True and config._booleen("true") is True and config._booleen("OUI") is True


# --- 2. Protection CSRF du formulaire de décision -------------------------------------------

def test_formulaire_contient_un_jeton_csrf_stable_pour_la_session(client):
    id_exec = _creer_audit(client)
    jeton = _jeton(client, id_exec)
    assert len(jeton) >= 32
    html = client.get(f"/audit/{id_exec}").get_data(as_text=True)
    assert f'name="csrf_token" value="{jeton}"' in html


def test_decision_sans_jeton_csrf_refusee(client):
    id_exec = _creer_audit(client)
    r = _poster(client, id_exec, action="valider", validateur="DPO")
    assert r.status_code == 400
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"
    assert _pdfs() == []


def test_decision_avec_jeton_csrf_invalide_refusee(client):
    id_exec = _creer_audit(client)
    _jeton(client, id_exec)
    r = _poster(client, id_exec, action="rejeter", validateur="DPO", csrf_token="faux-jeton")
    assert r.status_code == 400
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"


def test_jeton_csrf_d_une_autre_session_refuse(client):
    id_exec = _creer_audit(client)
    _jeton(client, id_exec)
    autre = app.test_client()
    jeton_autre = _jeton(autre, id_exec)
    r = _poster(client, id_exec, action="rejeter", validateur="DPO", csrf_token=jeton_autre)
    assert r.status_code == 400
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"


def test_decision_sans_session_refusee(client):
    id_exec = _creer_audit(client)
    vierge = app.test_client()   # aucune page d'audit ouverte : pas de jeton de session
    r = _poster(vierge, id_exec, action="rejeter", validateur="DPO", csrf_token="quelconque")
    assert r.status_code == 400
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"


def test_creation_audit_sans_jeton_csrf_refusee(client):
    r = client.post("/auditer", data={"nom": "TriCV", "description": DESCRIPTION})
    assert r.status_code == 400
    assert file_revue.lister() == [] and _pdfs() == []


def test_creation_audit_avec_jeton_csrf_invalide_refusee(client):
    _jeton_creation(client)
    r = client.post("/auditer", data={"nom": "TriCV", "description": DESCRIPTION, "csrf_token": "faux-jeton"})
    assert r.status_code == 400
    assert file_revue.lister() == [] and _pdfs() == []


def test_assistant_sans_jeton_csrf_refuse(client):
    r = client.post("/assistant/auditer", data={"nom": "TriCV", "description": DESCRIPTION})
    assert r.status_code == 400 and "csrf" in r.get_json()["erreur"].lower()
    assert file_revue.lister() == []


def test_assistant_avec_jeton_csrf_invalide_refuse(client):
    _jeton_creation(client, "/assistant")
    r = client.post("/assistant/auditer", data={"nom": "TriCV", "description": DESCRIPTION,
                                                "csrf_token": "faux-jeton"})
    assert r.status_code == 400 and "csrf" in r.get_json()["erreur"].lower()
    assert file_revue.lister() == []


@pytest.mark.parametrize("url", ["/", "/assistant", "/nouveau", "/audits", "/audit/inconnu",
                                 "/audit/inconnu/pdf"])
def test_lecture_seule_refuse_post(client, url):
    assert client.post(url).status_code == 405


@pytest.mark.parametrize("url", ["/auditer", "/assistant/auditer", "/audit/inconnu/decision"])
def test_action_refuse_get(client, url):
    assert client.get(url).status_code == 405


# --- 3. Action invalide : rejet propre, sans décider à la place de l'humain -----------------

@pytest.mark.parametrize("action", ["approuver", "", "VALIDER", "inconnue"])
def test_action_invalide_laisse_l_audit_en_attente(client, action):
    id_exec = _creer_audit(client)
    r = _poster(client, id_exec, action=action, validateur="DPO", csrf_token=_jeton(client, id_exec))
    assert r.status_code == 302
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"
    assert file_revue.obtenir(id_exec)["validateur"] is None
    assert _pdfs() == []
    page = client.get(f"/audit/{id_exec}").get_data(as_text=True)
    assert "Action invalide" in page


def test_validateur_vide_refuse_sans_pdf(client):
    id_exec = _creer_audit(client)
    r = _poster(client, id_exec, action="valider", validateur="   ", csrf_token=_jeton(client, id_exec))
    assert r.status_code == 302
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"
    assert _pdfs() == []


# --- 4. Décision définitive : ni modification, ni réécriture du PDF ---------------------------

def test_validation_avec_jeton_valide_genere_le_pdf(client):
    id_exec = _creer_audit(client)
    r = _poster(client, id_exec, action="valider", validateur="DPO Test",
                csrf_token=_jeton(client, id_exec))
    assert r.status_code == 302
    item = file_revue.obtenir(id_exec)
    assert item["statut"] == "valide" and item["pdf"] == f"AIPD_{id_exec}.pdf"
    assert (config.DOSSIER_RAPPORTS / item["pdf"]).exists()


def test_decision_validee_ne_peut_pas_etre_modifiee_ni_pdf_reecrit(client):
    id_exec = _creer_audit(client)
    jeton = _jeton(client, id_exec)
    r = _poster(client, id_exec, action="valider", validateur="DPO Alice",
                commentaire="OK", csrf_token=jeton)
    assert r.status_code == 302
    item = file_revue.obtenir(id_exec)
    pdf = config.DOSSIER_RAPPORTS / item["pdf"]
    avant = (pdf.read_bytes(), pdf.stat().st_mtime_ns)

    for action, validateur, commentaire in (("rejeter", "DPO Bob", "changement"),
                                            ("valider", "DPO Bob", "nouvelle version")):
        r = _poster(client, id_exec, action=action, validateur=validateur,
                    commentaire=commentaire, csrf_token=jeton)
        assert r.status_code == 302
        courant = file_revue.obtenir(id_exec)
        assert courant["statut"] == "valide"
        assert courant["validateur"] == "DPO Alice"
        assert courant["commentaire"] == "OK"
        assert (pdf.read_bytes(), pdf.stat().st_mtime_ns) == avant


def test_message_decision_deja_enregistree(client):
    id_exec = _creer_audit(client)
    jeton = _jeton(client, id_exec)
    _poster(client, id_exec, action="rejeter", validateur="DPO", csrf_token=jeton)
    r = _poster(client, id_exec, action="valider", validateur="Autre", csrf_token=jeton)
    assert r.status_code == 302
    assert "déjà enregistrée" in client.get(f"/audit/{id_exec}").get_data(as_text=True)
    assert file_revue.obtenir(id_exec)["statut"] == "rejete"
    assert _pdfs() == []


def test_audit_rejete_ne_produit_jamais_de_pdf(client):
    id_exec = _creer_audit(client)
    jeton = _jeton(client, id_exec)
    _poster(client, id_exec, action="rejeter", validateur="DPO", csrf_token=jeton)
    r = _poster(client, id_exec, action="valider", validateur="DPO", csrf_token=jeton)
    assert r.status_code == 302
    assert file_revue.obtenir(id_exec)["statut"] == "rejete"
    assert file_revue.obtenir(id_exec)["pdf"] is None
    assert _pdfs() == []
    assert client.get(f"/audit/{id_exec}/pdf").status_code == 403


def test_decision_sur_audit_inconnu_renvoie_404(client):
    # Le jeton CSRF est vérifié avant l'existence de l'audit : on ouvre d'abord une page valide.
    id_exec = _creer_audit(client)
    jeton = _jeton(client, id_exec)
    r = _poster(client, "inexistant", action="rejeter", validateur="DPO", csrf_token=jeton)
    assert r.status_code == 404


# --- 5. Intégrité PDF : empreinte, incohérence, erreurs d'écriture, concurrence ----------------

def _valider(client, id_exec, validateur="DPO Test", commentaire=""):
    return _poster(client, id_exec, action="valider", validateur=validateur,
                   commentaire=commentaire, csrf_token=_jeton(client, id_exec))


def _residus():
    dossier = config.DOSSIER_RAPPORTS
    if not dossier.exists():
        return []
    return sorted(p.name for p in dossier.iterdir()
                  if p.name.endswith((".stage", ".journal.json", ".bak", ".tmp")))


def test_validation_enregistre_empreinte_et_pdf_conforme(client):
    id_exec = _creer_audit(client)
    r = _valider(client, id_exec)
    assert r.status_code == 302
    item = file_revue.obtenir(id_exec)
    pdf = config.DOSSIER_RAPPORTS / item["pdf"]
    assert len(item["pdf_sha256"]) == 64
    assert hashlib.sha256(pdf.read_bytes()).hexdigest() == item["pdf_sha256"]
    assert pdf.read_bytes().startswith(b"%PDF")
    assert item.get("operation_id") and len(item["operation_id"]) == 32
    assert _residus() == []
    assert client.get(f"/audit/{id_exec}/pdf").status_code == 200


def test_pdf_modifie_ou_absent_est_refuse_sans_etre_servi(client):
    id_exec = _creer_audit(client)
    _valider(client, id_exec)
    item = file_revue.obtenir(id_exec)
    pdf = config.DOSSIER_RAPPORTS / item["pdf"]
    pdf.write_bytes(pdf.read_bytes() + b"\nCONTENU INCOHERENT")

    r = client.get(f"/audit/{id_exec}/pdf")
    assert r.status_code == 409
    assert b"CONTENU INCOHERENT" not in r.data and not r.data.startswith(b"%PDF")
    assert file_revue.obtenir(id_exec) == item      # décision enregistrée intacte

    pdf.unlink()
    r = client.get(f"/audit/{id_exec}/pdf")
    assert r.status_code == 409 and not r.data.startswith(b"%PDF")


def test_erreur_ecriture_json_annule_pdf_et_laisse_en_attente(client, monkeypatch):
    id_exec = _creer_audit(client)

    def _ecrire_en_echec(donnees):
        raise OSError("disque plein simulé")

    monkeypatch.setattr(file_revue, "_ecrire", _ecrire_en_echec)
    r = _valider(client, id_exec)
    assert r.status_code == 302
    item = file_revue.obtenir(id_exec)
    assert item["statut"] == "en_attente" and item["pdf"] is None
    assert _pdfs() == [] and _residus() == []
    assert client.get(f"/audit/{id_exec}/pdf").status_code == 403


def test_erreur_generation_pdf_laisse_en_attente_sans_pdf(client, monkeypatch):
    id_exec = _creer_audit(client)

    def _generation_en_echec(*args, **kwargs):
        raise OSError("génération interrompue")

    monkeypatch.setattr("interface.app.generer_pdf", _generation_en_echec)
    r = _valider(client, id_exec)
    assert r.status_code == 302
    item = file_revue.obtenir(id_exec)
    assert item["statut"] == "en_attente" and item["pdf"] is None
    assert _pdfs() == [] and _residus() == []
    assert client.get(f"/audit/{id_exec}/pdf").status_code == 403


def test_ancien_audit_valide_sans_empreinte_reste_telechargeable(client):
    id_exec = _creer_audit(client)
    pdf = config.DOSSIER_RAPPORTS / f"AIPD_{id_exec}.pdf"
    pdf.write_bytes(b"%PDF-1.4 ancien rapport")
    file_revue.decider(id_exec, "valide", "DPO Ancien", pdf=pdf.name)
    r = client.get(f"/audit/{id_exec}/pdf")
    assert r.status_code == 200 and b"%PDF-1.4 ancien rapport" in r.data


def test_pdf_promu_sans_decision_json_n_est_jamais_servi(client):
    id_exec = _creer_audit(client)
    dossier = config.DOSSIER_RAPPORTS
    dossier.mkdir(parents=True, exist_ok=True)
    op = "a" * 32
    contenu = b"%PDF-1.4 NON VALIDE"
    sha = hashlib.sha256(contenu).hexdigest()
    final = dossier / f"AIPD_{id_exec}.pdf"
    final.write_bytes(contenu)
    journal = dossier / f"AIPD_{id_exec}.{op}.journal.json"
    journal.write_text(json.dumps({
        "version": 1, "operation_id": op, "id_execution": id_exec, "phase": "pdf_promu",
        "fichier_final": final.name, "fichier_stage": f"AIPD_{id_exec}.{op}.stage",
        "fichier_backup": None, "sha256": sha, "statut_cible": "valide",
        "validateur": "DPO", "commentaire": "", "cree_le": "2026-01-01T00:00:00",
    }), encoding="utf-8")

    r = client.get(f"/audit/{id_exec}/pdf")
    assert r.status_code == 403 and not r.data.startswith(b"%PDF")
    assert not final.exists() and not journal.exists()
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"
