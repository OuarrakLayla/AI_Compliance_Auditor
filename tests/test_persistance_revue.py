"""Persistance atomique de la file de revue (reports/file_revue.py).

Vérifie l'écriture via temporaire + os.replace(), la protection contre les
interruptions, la lecture des anciennes données (sans champ de version) et la
cohérence des décisions après relecture. Le vrai fichier n'est jamais touché
(config.FICHIER_REVUE est redirigé vers tmp_path par conftest.py).
Lancement : python -m pytest -q tests/test_persistance_revue.py
"""
import hashlib
import json
import os
import threading

import pytest

import config
from reports import file_revue
from schemas.audit import DescriptionSysteme, EtatAudit


def _etat(id_exec="id0001"):
    return EtatAudit(
        entree=DescriptionSysteme(nom="TriCV",
                                  description="Analyse des CV des candidats pour le recrutement."),
        id_execution=id_exec,
    )


def _brut():
    return json.loads(config.FICHIER_REVUE.read_text(encoding="utf-8"))


def _temporaires():
    return sorted(p.name for p in config.FICHIER_REVUE.parent.glob("*.tmp"))


# --- 1. Écriture atomique : temporaire puis os.replace() -------------------------------------

def test_ecriture_atomique_passe_par_un_temporaire_et_os_replace(monkeypatch):
    appels = []
    vrai_replace = os.replace

    def _replace(src, dst):
        appels.append((str(src), str(dst)))
        vrai_replace(src, dst)

    monkeypatch.setattr(os, "replace", _replace)

    id_exec = file_revue.soumettre(_etat())

    assert len(appels) == 1
    src, dst = appels[0]
    assert dst == str(config.FICHIER_REVUE) and src != dst
    assert os.path.dirname(src) == str(config.FICHIER_REVUE.parent)
    assert src.endswith(".tmp") and not os.path.exists(src)
    assert _temporaires() == []
    assert _brut()[id_exec]["statut"] == "en_attente"


def test_fichier_toujours_json_valide_apres_ecriture():
    id1 = file_revue.soumettre(_etat("id0001"))
    file_revue.decider(id1, "valide", "DPO Alice", "OK", pdf="AIPD_id0001.pdf")
    file_revue.soumettre(_etat("id0002"))

    donnees = _brut()
    assert set(donnees) == {"id0001", "id0002"}
    assert donnees["id0001"]["statut"] == "valide" and donnees["id0002"]["statut"] == "en_attente"
    assert _temporaires() == []


# --- 2. Interruption pendant l'écriture : la cible reste intacte --------------------------------

def test_interruption_avant_remplacement_preserve_le_fichier_existant(monkeypatch):
    id1 = file_revue.soumettre(_etat("id0001"))
    file_revue.decider(id1, "valide", "DPO Alice", "OK", pdf="AIPD_id0001.pdf")
    avant = config.FICHIER_REVUE.read_bytes()

    def _fsync_interrompu(fd):
        raise KeyboardInterrupt("coupure pendant l'écriture")

    monkeypatch.setattr(os, "fsync", _fsync_interrompu)

    with pytest.raises(KeyboardInterrupt):
        file_revue.soumettre(_etat("id0002"))

    assert config.FICHIER_REVUE.read_bytes() == avant
    assert _temporaires() == []
    donnees = _brut()
    assert "id0002" not in donnees and donnees[id1]["statut"] == "valide"


