
"""Recherche hybride BM25 + vectorielle pour le RAG juridique."""

from __future__ import annotations

import math
import re
import unicodedata
import warnings
from collections import Counter
from functools import lru_cache
from pathlib import Path

import config
from rag.corpus import articles_connus, charger_corpus
from schemas.audit import Extrait


_MOTS_VIDES = set("""le la les de des du un une et ou a au aux en pour par sur dans est sont
qui que quoi ce cette ces son sa ses leur leurs il elle ils elles ne pas plus
avec sans etre ete d l s qu y lorsqu lorsque notamment article paragraphe""".split())


def _normaliser(texte: str) -> list[str]:
    t = unicodedata.normalize("NFD", texte.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return [
        m for m in re.findall(r"[a-z0-9]+", t)
        if m not in _MOTS_VIDES and len(m) > 1
    ]


class _BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.docs = docs
        self.k1 = k1
        self.b = b
        self.n = len(docs)
        self.avgdl = sum(map(len, docs)) / max(self.n, 1)

        df = Counter(m for d in docs for m in set(d))
        self.idf = {
            m: math.log(1 + (self.n - f + 0.5) / (f + 0.5))
            for m, f in df.items()
        }
        self.tf = [Counter(d) for d in docs]

    def score(self, requete: list[str], i: int) -> float:
        s = 0.0
        dl = len(self.docs[i])

        for m in requete:
            f = self.tf[i].get(m, 0)
            if f:
                s += self.idf[m] * f * (self.k1 + 1) / (
                    f + self.k1 * (1 - self.b + self.b * dl / self.avgdl)
                )

        return s


@lru_cache(maxsize=1)
def _index() -> _BM25:
    corpus = charger_corpus()
    documents = [
        _normaliser(f"{e.source} {e.article} {e.titre} {e.titre} {e.texte}")
        for e in corpus
    ]
    return _BM25(documents)


def _bm25(query: str, k: int, sources: list[str] | None) -> list[Extrait]:
    corpus = charger_corpus()
    idx = _index()
    req = _normaliser(query)

    resultats = []

    for i, e in enumerate(corpus):
        if sources and e.source not in sources:
            continue

        score = idx.score(req, i)

        if score > 0:
            resultats.append(e.model_copy(update={"score": round(score, 3)}))

    return sorted(resultats, key=lambda e: e.score, reverse=True)[:k]


# ------------------------------------------------------------------
# Recherche vectorielle sur la base structurée
# ------------------------------------------------------------------

def _vectoriel_disponible() -> bool:
    dossier = Path(config.DOSSIER_CHROMA)
    return dossier.exists() and any(dossier.iterdir())


def _vectoriel(query: str, k: int, sources: list[str] | None) -> list[Extrait]:
    from rag.retriever import search_regulations

    passages = search_regulations(query, k=k * 3 if sources else k)

    resultats = []

    for passage in passages:
        source = passage.get("source", "Source inconnue")
        if sources and source not in sources:
            continue

        resultats.append(
            Extrait(
                source=source,
                article=passage.get("article", "Non identifié"),
                titre=passage.get("titre", "Sans titre"),
                texte=passage["content"],
                document=passage.get("document", source),
                page=passage.get("page"),
            )
        )

    return resultats[:k]


# ------------------------------------------------------------------
# Fusion des résultats : Reciprocal Rank Fusion (RRF)
# ------------------------------------------------------------------

def _cle_extrait(e: Extrait) -> tuple:
    """Identifie un passage pour éviter les doublons."""
    return (
        e.source,
        e.article,
        e.document,
        e.page,
        e.texte[:150],
    )


def _fusionner(
    resultats_bm25: list[Extrait],
    resultats_vectoriels: list[Extrait],
    k: int,
) -> list[Extrait]:
    """Fusionne deux classements sans comparer leurs scores bruts."""

    scores = {}
    extraits = {}
    constante = 60

    for liste in (resultats_bm25, resultats_vectoriels):
        for rang, extrait in enumerate(liste, start=1):
            cle = _cle_extrait(extrait)

            scores[cle] = scores.get(cle, 0.0) + 1 / (constante + rang)

            # On conserve l'extrait BM25 lorsqu'il existe :
            # il contient le texte et les métadonnées du corpus structuré.
            if cle not in extraits or extrait.score is not None:
                extraits[cle] = extrait

    classement = sorted(
        scores,
        key=lambda cle: scores[cle],
        reverse=True,
    )

    resultat = []

    for cle in classement[:k]:
        extrait = extraits[cle]
        resultat.append(
            extrait.model_copy(
                update={"score": round(scores[cle], 6)}
            )
        )

    return resultat


# ------------------------------------------------------------------
# API utilisée par les agents
# ------------------------------------------------------------------

def backend_actif() -> str:
    if config.RAG_BACKEND == "bm25":
        return "bm25"
    if config.RAG_BACKEND == "vectoriel":
        return "vectoriel"
    if config.RAG_BACKEND == "hybride":
        return "hybride"
    if _vectoriel_disponible():
        return "hybride"
    return "bm25"


def rechercher(
    query: str,
    k: int | None = None,
    sources: list[str] | None = None,
) -> list[Extrait]:
    """Recherche hybride avec repli automatique sur BM25."""

    k = k or config.TOP_K_RAG
    backend = backend_actif()

    if backend == "bm25":
        return _bm25(query, k, sources)

    if backend == "vectoriel":
        try:
            return _vectoriel(query, k, sources)
        except Exception as e:
            warnings.warn(
                f"RAG vectoriel indisponible ({type(e).__name__}) : repli sur BM25.",
                stacklevel=2,
            )
            return _bm25(query, k, sources)

    # Mode hybride
    resultats_bm25 = _bm25(query, k * 3, sources)

    try:
        resultats_vectoriels = _vectoriel(query, k * 3, sources)
    except Exception as e:
        warnings.warn(
            f"RAG vectoriel indisponible ({type(e).__name__}) : utilisation de BM25.",
            stacklevel=2,
        )
        return resultats_bm25[:k]

    return _fusionner(resultats_bm25, resultats_vectoriels, k)


def formater_extraits(extraits: list[Extrait]) -> str:
    """Formate les passages avec leurs références juridiques."""
    return "\n\n".join(
        f"[{e.reference}] {e.titre}\n{e.texte}"
        for e in extraits
    )
