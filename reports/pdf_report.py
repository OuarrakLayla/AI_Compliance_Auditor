"""Génération du rapport PDF de l'AIPD (bloc VERT, ReportLab).

Le PDF n'est produit qu'APRÈS validation humaine (voir reports/file_revue.py).
Garde-fous dans ce module : un validateur nommé et un état complet sont exigés.
"""
from __future__ import annotations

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


def libelle_transferts(c) -> str:
    """Une localisation hors UE établie ne qualifie pas le transfert ; « À vérifier » si un flux reste à vérifier."""
    if c.a_transferts_hors_ue:
        return "Localisation hors UE établie : transfert à qualifier (art. 44 et suivants)"
    a_verifier = bool(getattr(c, "transferts_a_verifier", False)) or any(
        getattr(f, "statut_transfert", None) == "a_verifier" for f in c.flux)
    return "À vérifier" if a_verifier else "Non"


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


def generer_pdf(etat: EtatAudit, validateur: str, commentaire: str = "") -> Path:
    # Garde-fous : pas de rapport sans validateur identifié ni sans analyse complète.
    if not validateur or not validateur.strip():
        raise ValueError("Validation humaine requise : aucun validateur indiqué.")
    if etat.cartographie is None or etat.evaluation is None or etat.aipd is None:
        raise ValueError("Rapport incomplet : cartographie, évaluation et AIPD sont requises.")
    Path(config.DOSSIER_RAPPORTS).mkdir(parents=True, exist_ok=True)

    st = getSampleStyleSheet()
    corps = ParagraphStyle("corps", parent=st["BodyText"], fontSize=10, leading=14)
    petit = ParagraphStyle("petit", parent=corps, fontSize=8.5, leading=11)
    h1 = ParagraphStyle("h1", parent=st["Title"], textColor=GRIS)
    h2 = ParagraphStyle("h2", parent=st["Heading2"], textColor=GRIS, spaceBefore=10)
    centre = ParagraphStyle("c", parent=corps, alignment=TA_CENTER)

    e, c, ev, aipd = etat.entree, etat.cartographie, etat.evaluation, etat.aipd
    chemin = Path(config.DOSSIER_RAPPORTS) / f"AIPD_{etat.id_execution}.pdf"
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
             "indicateur à apprécier selon le contexte du traitement.", petit)]
    doc.build(h)
    return chemin