def test_interruption_au_milieu_de_l_ecriture_ne_corrompt_pas_la_cible(monkeypatch):
    id1 = file_revue.soumettre(_etat("id0001"))
    avant = config.FICHIER_REVUE.read_bytes()

    vrai_fdopen = os.fdopen

    class _EcritureCoupee:
        def __init__(self, vrai):
            self.vrai = vrai

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.vrai.close()
            return False

        def write(self, texte):
            self.vrai.write(texte[: len(texte) // 2])     # écriture partielle
            raise OSError("disque plein simulé")

        def flush(self):
            self.vrai.flush()

        def fileno(self):
            return self.vrai.fileno()

    monkeypatch.setattr(os, "fdopen",
                        lambda fd, mode, encoding=None: _EcritureCoupee(vrai_fdopen(fd, mode, encoding=encoding)))

    with pytest.raises(OSError):
        file_revue.soumettre(_etat("id0002"))

    assert config.FICHIER_REVUE.read_bytes() == avant
    assert json.loads(config.FICHIER_REVUE.read_text(encoding="utf-8")) == json.loads(avant.decode("utf-8"))
    assert _temporaires() == []


def test_echec_du_remplacement_preserve_la_cible_et_supprime_le_temporaire(monkeypatch):
    id1 = file_revue.soumettre(_etat("id0001"))
    avant = config.FICHIER_REVUE.read_bytes()

    def _replace_en_echec(src, dst):
        raise PermissionError("fichier verrouillé")

    monkeypatch.setattr(os, "replace", _replace_en_echec)

    with pytest.raises(PermissionError):
        file_revue.soumettre(_etat("id0002"))

    assert config.FICHIER_REVUE.read_bytes() == avant
    assert _temporaires() == []
    assert set(_brut()) == {id1}


def test_temporaire_orphelin_ignore_a_la_lecture():
    id1 = file_revue.soumettre(_etat("id0001"))
    (config.FICHIER_REVUE.parent / "file_revue.json.orphelin.tmp").write_text('{"incomplet": ', encoding="utf-8")

    assert file_revue.obtenir(id1)["statut"] == "en_attente"
    id2 = file_revue.soumettre(_etat("id0002"))
    assert set(_brut()) == {id1, id2}


# --- 3. Anciennes données sans version : lues, modifiables, format conservé ---------------------

def test_anciennes_donnees_sans_champ_de_version_lues_et_modifiables():
    etat = _etat("ancien01")
    ancien = {
        "ancien01": {
            "statut": "en_attente",
            "cree_le": "2026-01-15T10:00:00",
            "etat": etat.model_dump(mode="json"),
            "pdf": None,
            "validateur": None,
            "commentaire": "",
        }
    }
    config.FICHIER_REVUE.write_text(json.dumps(ancien, ensure_ascii=False, indent=1), encoding="utf-8")

    assert file_revue.obtenir("ancien01")["statut"] == "en_attente"
    assert [i for i, _ in file_revue.lister()] == ["ancien01"]
    assert file_revue.etat_de("ancien01") == etat

    file_revue.decider("ancien01", "valide", "DPO Ancien", "relu", pdf="AIPD_ancien01.pdf")

    donnees = _brut()
    assert set(donnees) == {"ancien01"}              # pas de enveloppe {"version", "audits"}
    assert "version" not in donnees and "audits" not in donnees
    assert donnees["ancien01"]["statut"] == "valide"
    assert donnees["ancien01"]["etat"] == etat.model_dump(mode="json")
    assert donnees["ancien01"]["cree_le"] == "2026-01-15T10:00:00"


# --- 4. Préservation des audits existants et cohérence décision / relecture ---------------------

def test_nouvel_audit_preserve_les_audits_existants():
    id1 = file_revue.soumettre(_etat("id0001"))
    file_revue.decider(id1, "valide", "DPO Alice", "OK", pdf="AIPD_id0001.pdf")
    avant_item = _brut()[id1]

    id2 = file_revue.soumettre(_etat("id0002"))

    donnees = _brut()
    assert donnees[id1] == avant_item
    assert donnees[id2]["statut"] == "en_attente"


def test_decision_relue_depuis_le_disque_est_coherente():
    etat = _etat("id0001")
    id1 = file_revue.soumettre(etat)
    assert _brut()[id1]["statut"] == "en_attente" and _brut()[id1]["pdf"] is None

    file_revue.decider(id1, "valide", "DPO Alice", "RAS", pdf="AIPD_id0001.pdf")

    item = file_revue.obtenir(id1)
    assert item["statut"] == "valide" and item["validateur"] == "DPO Alice"
    assert item["commentaire"] == "RAS" and item["pdf"] == "AIPD_id0001.pdf"
    assert item["decide_le"] >= item["cree_le"]
    assert file_revue.etat_de(id1) == etat


def test_decision_deja_enregistree_non_modifiee_sur_disque():
    id1 = file_revue.soumettre(_etat("id0001"))
    file_revue.decider(id1, "rejete", "DPO Alice", "non")
    avant = config.FICHIER_REVUE.read_bytes()

    with pytest.raises(ValueError):
        file_revue.decider(id1, "valide", "DPO Bob", "oui", pdf="AIPD_id0001.pdf")

    assert config.FICHIER_REVUE.read_bytes() == avant
    assert _brut()[id1]["statut"] == "rejete" and _brut()[id1]["pdf"] is None


def test_ecritures_concurrentes_conservent_tous_les_audits():
    ids = [f"id{i:04d}" for i in range(1, 6)]
    erreurs = []

    def _soumettre(id_exec):
        try:
            file_revue.soumettre(_etat(id_exec))
        except Exception as e:      # pragma: no cover - signalé par l'assertion ci-dessous
            erreurs.append(e)

    fils = [threading.Thread(target=_soumettre, args=(i,)) for i in ids]
    for f in fils:
        f.start()
    for f in fils:
        f.join()

    assert erreurs == []
    donnees = _brut()
    assert set(donnees) == set(ids)
    assert all(v["statut"] == "en_attente" for v in donnees.values())
    assert _temporaires() == []


# --- 5. Transaction PDF : journal durable, chemins, récupération et intégrité -------------------

def _dossier():
    dossier = config.DOSSIER_RAPPORTS
    dossier.mkdir(parents=True, exist_ok=True)
    return dossier


def _sha(contenu: bytes) -> str:
    return hashlib.sha256(contenu).hexdigest()


def _stage(id_exec, contenu=b"%PDF-1.4 nouveau"):
    chemin = file_revue.nouveau_fichier_temporaire(id_exec)
    chemin.write_bytes(contenu)
    return chemin


def _journal(dossier, id_exec, op, sha, phase="preparee", backup=False):
    chemin = dossier / f"AIPD_{id_exec}.{op}.journal.json"
    donnees = {
        "version": 1, "operation_id": op, "id_execution": id_exec, "phase": phase,
        "fichier_final": f"AIPD_{id_exec}.pdf",
        "fichier_stage": f"AIPD_{id_exec}.{op}.stage",
        "fichier_backup": f"AIPD_{id_exec}.{op}.bak" if backup else None,
        "sha256": sha, "statut_cible": "valide", "validateur": "DPO", "commentaire": "",
        "cree_le": "2026-01-01T00:00:00",
    }
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=1), encoding="utf-8")
    return chemin


