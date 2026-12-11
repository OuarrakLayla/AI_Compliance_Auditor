"""File de revue humaine (Human-in-the-loop, Chapitre 1 §5.2).

Chaque audit est inséré au statut "en_attente". Seul un humain le fait passer à
"valide" ou "rejete". Le PDF n'est généré que pour un audit validé :
l'autorisation d'agir est séparée de la capacité de rédiger.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from typing import Literal, Optional

import config
from schemas.audit import EtatAudit

Statut = Literal["en_attente", "valide", "rejete"]
_verrou = threading.Lock()


def _lire() -> dict:
    if not config.FICHIER_REVUE.exists():
        return {}
    return json.loads(config.FICHIER_REVUE.read_text(encoding="utf-8"))


def _ecrire(donnees: dict) -> None:
    config.FICHIER_REVUE.write_text(json.dumps(donnees, ensure_ascii=False, indent=1), encoding="utf-8")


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


def decider(id_exec: str, statut: Statut, validateur: str, commentaire: str = "", pdf: str | None = None) -> None:
    """Décision humaine explicite : statut valide/rejete, validateur identifié, PDF seulement si validé."""
    if statut not in ("valide", "rejete"):
        raise ValueError(f"Statut de décision invalide : {statut!r}")
    if not (validateur or "").strip():
        raise ValueError("Le nom du validateur est obligatoire.")
    if statut == "rejete" and pdf:
        raise ValueError("Un audit rejeté ne produit pas de PDF.")
    with _verrou:
        d = _lire()
        if id_exec not in d:
            raise KeyError(id_exec)
        if d[id_exec]["statut"] != "en_attente":
            raise ValueError("Cet audit a déjà été traité.")
        d[id_exec].update(statut=statut, validateur=validateur, commentaire=commentaire, pdf=pdf,
                          decide_le=datetime.now().isoformat(timespec="seconds"))
        _ecrire(d)