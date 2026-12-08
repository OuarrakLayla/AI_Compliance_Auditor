"""Corpus structuré : PDF du dépôt (documents/**/*.pdf) + compléments .md.

S'appuie sur `knowledge_base.load_documents()` (extraction page par page) et
ajoute ce dont les agents ont besoin :
  - l'ARTICLE de chaque passage (« Art. 35 », « Annexe III »), détecté dans le
    texte du RGPD et de l'AI Act, et conservé d'une page à l'autre ;
  - la SOURCE normalisée (RGPD / AI Act / CNIL), le document et la page ;
  - un référentiel des articles qui existent vraiment (utilisé par la critique).

Les passages sont mis en cache (.cache_corpus.json) : l'extraction des ~280 pages
n'est refaite que si un document change.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache

from langchain_text_splitters import RecursiveCharacterTextSplitter

import config
from rag.knowledge_base import load_documents
from schemas.audit import Extrait

DOSSIER_VERS_SOURCE = {"rgpd": "RGPD", "ai_act": "AI Act", "cnil": "CNIL"}

# « Article 35 » ou « ANNEXE III » seul sur sa ligne, suivi du titre
_ENTETE = re.compile(r"(?m)^(?:Article\s+(premier|\d+)|ANNEXE\s+([IVX]+))[ \t]*\n([^\n]*)\n?([^\n]*)")
_TITRE_MD = re.compile(r"^## \[(RGPD|AI Act|CNIL)\] (.+?) — (.+)$", re.M)

_DECOUPEUR = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)   # mêmes paramètres que le dépôt


def _signature_fichiers() -> list:
    fichiers = sorted(list(config.DOSSIER_DOCUMENTS.rglob("*.pdf")) + list(config.DOSSIER_DOCUMENTS.rglob("*.md")))
    return [[str(f.relative_to(config.DOSSIER_DOCUMENTS)), f.stat().st_size, f.stat().st_mtime_ns] for f in fichiers]


def _source_de(chemin) -> str:
    return DOSSIER_VERS_SOURCE.get(chemin.parent.name.lower(), "CNIL")


def _titre_entete(l1: str, l2: str) -> str:
    l1, l2 = l1.strip(), l2.strip()
    if len(l1) >= 55 and l2 and len(l2) < 80 and not re.match(r"^\(?\d+[\.\)]", l2):
        return f"{l1} {l2}"
    return l1


def _chunks_pdf() -> list[Extrait]:
    """Chunks des PDF, avec article, source, document et page."""
    par_fichier: dict[str, list[dict]] = {}
    for page in load_documents():                      # [{content, metadata:{source, page}}]
        par_fichier.setdefault(page["metadata"]["source"], []).append(page)
    chemins = {p.name: p for p in config.DOSSIER_DOCUMENTS.rglob("*.pdf")}

    chunks: list[Extrait] = []
    for nom, pages in par_fichier.items():
        source = _source_de(chemins[nom])
        structure = source in ("RGPD", "AI Act")        # lois : on suit les articles
        courant, titre_courant = ("Considérants", "Préambule et considérants") if structure else (None, None)
        if not structure:
            courant = nom.removeprefix("CNIL_").removesuffix(".pdf").replace("_", " ")
            premiere = next((l.strip() for l in pages[0]["content"].splitlines() if l.strip()), courant)
            titre_courant = premiere[:120]

        for page in sorted(pages, key=lambda p: p["metadata"]["page"]):
            texte, n = page["content"], page["metadata"]["page"]
            segments, debut = [], 0
            if structure:
                for m in _ENTETE.finditer(texte):
                    segments.append((courant, titre_courant, texte[debut:m.start()]))
                    debut = m.start()
                    if m.group(1):
                        courant = f"Art. {1 if m.group(1) == 'premier' else int(m.group(1))}"
                    else:
                        courant = f"Annexe {m.group(2)}"
                    titre_courant = _titre_entete(m.group(3), m.group(4))
            segments.append((courant, titre_courant, texte[debut:]))
            for article, titre, segment in segments:
                if not segment.strip():
                    continue
                for morceau in _DECOUPEUR.split_text(segment):
                    chunks.append(Extrait(source=source, article=article, titre=titre, texte=morceau,
                                          document=nom, page=n))
    return chunks


def _chunks_md() -> list[Extrait]:
    """Compléments rédigés à la main (format `## [SOURCE] Référence — Titre`)."""
    chunks = []
    for fichier in sorted(config.DOSSIER_DOCUMENTS.rglob("*.md")):
        contenu = fichier.read_text(encoding="utf-8")
        positions = list(_TITRE_MD.finditer(contenu))
        for i, m in enumerate(positions):
            fin = positions[i + 1].start() if i + 1 < len(positions) else len(contenu)
            chunks.append(Extrait(source=m.group(1), article=m.group(2).strip(), titre=m.group(3).strip(),
                                  texte=contenu[m.end():fin].strip(), document=fichier.name, page=None))
    return chunks


@lru_cache(maxsize=1)
def charger_corpus() -> tuple[Extrait, ...]:
    signature = _signature_fichiers()
    cache = config.FICHIER_CACHE_CORPUS
    if cache.exists():
        try:
            donnees = json.loads(cache.read_text(encoding="utf-8"))
            if donnees.get("signature") == signature:
                return tuple(Extrait(**c) for c in donnees["chunks"])
        except (ValueError, KeyError, TypeError):
            pass
    chunks = _chunks_pdf() + _chunks_md()
    try:
        cache.write_text(json.dumps({"signature": signature, "chunks": [c.model_dump() for c in chunks]},
                                    ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return tuple(chunks)


@lru_cache(maxsize=1)
def articles_connus() -> frozenset[tuple[str, str]]:
    """Ensemble {(source, numéro)} des articles qui existent dans le RGPD et l'AI Act.

    Détectés dans les PDF ; la numérotation étant continue, on comble les trous
    éventuels de l'extraction (ex. « Article premier ») par la plage 1..max.
    """
    trouves: dict[str, set[int]] = {"RGPD": set(), "AI Act": set()}
    for c in charger_corpus():
        if c.source in trouves and (m := re.fullmatch(r"Art\. (\d+)", c.article)):
            trouves[c.source].add(int(m.group(1)))
    refs = {(s, str(n)) for s, nums in trouves.items() if nums for n in range(1, max(nums) + 1)}
    for c in charger_corpus():                       # compléments : « Art. 35 », « Art. 44 à 49 »
        if c.document.endswith(".md") and c.source in trouves and c.article.lower().startswith("art"):
            refs.update((c.source, n) for n in re.findall(r"\d+", c.article))
    return frozenset(refs)