def _maj_decision(id_exec, **champs):
    donnees = _brut()
    donnees[id_exec].update(champs)
    config.FICHIER_REVUE.write_text(json.dumps(donnees, ensure_ascii=False, indent=1), encoding="utf-8")


def _residus(dossier):
    return sorted(p.name for p in dossier.iterdir()
                  if p.name.endswith((".stage", ".journal.json", ".bak", ".tmp")))


def test_validation_transactionnelle_journal_avant_promotion_et_decision(monkeypatch):
    id_exec = file_revue.soumettre(_etat("tx0001"))
    dossier = _dossier()
    stage = _stage(id_exec)
    appels, fsyncs = [], []
    vrai_replace, vrai_fsync = os.replace, os.fsync

    def _replace(src, dst):
        appels.append((str(src), str(dst)))
        vrai_replace(src, dst)

    def _fsync(fd):
        fsyncs.append(fd)
        return vrai_fsync(fd)

    monkeypatch.setattr(os, "replace", _replace)
    monkeypatch.setattr(os, "fsync", _fsync)

    item = file_revue.valider_avec_pdf(id_exec, "DPO Test", "OK", stage)

    destinations = [os.path.basename(dst) for _, dst in appels]
    final = f"AIPD_{id_exec}.pdf"
    idx_final = destinations.index(final)
    idx_journaux = [i for i, nom in enumerate(destinations) if nom.endswith(".journal.json")]
    idx_decision = destinations.index(config.FICHIER_REVUE.name)
    assert idx_journaux and min(idx_journaux) < idx_final < idx_decision
    assert max(idx_journaux) < idx_decision
    assert len(fsyncs) >= 3
    assert item["statut"] == "valide" and item["pdf"] == final
    assert item["pdf_sha256"] == _sha((dossier / final).read_bytes())
    assert (dossier / final).exists() and not stage.exists()
    assert _residus(dossier) == []


