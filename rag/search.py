"""Outil RAG unique utilisé par les agents (bloc VERT du schéma).

    rechercher(query, k, sources) -> list[Extrait]      (source, article, document, page)

Deux moteurs, choisis par RAG_BACKEND (.env) :
  - "vectoriel" : la recherche sémantique du dépôt (rag/retriever.py : Chroma + FastEmbed
                  multilingue), utilisée si la base `chroma_db_local/` a été construite
                  (python -m rag.build_local_vector_db) ;
  - "bm25"      : recherche lexicale sur les mêmes PDF, sans modèle ni base à construire.
                  Sert de repli automatique et de moteur déterministe pour les tests.
"auto" (défaut) = vectoriel si la base existe, sinon BM25.
"""
from __future__ import annotations

import math
import re
import unicodedata
import warnings
from collections import Counter
from functools import lru_cache

import config
from rag.corpus import articles_connus, charger_corpus  # noqa: F401  (articles_connus ré-exporté)
from schemas.audit import Extrait

_MOTS_VIDES = set("""le la les de des du un une et ou à au aux en pour par sur dans est sont
qui que quoi ce cette ces son sa ses leur leurs il elle ils elles ne pas plus
avec sans être a été d l s qu y lorsqu lorsque notamment article paragraphe""".split())


def _normaliser(texte: str) -> list[str]:
    t = unicodedata.normalize("NFD", texte.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return [m for m in re.findall(r"[a-z0-9]+", t) if m not in _MOTS_VIDES and len(m) > 1]


class _BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.docs, self.k1, self.b = docs, k1, b
        self.n = len(docs)
        self.avgdl = sum(map(len, docs)) / max(self.n, 1)
        df = Counter(m for d in docs for m in set(d))
        self.idf = {m: math.log(1 + (self.n - f + 0.5) / (f + 0.5)) for m, f in df.items()}
        self.tf = [Counter(d) for d in docs]

    def score(self, requete: list[str], i: int) -> float:
        s, dl = 0.0, len(self.docs[i])
        for m in requete:
            f = self.tf[i].get(m, 0)
            if f:
                s += self.idf[m] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
        return s


@lru_cache(maxsize=1)
def _index() -> _BM25:
    # le titre et la référence sont comptés deux fois : ils décrivent le passage
    return _BM25([_normaliser(f"{e.source} {e.article} {e.titre} {e.titre} {e.texte}") for e in charger_corpus()])


def _bm25(query: str, k: int, sources: list[str] | None) -> list[Extrait]:
    corpus, idx, req = charger_corpus(), _index(), _normaliser(query)
    resultats = []
    for i, e in enumerate(corpus):
        if sources and e.source not in sources:
            continue
        s = idx.score(req, i)
        if s > 0:
            resultats.append(e.model_copy(update={"score": round(s, 3)}))
    return sorted(resultats, key=lambda e: e.score, reverse=True)[:k]


# --------------------------------------------------------------------------
# Moteur vectoriel (dépôt d'origine)
# --------------------------------------------------------------------------

def _vectoriel_disponible() -> bool:
    return config.DOSSIER_CHROMA.exists() and any(config.DOSSIER_CHROMA.iterdir())


def _vers_extrait(passage: dict) -> Extrait:
    """Convertit {content, source (nom du PDF), page} du dépôt en Extrait."""
    nom, page = passage["source"], passage["page"]
    page = page if isinstance(page, int) else None
    # retrouver source normalisée / article via le corpus structuré (même document, même page)
    for c in charger_corpus():
        if c.document == nom and c.page == page and passage["content"][:80] in c.texte + passage["content"][:0]:
            return c
    candidats = [c for c in charger_corpus() if c.document == nom and c.page == page]
    base = candidats[0] if candidats else None
    return Extrait(source=base.source if base else "CNIL", article=base.article if base else f"p. {page}",
                   titre=base.titre if base else nom, texte=passage["content"], document=nom, page=page)


def _vectoriel(query: str, k: int, sources: list[str] | None) -> list[Extrait]:
    from rag.retriever import search_regulations   # import tardif : charge le modèle d'embeddings
    passages = search_regulations(query, k=k * 3 if sources else k)
    resultats = [_vers_extrait(p) for p in passages]
    if sources:
        resultats = [e for e in resultats if e.source in sources]
    return resultats[:k]


def backend_actif() -> str:
    if config.RAG_BACKEND == "bm25":
        return "bm25"
    if config.RAG_BACKEND == "vectoriel" or _vectoriel_disponible():
        return "vectoriel"
    return "bm25"


def rechercher(query: str, k: int | None = None, sources: list[str] | None = None) -> list[Extrait]:
    """Renvoie les k passages les plus pertinents (RGPD, AI Act, CNIL)."""
    k = k or config.TOP_K_RAG
    if backend_actif() == "vectoriel":
        try:
            res = _vectoriel(query, k, sources)
            if res:
                return res
        except Exception as e:   # noqa: BLE001 — modèle absent, base corrompue… : on se replie sur BM25
            warnings.warn(f"RAG vectoriel indisponible ({type(e).__name__}) : repli sur BM25.", stacklevel=2)
    return _bm25(query, k, sources)


def formater_extraits(extraits: list[Extrait]) -> str:
    """Texte injecté dans le prompt : chaque passage est précédé de sa référence exacte."""
    return "\n\n".join(f"[{e.reference}] {e.titre}\n{e.texte}" for e in extraits)
