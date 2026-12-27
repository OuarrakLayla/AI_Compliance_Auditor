"""File de revue humaine (Human-in-the-loop, Chapitre 1 §5.2).

Chaque audit est inséré au statut "en_attente". Seul un humain le fait passer à
"valide" ou "rejete". Le PDF n'est généré que pour un audit validé :
l'autorisation d'agir est séparée de la capacité de rédiger.

Format du fichier : objet JSON {id_execution: audit}, sans champ de version
(les fichiers existants restent lisibles tels quels). Écriture atomique :
fichier temporaire dans le même dossier puis os.replace().

Validation avec PDF : le PDF est d'abord écrit dans un fichier temporaire unique
(`.stage`), son empreinte SHA-256 est calculée, un journal d'intention durable est
écrit, puis le PDF est promu par os.replace() avant l'écriture atomique de la
décision JSON (qui contient l'empreinte). La récupération (`recuperer_transactions`)
rejoue ou annule les transactions incomplètes afin qu'un PDF incohérent avec la
décision enregistrée ne soit jamais servi.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

import config
from schemas.audit import EtatAudit

Statut = Literal["en_attente", "valide", "rejete"]
_verrou = threading.Lock()

_ID_SUR = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_NOM_SUR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,200}$")
_NOM_PDF_SUR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,200}\.pdf$")
_OP_SUR = re.compile(r"^[0-9a-f]{32}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_STAGE_ORPHELINE = re.compile(r"^AIPD_[A-Za-z0-9_-]+\.[0-9a-f]{32}\.stage$")


class PdfIndisponible(Exception):
    """PDF absent ou incohérent avec la décision enregistrée."""


def _nom_sur(nom: object) -> bool:
    return isinstance(nom, str) and bool(_NOM_SUR.fullmatch(nom)) and ".." not in nom


def _id_sur(id_exec: object) -> bool:
    return isinstance(id_exec, str) and bool(_ID_SUR.fullmatch(id_exec))


def _nom_pdf_sur(nom: object) -> bool:
    return isinstance(nom, str) and bool(_NOM_PDF_SUR.fullmatch(nom)) and ".." not in nom


def _dossier_rapports(creer: bool = True) -> Path:
    dossier = Path(config.DOSSIER_RAPPORTS)
    if creer:
        dossier.mkdir(parents=True, exist_ok=True)
    return dossier.resolve()


def _chemin_dans_dossier(dossier: Path, nom: str) -> Path:
    if not _nom_sur(nom):
        raise ValueError(f"Nom de fichier invalide : {nom!r}")
    chemin = (dossier / nom).resolve()
    if chemin.parent != dossier:
        raise ValueError(f"Chemin hors du dossier des rapports : {nom!r}")
    return chemin


def _resoudre_dans_dossier(dossier: Path, cible: Path | str) -> Path:
    chemin = Path(cible)
    if ".." in chemin.parts:
        raise ValueError(f"Chemin invalide (remontée de dossier interdite) : {cible!r}")
    if not _nom_sur(chemin.name):
        raise ValueError(f"Nom de fichier invalide : {chemin.name!r}")
    if not chemin.is_absolute() and str(chemin) != chemin.name:
        raise ValueError(f"Chemin relatif non autorisé : {cible!r}")
    resolu = chemin.resolve()
    if resolu.parent != dossier:
        raise ValueError(f"Chemin hors du dossier des rapports : {cible!r}")
    return resolu


def _sha256_fichier(chemin: Path) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloc)
    return h.hexdigest()


def _fsync_dossier(dossier: Path) -> None:
    """Rend durable l'entrée de dossier après un os.replace/unlink (best effort selon OS)."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
        except ImportError:
            return
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            create_file = kernel32.CreateFileW
            create_file.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                    wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                                    wintypes.HANDLE]
            create_file.restype = wintypes.HANDLE
            flush = kernel32.FlushFileBuffers
            flush.argtypes = [wintypes.HANDLE]
            flush.restype = wintypes.BOOL
            close = kernel32.CloseHandle
            close.argtypes = [wintypes.HANDLE]
            close.restype = wintypes.BOOL
            handle = create_file(str(dossier), 0x40000000, 0x7, None, 3, 0x02000000, None)
            if handle in (None, ctypes.c_void_p(-1).value):
                return
            try:
                flush(handle)
            finally:
                close(handle)
        except OSError:
            return
        return
    try:
        fd = os.open(str(dossier), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


def _supprimer_silencieux(chemin: Path | None) -> bool:
    if chemin is None:
        return True
    try:
        chemin.unlink()
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False


def _lire() -> dict:
    if not config.FICHIER_REVUE.exists():
        return {}
    return json.loads(config.FICHIER_REVUE.read_text(encoding="utf-8"))


def _ecrire_texte_atomique(cible: Path, contenu: str) -> None:
    """Écriture atomique : temporaire dans le même dossier, fsync, puis os.replace()."""
    cible.parent.mkdir(parents=True, exist_ok=True)
    fd, temporaire = tempfile.mkstemp(dir=cible.parent, prefix=cible.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fichier:
            fichier.write(contenu)
            fichier.flush()
            os.fsync(fichier.fileno())
        os.replace(temporaire, cible)
        _fsync_dossier(cible.parent)
    except BaseException:
        try:
            os.unlink(temporaire)
        except OSError:
            pass
        raise


def _ecrire(donnees: dict) -> None:
    """Écriture atomique de la file de revue (temporaire, fsync, os.replace)."""
    _ecrire_texte_atomique(config.FICHIER_REVUE,
                           json.dumps(donnees, ensure_ascii=False, indent=1))


def _ecrire_journal(chemin: Path, contenu: dict) -> None:
    _ecrire_texte_atomique(chemin, json.dumps(contenu, ensure_ascii=False, indent=1))


def _journal_valide(brut: object) -> dict | None:
    """Valide strictement un journal d'intention ; retourne None si corrompu ou suspect."""
    if not isinstance(brut, dict) or brut.get("version") != 1:
        return None
    id_exec, op = brut.get("id_execution"), brut.get("operation_id")
    if not _id_sur(id_exec) or not isinstance(op, str) or not _OP_SUR.fullmatch(op):
        return None
    final = brut.get("fichier_final")
    stage = f"AIPD_{id_exec}.{op}.stage"
    backup = f"AIPD_{id_exec}.{op}.bak"
    if final != f"AIPD_{id_exec}.pdf" or not _nom_pdf_sur(final):
        return None
    if brut.get("fichier_stage") != stage or not _nom_sur(stage):
        return None
    if brut.get("fichier_backup") not in (None, backup):
        return None
    sha = brut.get("sha256")
    if not isinstance(sha, str) or not _SHA256.fullmatch(sha):
        return None
    if brut.get("phase") not in ("preparee", "pdf_promu"):
        return None
    return brut


def _reconcilier_locked() -> int:
    """Récupère les transactions PDF incomplètes (idempotent, sous _verrou).

    - avant promotion : le temporaire et le journal sont nettoyés, une sauvegarde
      éventuelle est restaurée, la décision reste inchangée ;
    - après promotion mais avant écriture JSON : le PDF promu (jamais validé) est retiré,
      la sauvegarde éventuelle est restaurée ;
    - après écriture JSON : le journal, le temporaire et la sauvegarde sont nettoyés ;
    - journal corrompu ou chemin invalide : rien n'est touché ;
    - décision valide mais PDF absent ou d'empreinte différente : aucun fichier n'est servi.
    """
    dossier = _dossier_rapports(creer=False)
    if not dossier.exists() or not dossier.is_dir():
        return 0
    try:
        journaux = sorted(dossier.glob("AIPD_*.journal.json"))
    except OSError:
        return 0
    traites = 0
    for journal in journaux:
        try:
            brut = json.loads(journal.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        j = _journal_valide(brut)
        if j is None:
            continue
        id_exec, op = j["id_execution"], j["operation_id"]
        if journal.name != f"AIPD_{id_exec}.{op}.journal.json":
            continue
        try:
            final = _chemin_dans_dossier(dossier, j["fichier_final"])
            stage = _chemin_dans_dossier(dossier, j["fichier_stage"])
            backup = (_chemin_dans_dossier(dossier, j["fichier_backup"])
                      if j.get("fichier_backup") else None)
            decisions = _lire()
        except (OSError, ValueError):
            continue
        traites += 1
        item = decisions.get(id_exec)
        decision_pointe = (isinstance(item, dict) and item.get("statut") == "valide"
                           and item.get("pdf") == final.name)

        if decision_pointe:
            attendu = item.get("pdf_sha256")
            final_conforme = False
            if final.exists():
                try:
                    final_conforme = _sha256_fichier(final) == j["sha256"]
                except OSError:
                    final_conforme = False
            if final_conforme and (attendu is None or attendu == j["sha256"]):
                # Décision et PDF cohérents : nettoyage des résidus de transaction.
                if backup is not None:
                    _supprimer_silencieux(backup)
                _supprimer_silencieux(stage)
                _supprimer_silencieux(journal)
                _fsync_dossier(dossier)
                continue
            if (not final.exists() and stage.exists()
                    and (attendu is None or attendu == j["sha256"])):
                try:
                    if _sha256_fichier(stage) == j["sha256"]:
                        os.replace(stage, final)
                        _fsync_dossier(dossier)
                        if backup is not None:
                            _supprimer_silencieux(backup)
                        _supprimer_silencieux(journal)
                        _fsync_dossier(dossier)
                        continue
                except OSError:
                    pass
            # Décision valide mais PDF absent ou incohérent : on ne touche à aucun fichier,
            # le téléchargement sera refusé par verifier_pdf().
            continue

        # Transaction non validée par la décision JSON : retirer le PDF promu s'il correspond
        # exactement à l'empreinte du journal, puis restaurer la sauvegarde éventuelle.
        if final.exists():
            try:
                if _sha256_fichier(final) == j["sha256"]:
                    _supprimer_silencieux(final)
            except OSError:
                pass
        restauration_ok = True
        if backup is not None and backup.exists():
            if not final.exists():
                try:
                    os.replace(backup, final)
                    _fsync_dossier(dossier)
                except OSError:
                    restauration_ok = False
            else:
                _supprimer_silencieux(backup)
        _supprimer_silencieux(stage)
        if restauration_ok:
            _supprimer_silencieux(journal)
        _fsync_dossier(dossier)
    return traites


def _nettoyer_stages_orphelins_locked(dossier: Path, age_minimum_s: float = 3600.0) -> int:
    """Supprime les temporaires `.stage` manifestement abandonnés (sans journal, assez anciens)."""
    try:
        journaux = list(dossier.glob("AIPD_*.journal.json"))
    except OSError:
        return 0
    references = set()
    for journal in journaux:
        try:
            j = _journal_valide(json.loads(journal.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
        if j is not None:
            references.add(j["fichier_stage"])
    maintenant = time.time()
    supprimes = 0
    try:
        stages = list(dossier.glob("AIPD_*.stage"))
    except OSError:
        return 0
    for stage in stages:
        if not _STAGE_ORPHELINE.fullmatch(stage.name) or stage.name in references:
            continue
        try:
            if maintenant - stage.stat().st_mtime < age_minimum_s:
                continue
        except OSError:
            continue
        if _supprimer_silencieux(stage):
            supprimes += 1
    if supprimes:
        _fsync_dossier(dossier)
    return supprimes


def recuperer_transactions(nettoyer_orphelins: bool = False) -> int:
    """Récupération publique, appelée au démarrage, avant décision et avant téléchargement."""
    with _verrou:
        traites = _reconcilier_locked()
        if nettoyer_orphelins:
            dossier = _dossier_rapports(creer=False)
            if dossier.exists() and dossier.is_dir():
                _nettoyer_stages_orphelins_locked(dossier)
        return traites


def soumettre(etat: EtatAudit) -> str:
    with _verrou:
        d = _lire()
        d[etat.id_execution] = {"statut": "en_attente", "cree_le": datetime.now().isoformat(timespec="seconds"),
                                "etat": etat.model_dump(mode="json"), "pdf": None, "validateur": None,
                                "commentaire": ""}
        _ecrire(d)
    return etat.id_execution


def obtenir(id_exec: str) -> Optional[dict]:
    return _lire().get(id_exec)


def etat_de(id_exec: str) -> Optional[EtatAudit]:
    item = obtenir(id_exec)
    return EtatAudit.model_validate(item["etat"]) if item else None


def lister() -> list[tuple[str, dict]]:
    return sorted(_lire().items(), key=lambda kv: kv[1]["cree_le"], reverse=True)


def nouveau_fichier_temporaire(id_exec: str) -> Path:
    """Réserve un chemin temporaire unique (`.stage`) dans le dossier des rapports."""
    if not _id_sur(id_exec):
        raise ValueError("Identifiant d'audit invalide pour un fichier de rapport.")
    dossier = _dossier_rapports()
    for _ in range(5):
        nom = f"AIPD_{id_exec}.{uuid.uuid4().hex}.stage"
        chemin = _chemin_dans_dossier(dossier, nom)
        if not chemin.exists():
            return chemin
    raise OSError("Impossible de réserver un fichier temporaire unique.")


def valider_avec_pdf(id_exec: str, validateur: str, commentaire: str = "",
                     pdf_temporaire: Path | str | None = None, sha256: str | None = None) -> dict:
    """Valide un audit et promeut son PDF de façon transactionnelle (journal durable).

    Le PDF temporaire doit être un `.stage` du dossier des rapports. La décision JSON n'est
    écrite qu'après promotion du PDF ; en cas d'échec, le PDF promu est retiré et une
    éventuelle sauvegarde est restaurée. Retourne l'audit validé relu.
    """
    if not _id_sur(id_exec):
        raise ValueError("Identifiant d'audit invalide.")
    if not (validateur or "").strip():
        raise ValueError("Le nom du validateur est obligatoire.")
    if pdf_temporaire is None:
        raise ValueError("Fichier PDF temporaire requis pour valider un audit.")
    if sha256 is not None and (not isinstance(sha256, str) or not _SHA256.fullmatch(sha256)):
        raise ValueError("Empreinte SHA-256 invalide.")

    with _verrou:
        _reconcilier_locked()
        dossier = _dossier_rapports()
        stage = _resoudre_dans_dossier(dossier, pdf_temporaire)
        final = _chemin_dans_dossier(dossier, f"AIPD_{id_exec}.pdf")
        if stage == final:
            raise ValueError("Le PDF temporaire ne peut pas être le fichier final.")
        motif = re.fullmatch(rf"AIPD_{re.escape(id_exec)}\.([0-9a-f]{{32}})\.stage", stage.name)
        if motif is None:
            raise ValueError("Nom du fichier temporaire PDF invalide.")
        if not stage.is_file():
            raise FileNotFoundError("Fichier PDF temporaire introuvable.")
        empreinte = _sha256_fichier(stage)
        if sha256 is not None and empreinte != sha256:
            raise ValueError("Empreinte SHA-256 du PDF temporaire incohérente.")
        d = _lire()
        if id_exec not in d:
            raise KeyError(id_exec)
        if d[id_exec].get("statut") != "en_attente":
            raise ValueError("Cet audit a déjà été traité.")

        op_id = motif.group(1)
        journal = _chemin_dans_dossier(dossier, f"AIPD_{id_exec}.{op_id}.journal.json")
        backup = _chemin_dans_dossier(dossier, f"AIPD_{id_exec}.{op_id}.bak")
        if journal.exists() or backup.exists():
            raise OSError("Fichier de transaction déjà présent pour cette opération.")
        final_existait = final.exists()
        contenu_journal = {
            "version": 1,
            "operation_id": op_id,
            "id_execution": id_exec,
            "phase": "preparee",
            "fichier_final": final.name,
            "fichier_stage": stage.name,
            "fichier_backup": backup.name if final_existait else None,
            "sha256": empreinte,
            "statut_cible": "valide",
            "validateur": validateur,
            "commentaire": commentaire,
            "cree_le": datetime.now().isoformat(timespec="seconds"),
        }
        _ecrire_journal(journal, contenu_journal)
        backup_deplace = False
        pdf_promu = False
        try:
            if final_existait:
                os.replace(final, backup)
                backup_deplace = True
                _fsync_dossier(dossier)
            os.replace(stage, final)
            pdf_promu = True
            _fsync_dossier(dossier)
            contenu_journal["phase"] = "pdf_promu"
            _ecrire_journal(journal, contenu_journal)
            d[id_exec].update(statut="valide", validateur=validateur, commentaire=commentaire,
                              pdf=final.name, pdf_sha256=empreinte, operation_id=op_id,
                              decide_le=datetime.now().isoformat(timespec="seconds"))
            _ecrire(d)
        except BaseException:
            rollback_ok = True
            if pdf_promu and final.exists():
                if not _supprimer_silencieux(final):
                    rollback_ok = False
            if backup_deplace and backup.exists():
                if not final.exists():
                    try:
                        os.replace(backup, final)
                        _fsync_dossier(dossier)
                    except OSError:
                        rollback_ok = False
            if rollback_ok:
                _supprimer_silencieux(journal)
                _fsync_dossier(dossier)
            raise

        _supprimer_silencieux(journal)
        if backup.exists():
            _supprimer_silencieux(backup)
        _supprimer_silencieux(stage)
        _fsync_dossier(dossier)
        return dict(d[id_exec])


def decider(id_exec: str, statut: Statut, validateur: str, commentaire: str = "", pdf: str | None = None,
            pdf_sha256: str | None = None) -> None:
    """Décision humaine explicite : statut valide/rejete, validateur identifié, PDF seulement si validé."""
    if statut not in ("valide", "rejete"):
        raise ValueError(f"Statut de décision invalide : {statut!r}")
    if not (validateur or "").strip():
        raise ValueError("Le nom du validateur est obligatoire.")
    if statut == "rejete" and (pdf or pdf_sha256):
        raise ValueError("Un audit rejeté ne produit pas de PDF.")
    if pdf is not None and not _nom_pdf_sur(pdf):
        raise ValueError("Nom de fichier PDF invalide.")
    if pdf_sha256 is not None and (not isinstance(pdf_sha256, str) or not _SHA256.fullmatch(pdf_sha256)):
        raise ValueError("Empreinte SHA-256 invalide.")
    with _verrou:
        _reconcilier_locked()
        d = _lire()
        if id_exec not in d:
            raise KeyError(id_exec)
        if d[id_exec]["statut"] != "en_attente":
            raise ValueError("Cet audit a déjà été traité.")
        maj = dict(statut=statut, validateur=validateur, commentaire=commentaire, pdf=pdf,
                   decide_le=datetime.now().isoformat(timespec="seconds"))
        if pdf_sha256 is not None:
            maj["pdf_sha256"] = pdf_sha256
        d[id_exec].update(maj)
        _ecrire(d)


def verifier_pdf(id_exec: str) -> tuple[dict, Path]:
    """Récupère puis vérifie que le PDF est cohérent avec la décision enregistrée.

    - audit inconnu : KeyError ;
    - audit non validé ou sans PDF : PermissionError ;
    - chemin invalide, fichier absent ou empreinte différente : PdfIndisponible.
    Les anciens audits valides sans `pdf_sha256` restent lisibles si le nom est sûr et le
    fichier présent.
    """
    if not _id_sur(id_exec):
        raise KeyError(id_exec)
    with _verrou:
        _reconcilier_locked()
        d = _lire()
        if id_exec not in d:
            raise KeyError(id_exec)
        item = d[id_exec]
        if item.get("statut") != "valide" or not item.get("pdf"):
            raise PermissionError("PDF disponible uniquement après validation humaine.")
        pdf = item["pdf"]
        if not _nom_pdf_sur(pdf):
            raise PdfIndisponible("Nom de fichier PDF invalide.")
        dossier = _dossier_rapports(creer=False)
        if not dossier.exists() or not dossier.is_dir():
            raise PdfIndisponible("Dossier des rapports introuvable.")
        try:
            chemin = _chemin_dans_dossier(dossier, pdf)
        except ValueError as err:
            raise PdfIndisponible(str(err)) from err
        if not chemin.is_file():
            raise PdfIndisponible("PDF absent du dossier des rapports.")
        attendu = item.get("pdf_sha256")
        if attendu is not None:
            if not isinstance(attendu, str) or not _SHA256.fullmatch(attendu):
                raise PdfIndisponible("Empreinte enregistrée invalide.")
            try:
                if _sha256_fichier(chemin) != attendu:
                    raise PdfIndisponible("PDF incohérent avec l'empreinte de la décision enregistrée.")
            except OSError as err:
                raise PdfIndisponible("PDF illisible.") from err
        return item, chemin