def test_fsync_dossier_immediatement_apres_la_promotion_du_pdf(monkeypatch):
    id_exec = file_revue.soumettre(_etat("txfsync"))
    dossier = _dossier().resolve()
    stage = _stage(id_exec)
    evenements = []
    vrai_replace, vrai_fsync_dossier = os.replace, file_revue._fsync_dossier

    def _replace(src, dst):
        vrai_replace(src, dst)
        if str(dst).endswith(f"AIPD_{id_exec}.pdf"):
            evenements.append(("replace_pdf", str(dst)))

    def _fsync_dossier(chemin):
        evenements.append(("fsync_dossier", str(chemin)))
        vrai_fsync_dossier(chemin)

    monkeypatch.setattr(os, "replace", _replace)
    monkeypatch.setattr(file_revue, "_fsync_dossier", _fsync_dossier)

    file_revue.valider_avec_pdf(id_exec, "DPO Test", "", stage)

    idx = next(i for i, (type_, _) in enumerate(evenements) if type_ == "replace_pdf")
    assert evenements[idx + 1] == ("fsync_dossier", str(dossier))


def test_echec_ecriture_decision_restaure_ancien_pdf_et_nettoie(monkeypatch):
    id_exec = file_revue.soumettre(_etat("tx0002"))
    dossier = _dossier()
    final = dossier / f"AIPD_{id_exec}.pdf"
    final.write_bytes(b"%PDF-1.4 ANCIEN")
    stage = _stage(id_exec, b"%PDF-1.4 NOUVEAU")

    def _ecrire_en_echec(donnees):
        raise OSError("disque plein simulé")

    monkeypatch.setattr(file_revue, "_ecrire", _ecrire_en_echec)
    with pytest.raises(OSError):
        file_revue.valider_avec_pdf(id_exec, "DPO Test", "", stage)

    assert final.read_bytes() == b"%PDF-1.4 ANCIEN"
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"
    assert _residus(dossier) == []


@pytest.mark.parametrize("cible", ["../evil.pdf", "sous/evil.pdf", "evil.txt", "..\\evil.pdf", ""])
def test_chemins_pdf_invalides_rejetes(cible):
    id_exec = file_revue.soumettre(_etat("tx0003"))
    with pytest.raises(ValueError):
        file_revue.decider(id_exec, "valide", "DPO", pdf=cible)
    with pytest.raises(ValueError):
        file_revue.nouveau_fichier_temporaire("../" + id_exec)
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"


def test_fichier_temporaire_hors_dossier_ou_mal_nomme_rejete():
    id_exec = file_revue.soumettre(_etat("tx0004"))
    dehors = config.FICHIER_REVUE.parent / "dehors.stage"
    dehors.write_bytes(b"%PDF-1.4 x")
    with pytest.raises(ValueError):
        file_revue.valider_avec_pdf(id_exec, "DPO", "", dehors)

    dossier = _dossier()
    mal_nomme = dossier / "mauvais.stage"
    mal_nomme.write_bytes(b"%PDF-1.4 x")
    with pytest.raises(ValueError):
        file_revue.valider_avec_pdf(id_exec, "DPO", "", mal_nomme)

    autre_id = _stage("autre_audit", b"%PDF-1.4 x")
    with pytest.raises(ValueError):
        file_revue.valider_avec_pdf(id_exec, "DPO", "", autre_id)
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"


