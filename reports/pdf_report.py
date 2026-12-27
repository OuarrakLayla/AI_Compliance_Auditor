"""Génération du rapport PDF de l'AIPD (bloc VERT, ReportLab).

Le PDF n'est produit qu'APRÈS validation humaine (voir reports/file_revue.py).
Garde-fous dans ce module : un validateur nommé et un état complet sont exigés.
"""
from __future__ import annotations

import hashlib
import os
import re
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import config
from agents.critique import extraire_references
from agents.evaluateur_risque import LIBELLES_G29
from agents.heuristiques import norm
from rag.search import articles_connus
from schemas.audit import EtatAudit

try:
    from agents.redacteur_aipd import LIBELLES_RISQUE
except ImportError:   # repli si la constante n'existe pas (ou plus) dans l'Agent 4
    LIBELLES_RISQUE = {
        "acces_illegitime": "Accès illégitime à des données",
        "modification_non_desiree": "Modification non désirée de données",
        "disparition_donnees": "Disparition de données",
    }

_REMPLACEMENTS = {"→": "->", "≥": ">=", "≤": "<=", "×": "x", "✓": "OK", "’": "'"}
ROUGE, GRIS, VERT = colors.HexColor("#E53E3E"), colors.HexColor("#4A5568"), colors.HexColor("#38A169")
_ORDRE_SOURCES = {"RGPD": 0, "AI Act": 1, "CNIL": 2}

# Critères G29 que la cartographie peut laisser « inconnus » (None) : un 0 n'est alors pas un « Non »
_CRITERE_VERS_CARTOGRAPHIE = {
    "decision_automatique_effet_juridique": "decisions_automatisees",
    "grande_echelle": "grande_echelle",
    "personnes_vulnerables": "personnes_vulnerables",
}


def _p(texte: str, style) -> Paragraph:
    for a, b in _REMPLACEMENTS.items():
        texte = texte.replace(a, b)
    return Paragraph(escape(texte).replace("\n", "<br/>"), style)


def _tableau(lignes, largeurs, entete=GRIS):
    t = Table(lignes, colWidths=largeurs, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), entete), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E0")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7FAFC")]),
    ]))
    return t


_VALEUR_INCONNUE = re.compile(r"^(?:non\s+precis\w*|non\s+determin\w*|inconnu\w*)$")


def _valeur_inconnue(valeur) -> bool:
    t = norm(str(valeur or "")).strip()
    return not t or bool(_VALEUR_INCONNUE.match(t))


def libelle_transferts(c) -> str:
    """Une localisation hors UE établie ne qualifie pas le transfert ; « À vérifier » si un flux reste à vérifier ; « Non déterminé » si une localisation ou un fournisseur est inconnu."""
    if c.a_transferts_hors_ue:
        return "Localisation hors UE établie : transfert à qualifier (art. 44 et suivants)"
    flux = list(getattr(c, "flux", []) or [])
    a_verifier = bool(getattr(c, "transferts_a_verifier", False)) or any(
        getattr(f, "statut_transfert", None) == "a_verifier" for f in flux)
    if a_verifier:
        return "À vérifier"
    localisation_inconnue = (not flux) or any(getattr(f, "hors_ue", None) is None for f in flux)
    composants = getattr(c, "composants_ia_detail", []) or []
    fournisseur_inconnu = any(
        _valeur_inconnue(getattr(x, "fournisseur", None))
        or _valeur_inconnue(getattr(x, "pays_hebergement", None))
        for x in composants)
    stockage_inconnu = any(
        _valeur_inconnue(getattr(s, "pays", None))
        for s in (getattr(c, "stockage", []) or []))
    return "Non déterminé" if (localisation_inconnue or fournisseur_inconnu or stockage_inconnu) else "Non"


def libelle_critere(cle: str, valeur, c) -> str:
    """« Non établi » quand la cartographie ne sait pas (None) : ce n'est pas la même chose que « Non »."""
    if valeur:
        return "Oui"
    champ = _CRITERE_VERS_CARTOGRAPHIE.get(cle)
    if champ is not None and getattr(c, champ, None) is None:
        return "Non établi"
    return "Non"


def _sources_consultees(etat: EtatAudit) -> list:
    toutes = list(etat.base_legale.sources if etat.base_legale else [])
    if etat.evaluation:
        toutes += list(etat.evaluation.sources_consultees)
    return toutes


def lignes_sources(etat: EtatAudit) -> list[str]:
    """Annexe B : sources de l'Agent 2 et de l'Agent 3, dédupliquées.

    Un même article d'un même document n'apparaît qu'une fois, avec ses pages regroupées.
    """
    toutes = _sources_consultees(etat)

    groupes: dict[tuple, list[int]] = {}
    for s in toutes:
        cle = (s.source, s.article, s.titre, s.document)
        pages = groupes.setdefault(cle, [])
        if s.page is not None and s.page not in pages:
            pages.append(s.page)

    cles = sorted(groupes, key=lambda k: _ORDRE_SOURCES.get(k[0], 9))   # tri stable par source
    lignes = []
    for source, article, titre, document in cles:
        pages = sorted(groupes[(source, article, titre, document)])
        ref = ""
        if document:
            ref = f" ({document}" + (f", p. {', '.join(map(str, pages))}" if pages else "") + ")"
        lignes.append(f"• {source} — {article} : {titre}{ref}")
    return lignes


