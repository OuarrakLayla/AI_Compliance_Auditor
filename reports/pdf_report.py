"""Génération du rapport PDF de l'AIPD (bloc VERT, ReportLab).

Le PDF n'est produit qu'APRÈS validation humaine (voir reports/file_revue.py).
"""
from __future__ import annotations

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
from agents.redacteur_aipd import LIBELLES_RISQUE
from schemas.audit import EtatAudit

_REMPLACEMENTS = {"→": "->", "≥": ">=", "≤": "<=", "×": "x", "✓": "OK", "’": "'"}
ROUGE, GRIS, VERT = colors.HexColor("#E53E3E"), colors.HexColor("#4A5568"), colors.HexColor("#38A169")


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


def generer_pdf(etat: EtatAudit, validateur: str, commentaire: str = "") -> Path:
    st = getSampleStyleSheet()
    corps = ParagraphStyle("corps", parent=st["BodyText"], fontSize=10, leading=14)
    petit = ParagraphStyle("petit", parent=corps, fontSize=8.5, leading=11)
    h1 = ParagraphStyle("h1", parent=st["Title"], textColor=GRIS)
    h2 = ParagraphStyle("h2", parent=st["Heading2"], textColor=GRIS, spaceBefore=10)
    centre = ParagraphStyle("c", parent=corps, alignment=TA_CENTER)

    e, c, ev, aipd = etat.entree, etat.cartographie, etat.evaluation, etat.aipd
    chemin = config.DOSSIER_RAPPORTS / f"AIPD_{etat.id_execution}.pdf"
    doc = SimpleDocTemplate(str(chemin), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=2 * cm, bottomMargin=2 * cm, title=aipd.titre)
    h = []

    # Page de garde + synthèse
    h += [_p(aipd.titre, h1), _p(f"Organisation : {e.organisation}", centre),
          _p(f"Généré le {datetime.now():%d/%m/%Y %H:%M} — exécution {etat.id_execution}", centre),
          Spacer(1, 0.6 * cm), _p("Synthèse", h2)]
    synthese = [["Indicateur", "Résultat"],
                ["Niveau AI Act", ev.niveau_ai_act.replace("_", " ")],
                ["Critères G29 remplis", f"{ev.total_g29} / 9"],
                ["AIPD obligatoire", "Oui" if ev.aipd_obligatoire else "Non (recommandée)"],
                ["Niveau de risque global", ev.niveau_risque_global],
                ["Transferts hors UE", "Oui" if c.a_transferts_hors_ue else "Non"],
                ["Données sensibles (art. 9)", "Oui" if c.a_donnees_sensibles else "Non"]]
    h.append(_tableau([[_p(a, corps), _p(b, corps)] for a, b in synthese], [8 * cm, 9 * cm]))

    # Cartographie des risques CNIL
    h.append(_p("Cartographie des risques (méthode PIA CNIL)", h2))
    lignes = [["Risque", "Gravité", "Vraisemblance", "Niveau"]]
    for r in ev.proposition.risques:
        lignes.append([LIBELLES_RISQUE[r.type], f"{r.gravite}/4", f"{r.vraisemblance}/4", r.niveau])
    t = _tableau(lignes, [7 * cm, 3 * cm, 3.5 * cm, 3.5 * cm])
    for i, r in enumerate(ev.proposition.risques, 1):
        couleur = {"élevé": ROUGE, "modéré": colors.orange, "faible": VERT}[r.niveau]
        t.setStyle(TableStyle([("TEXTCOLOR", (3, i), (3, i), couleur)]))
    h.append(t)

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
    if etat.base_legale and etat.base_legale.sources:
        h.append(_p("Annexe B — Sources réglementaires consultées (RAG)", h2))
        for s in etat.base_legale.sources:
            h.append(_p(f"• {s.source} — {s.article} : {s.titre}" + (f" ({s.document}, p. {s.page})" if getattr(s, "document", None) and s.page else (f" ({s.document})" if getattr(s, "document", None) else "")), petit))
    h.append(_p("Annexe C — Boucle de réflexion (critique déterministe)", h2))
    for i, cr in enumerate(etat.critiques, 1):
        h.append(_p(f"Version {i} : {len(cr.erreurs_deterministes)} erreur(s). "
                    + (" ; ".join(cr.erreurs_deterministes) if cr.erreurs_deterministes else "Aucune erreur."), petit))
    h += [_p("Validation humaine", h2),
          _p(f"Validé par : {validateur} — le {datetime.now():%d/%m/%Y %H:%M}. {commentaire}", corps),
          Spacer(1, 0.4 * cm),
          _p("Ce rapport est une aide à la décision générée par un système d'IA. Il ne remplace pas l'avis "
             "du délégué à la protection des données ni une analyse juridique.", petit)]
    doc.build(h)
    return chemin