def test_journaux_corrompus_ignores_sans_toucher_aux_fichiers():
    id_exec = file_revue.soumettre(_etat("tx0005"))
    dossier = _dossier()
    final = dossier / f"AIPD_{id_exec}.pdf"
    final.write_bytes(b"%PDF-1.4 ANCIEN")
    stage = _stage(id_exec, b"%PDF-1.4 NOUVEAU")
    op1, op2 = "1" * 32, "2" * 32
    corrompu = dossier / f"AIPD_{id_exec}.{op1}.journal.json"
    corrompu.write_text('{"incomplet": ', encoding="utf-8")
    invalide = dossier / f"AIPD_{id_exec}.{op2}.journal.json"
    invalide.write_text(json.dumps({
        "version": 1, "operation_id": op2, "id_execution": id_exec, "phase": "pdf_promu",
        "fichier_final": "../evil.pdf", "fichier_stage": f"AIPD_{id_exec}.{op2}.stage",
        "fichier_backup": None, "sha256": _sha(b"%PDF-1.4 NOUVEAU"),
    }), encoding="utf-8")

    assert file_revue.recuperer_transactions() == 0
    assert final.read_bytes() == b"%PDF-1.4 ANCIEN"
    assert stage.exists() and corrompu.exists() and invalide.exists()
    with pytest.raises(PermissionError):
        file_revue.verifier_pdf(id_exec)


def test_arret_avant_promotion_nettoie_stage_et_journal():
    id_exec = file_revue.soumettre(_etat("tx0006"))
    dossier = _dossier()
    op = "a" * 32
    contenu = b"%PDF-1.4 nouveau"
    stage = dossier / f"AIPD_{id_exec}.{op}.stage"
    stage.write_bytes(contenu)
    journal = _journal(dossier, id_exec, op, _sha(contenu), phase="preparee")

    assert file_revue.recuperer_transactions() == 1
    assert not stage.exists() and not journal.exists()
    assert not (dossier / f"AIPD_{id_exec}.pdf").exists()
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"
    assert _residus(dossier) == []


def test_arret_entre_promotion_et_json_retire_le_pdf_non_valide():
    id_exec = file_revue.soumettre(_etat("tx0007"))
    dossier = _dossier()
    op = "b" * 32
    contenu = b"%PDF-1.4 nouveau"
    final = dossier / f"AIPD_{id_exec}.pdf"
    final.write_bytes(contenu)
    journal = _journal(dossier, id_exec, op, _sha(contenu), phase="pdf_promu")

    assert file_revue.recuperer_transactions() == 1
    assert not final.exists() and not journal.exists()
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"
    with pytest.raises(PermissionError):
        file_revue.verifier_pdf(id_exec)


def test_arret_entre_promotion_et_json_restaure_la_sauvegarde():
    id_exec = file_revue.soumettre(_etat("tx0008"))
    dossier = _dossier()
    op = "c" * 32
    contenu = b"%PDF-1.4 NOUVEAU"
    final = dossier / f"AIPD_{id_exec}.pdf"
    backup = dossier / f"AIPD_{id_exec}.{op}.bak"
    final.write_bytes(contenu)
    backup.write_bytes(b"%PDF-1.4 ANCIEN")
    journal = _journal(dossier, id_exec, op, _sha(contenu), phase="pdf_promu", backup=True)

    assert file_revue.recuperer_transactions() == 1
    assert final.read_bytes() == b"%PDF-1.4 ANCIEN"
    assert not backup.exists() and not journal.exists()
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"


def test_arret_apres_json_conserve_le_pdf_valide_et_nettoie_les_residus():
    id_exec = file_revue.soumettre(_etat("tx0009"))
    dossier = _dossier()
    op = "d" * 32
    contenu = b"%PDF-1.4 VALIDE"
    final = dossier / f"AIPD_{id_exec}.pdf"
    backup = dossier / f"AIPD_{id_exec}.{op}.bak"
    stage = dossier / f"AIPD_{id_exec}.{op}.stage"
    final.write_bytes(contenu)
    backup.write_bytes(b"%PDF-1.4 ANCIEN")
    stage.write_bytes(contenu)
    journal = _journal(dossier, id_exec, op, _sha(contenu), phase="pdf_promu", backup=True)
    _maj_decision(id_exec, statut="valide", validateur="DPO Test", commentaire="",
                  pdf=final.name, pdf_sha256=_sha(contenu), operation_id=op,
                  decide_le="2026-01-01T00:00:01")

    assert file_revue.recuperer_transactions() == 1
    assert final.read_bytes() == contenu
    assert not backup.exists() and not stage.exists() and not journal.exists()
    item, chemin = file_revue.verifier_pdf(id_exec)
    assert item["statut"] == "valide" and chemin == final.resolve()