def lignes_articles_cites(etat: EtatAudit) -> list[str]:
    """Annexe B bis : chaque article cité dans le rapport, avec son niveau de preuve.

    - « extrait consulté » : le système a lu cet article (RAG) pendant l'audit ;
    - « numéro vérifié seulement » : l'article existe dans le corpus mais son texte n'a pas été lu.
    """
    aipd = etat.aipd
    texte = "\n".join([aipd.titre, aipd.risques_residuels or ""]
                      + [s.contenu for s in aipd.sections] + list(aipd.articles_cites))
    refs = set(extraire_references(texte))
    for numero, source in re.findall(r"(\d+)\s*(RGPD|AI Act)", "\n".join(aipd.articles_cites), re.I):
        refs.add(("RGPD" if source.upper() == "RGPD" else "AI Act", numero))

    consultes = set()
    for s in _sources_consultees(etat):
        m = re.match(r"\s*art\w*\.?\s*(\d+)", s.article or "", re.I)
        if m and s.source in ("RGPD", "AI Act"):
            consultes.add((s.source, m.group(1)))

    connus = articles_connus()
    lignes = []
    for source, numero in sorted(refs, key=lambda r: (_ORDRE_SOURCES.get(r[0], 9), int(r[1]))):
        if (source, numero) not in connus:
            etat_preuve = "ARTICLE NON RECONNU dans le corpus"
        elif (source, numero) in consultes:
            etat_preuve = "extrait consulté par le système"
        else:
            etat_preuve = "numéro vérifié dans le corpus seulement (texte non consulté)"
        lignes.append(f"• art. {numero} {source} — {etat_preuve}")
    return lignes


def empreinte_sha256(chemin: Path) -> str:
    """Empreinte SHA-256 hexadécimale d'un fichier (lecture par blocs)."""
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloc)
    return h.hexdigest()


def _synchroniser(chemin: Path) -> None:
    try:
        with open(chemin, "r+b") as f:
            os.fsync(f.fileno())
    except OSError:
        # Certains systèmes de fichiers ne permettent pas fsync sur un fichier ouvert ainsi :
        # le rapport reste valide, seul le niveau de durabilité immédiate n'est pas garanti.
        pass


