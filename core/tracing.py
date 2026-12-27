"""Traces d'exécution au format JSON Lines (Chapitre 1, §7.5).

Chaque étape écrit : horodatage, étape, modèle/outil, entrée, sortie, tokens.
"""
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import config


def _dossier() -> Path:
    # Lu à chaque appel : un test peut rediriger config.DOSSIER_TRACES vers tmp_path.
    return Path(config.DOSSIER_TRACES)


def _serialiser(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    return obj


def tracer(id_execution: str, etape: str, composant: str, entree: Any, sortie: Any,
           tokens: int = 0, duree_s: float = 0.0, statut: str = "ok") -> None:
    if not id_execution:
        return
    ligne = {
        "horodatage": datetime.now().isoformat(timespec="seconds"),
        "etape": etape,
        "composant": composant,
        "statut": statut,
        "duree_s": round(duree_s, 3),
        "tokens": tokens,
        "entree": _serialiser(entree),
        "sortie": _serialiser(sortie),
    }
    dossier = _dossier()
    dossier.mkdir(parents=True, exist_ok=True)
    with open(dossier / f"{id_execution}.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(ligne, ensure_ascii=False, default=str) + "\n")


class Chrono:
    def __enter__(self):
        self.t0 = time.perf_counter()
        return self

    def __exit__(self, *exc):
        self.duree = time.perf_counter() - self.t0


def lire_traces(id_execution: str) -> list[dict]:
    chemin = _dossier() / f"{id_execution}.jsonl"
    if not chemin.exists():
        return []
    with open(chemin, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]