def test_decision_valide_mais_pdf_modifie_ou_absent_est_refuse():
    id_exec = file_revue.soumettre(_etat("tx0010"))
    dossier = _dossier()
    contenu = b"%PDF-1.4 CONFORME"
    final = dossier / f"AIPD_{id_exec}.pdf"
    final.write_bytes(contenu)
    file_revue.decider(id_exec, "valide", "DPO", pdf=final.name, pdf_sha256=_sha(contenu))
    _, chemin = file_revue.verifier_pdf(id_exec)
    assert chemin == final.resolve()

    final.write_bytes(b"%PDF-1.4 MODIFIE")
    with pytest.raises(file_revue.PdfIndisponible):
        file_revue.verifier_pdf(id_exec)
    final.unlink()
    with pytest.raises(file_revue.PdfIndisponible):
        file_revue.verifier_pdf(id_exec)


def test_ancien_audit_sans_empreinte_lisible_mais_chemin_invalide_refuse():
    id_exec = file_revue.soumettre(_etat("legacy01"))
    dossier = _dossier()
    final = dossier / f"AIPD_{id_exec}.pdf"
    final.write_bytes(b"%PDF-1.4 ancien")
    file_revue.decider(id_exec, "valide", "DPO Ancien", pdf=final.name)

    item, chemin = file_revue.verifier_pdf(id_exec)
    assert "pdf_sha256" not in item and chemin == final.resolve()

    _maj_decision(id_exec, pdf="../secret.pdf")
    with pytest.raises(file_revue.PdfIndisponible):
        file_revue.verifier_pdf(id_exec)


def test_validations_concurrentes_une_seule_decision_et_pdf_coherent():
    id_exec = file_revue.soumettre(_etat("tx0011"))
    dossier = _dossier()
    stages = [_stage(id_exec, f"%PDF-1.4 VERSION {i}".encode()) for i in range(4)]
    barriere = threading.Barrier(len(stages))
    succes, erreurs, verrou = [], [], threading.Lock()

    def _travail(stage):
        barriere.wait()
        try:
            item = file_revue.valider_avec_pdf(id_exec, "DPO", "", stage)
            with verrou:
                succes.append(item)
        except Exception as err:      # pragma: no cover - vérifié ci-dessous
            with verrou:
                erreurs.append(err)

    fils = [threading.Thread(target=_travail, args=(s,)) for s in stages]
    for f in fils:
        f.start()
    for f in fils:
        f.join()

    assert len(succes) == 1 and len(erreurs) == len(stages) - 1
    assert all(isinstance(e, ValueError) for e in erreurs)
    item = file_revue.obtenir(id_exec)
    final = dossier / item["pdf"]
    assert item["statut"] == "valide"
    assert _sha(final.read_bytes()) == item["pdf_sha256"]
    assert item["pdf_sha256"] in {_sha(f"%PDF-1.4 VERSION {i}".encode()) for i in range(4)}
    assert not any(p.name.endswith((".journal.json", ".bak")) for p in dossier.iterdir())


def test_stage_orphelin_ancien_nettoye_uniquement_a_la_demande():
    dossier = _dossier()
    ancien = dossier / f"AIPD_orphelin.{'e' * 32}.stage"
    recent = dossier / f"AIPD_recent.{'f' * 32}.stage"
    ancien.write_bytes(b"%PDF-1.4 orphelin")
    recent.write_bytes(b"%PDF-1.4 recent")
    vieux = os.path.getmtime(ancien) - 7200
    os.utime(ancien, (vieux, vieux))

    assert file_revue.recuperer_transactions() == 0
    assert ancien.exists() and recent.exists()
    file_revue.recuperer_transactions(nettoyer_orphelins=True)
    assert not ancien.exists() and recent.exists()