def generer_pdf(etat: EtatAudit, validateur: str, commentaire: str = "",
                chemin_cible: Path | None = None) -> Path:
    # Garde-fous : pas de rapport sans validateur identifié ni sans analyse complète.
    if not validateur or not validateur.strip():
        raise ValueError("Validation humaine requise : aucun validateur indiqué.")
    if etat.cartographie is None or etat.evaluation is None or etat.aipd is None:
        raise ValueError("Rapport incomplet : cartographie, évaluation et AIPD sont requises.")
    chemin = Path(chemin_cible) if chemin_cible is not None else (
        Path(config.DOSSIER_RAPPORTS) / f"AIPD_{etat.id_execution}.pdf")
    chemin.parent.mkdir(parents=True, exist_ok=True)

    st = getSampleStyleSheet()
    corps = ParagraphStyle("corps", parent=st["BodyText"], fontSize=10, leading=14)
    petit = ParagraphStyle("petit", parent=corps, fontSize=8.5, leading=11)
    h1 = ParagraphStyle("h1", parent=st["Title"], textColor=GRIS)
    h2 = ParagraphStyle("h2", parent=st["Heading2"], textColor=GRIS, spaceBefore=10)
    centre = ParagraphStyle("c", parent=corps, alignment=TA_CENTER)

    e, c, ev, aipd = etat.entree, etat.cartographie, etat.evaluation, etat.aipd
    doc = SimpleDocTemplate(str(chemin), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=2 * cm, bottomMargin=2 * cm, title=aipd.titre)
    h = []

    criteres = ev.proposition.criteres_g29.model_dump()
    retenus = [LIBELLES_G29[k] for k, v in criteres.items() if v]

    # Page de garde + synthèse
    h += [_p(aipd.titre, h1), _p(f"Organisation : {e.organisation}", centre),
          _p(f"Généré le {datetime.now():%d/%m/%Y %H:%M} — exécution {etat.id_execution}", centre),
          Spacer(1, 0.6 * cm), _p("Synthèse", h2)]
    synthese = [["Niveau AI Act", ev.niveau_ai_act.replace("_", " ")]]
    if ev.echeance_ai_act:
        synthese.append(["Échéance d'application (AI Act)", ev.echeance_ai_act])
    synthese += [["Critères G29 remplis", f"{ev.total_g29} / 9"],
                 ["Critères retenus", ", ".join(retenus) if retenus else "Aucun"],
                 ["AIPD requise (règle de décision du projet)", "Oui" if ev.aipd_obligatoire else "Non (recommandée)"],
                 ["Niveau de risque global (initial)", ev.niveau_risque_global],
                 ["Transferts hors UE", libelle_transferts(c)],
                 ["Données sensibles (art. 9)", "Oui" if c.a_donnees_sensibles else "Non"]]
    lignes_synthese = [["Indicateur", "Résultat"]] + [[_p(a, corps), _p(b, corps)] for a, b in synthese]
    h.append(_tableau(lignes_synthese, [8 * cm, 9 * cm]))

    # Cartographie des risques CNIL
    h.append(_p("Cartographie des risques (méthode PIA CNIL)", h2))
    lignes = [["Risque", "Gravité", "Vraisemblance", "Niveau"]]
    for r in ev.proposition.risques:
        lignes.append([LIBELLES_RISQUE.get(r.type, r.type), f"{r.gravite}/4", f"{r.vraisemblance}/4", r.niveau])
    t = _tableau(lignes, [7 * cm, 3 * cm, 3.5 * cm, 3.5 * cm])
    for i, r in enumerate(ev.proposition.risques, 1):
        couleur = {"élevé": ROUGE, "modéré": colors.orange, "faible": VERT}[r.niveau]
        t.setStyle(TableStyle([("TEXTCOLOR", (3, i), (3, i), couleur)]))
    h.append(t)

    # Critères G29 et corrections du code
    h.append(_p("Critères du G29 (WP248)", h2))
    h.append(_tableau([["Critère", "Rempli"]] +
                      [[_p(LIBELLES_G29[k], petit), libelle_critere(k, v, c)] for k, v in criteres.items()],
                      [12 * cm, 5 * cm]))
    if ev.corrections_code:
        h.append(_p("Corrections appliquées par le code à la proposition du LLM", h2))
        for ligne in ev.corrections_code:
            h.append(_p(f"• {ligne}", petit))

    # Ce qui empêche de conclure avec certitude (calculé par l'Agent 3)
    if ev.informations_insuffisantes:
        h.append(_p("Informations insuffisantes pour conclure", h2))
        for ligne in ev.informations_insuffisantes:
            h.append(_p(f"• {ligne}", petit))

    # Corps de l'AIPD
    h.append(PageBreak())
    for s in aipd.sections:
        h += [_p(s.titre, h2), _p(s.contenu, corps)]
    h += [_p("Risques résiduels", h2), _p(aipd.risques_residuels or "—", corps)]

    # Annexes : données, sources, réflexion, validation
    h += [PageBreak(), _p("Annexe A — Données traitées", h2)]
    h.append(_tableau([["Donnée", "Catégorie", "Personnes", "Conservation"]] +
                      [[_p(d.nom, petit), d.categorie, _p(d.personnes_concernees, petit), _p(d.duree_conservation, petit)]
                       for d in c.donnees], [5 * cm, 3.5 * cm, 5 * cm, 3.5 * cm]))
    sources = lignes_sources(etat)
    if sources:
        h.append(_p("Annexe B — Sources réglementaires consultées (RAG)", h2))
        for ligne in sources:
            h.append(_p(ligne, petit))
    articles = lignes_articles_cites(etat)
    if articles:
        h.append(_p("Annexe B bis — Articles cités dans le rapport", h2))
        h.append(_p("Le code vérifie l'existence de chaque article dans le corpus réglementaire. "
                    "La pertinence de l'article pour la phrase qui le cite relève de la revue humaine.", petit))
        for ligne in articles:
            h.append(_p(ligne, petit))
    h.append(_p("Annexe C — Boucle de réflexion (critique déterministe)", h2))
    for i, cr in enumerate(etat.critiques, 1):
        h.append(_p(f"Version {i} : {len(cr.erreurs_deterministes)} erreur(s). "
                    + (" ; ".join(cr.erreurs_deterministes) if cr.erreurs_deterministes else "Aucune erreur."), petit))
    if etat.critiques and not etat.critiques[-1].ok:
        h.append(_p(f"ATTENTION : {len(etat.critiques[-1].erreurs_deterministes)} erreur(s) non résolue(s) à l'issue "
                    "de la boucle de réflexion. Le validateur doit les examiner.", petit))
    h += [_p("Validation humaine", h2),
          _p(f"Validé par : {validateur} — le {datetime.now():%d/%m/%Y %H:%M}. {commentaire}", corps),
          Spacer(1, 0.4 * cm),
          _p("Ce rapport est une aide à la décision générée par un système d'IA. Il ne remplace pas l'avis "
             "du délégué à la protection des données ni une analyse juridique. La classification AI Act est "
             "prudente (dérogations de l'art. 6(3) non évaluées) ; le seuil de deux critères G29 est un "
             "indicateur à apprécier selon le contexte du traitement. Calendrier : règlement (UE) 2024/1689 "
             "modifié par le règlement (UE) 2026/1744 ; article 6(2)/annexe III au 2 décembre 2027, "
             "article 6(1)/annexe I au 2 août 2028, nouvelles interdictions de l'article 5 au 2 décembre 2026. "
             "Le corpus RAG ne contient pas encore le règlement modificatif : les dates sont vérifiées par le "
             "code mais les classifications restent à confirmer par une analyse humaine.", petit)]
    doc.build(h)
    _synchroniser(chemin)
    return chemin