"""Agent 4 — Rédacteur-AIPD (Générateur du motif Réflexion).

- Itération 0 : rédige un PREMIER BROUILLON (et non « l'AIPD parfaite », Chapitre 1 §6.2).
- Itérations suivantes : réécrit en appliquant la critique (erreurs détectées par le code).
- Le LLM RÉDIGE, le CODE FINALISE : le code ajoute le calendrier AI Act, la note art. 22,
  le statut du dossier (prêt ou sous réserve) et les risques résiduels. Le LLM n'écrit ni date
  réglementaire, ni conclusion sur la validation, ni niveau résiduel.
Modèle : GRAND (rédaction, raisonnement).
"""
import re

import config
from core.llm import appeler_json
from schemas.audit import AIPD, INCONNU, SECTIONS_AIPD, EtatAudit, SectionAIPD
from rag.search import articles_connus, formater_extraits, rechercher

LIBELLES_NIVEAU = {"interdit": "pratique interdite", "haut_risque": "haut risque",
                   "transparence": "risque limité (obligations de transparence)", "minimal": "risque minimal"}
LIBELLES_RISQUE = {"acces_illegitime": "Accès illégitime", "modification_non_desiree": "Modification non désirée",
                   "disparition_donnees": "Disparition des données"}

# Objet de chaque article : évite qu'un même article serve à tout justifier
REFERENCES = {
    ("RGPD", "5"): "principes (minimisation, conservation)",
    ("RGPD", "6"): "bases légales du traitement",
    ("RGPD", "9"): "catégories particulières de données",
    ("RGPD", "13"): "information des personnes (collecte directe)",
    ("RGPD", "14"): "information des personnes (collecte indirecte)",
    ("RGPD", "22"): "décision individuelle automatisée",
    ("RGPD", "28"): "contrat de sous-traitance",
    ("RGPD", "32"): "sécurité du traitement",
    ("RGPD", "35"): "obligation et contenu de l'AIPD (jamais une base légale)",
    ("RGPD", "36"): "consultation préalable de l'autorité de contrôle",
    ("RGPD", "44"): "principe général des transferts hors UE",
    ("RGPD", "45"): "décision d'adéquation (transferts vers un pays tiers)",
    ("RGPD", "46"): "garanties appropriées (clauses contractuelles types)",
    ("AI Act", "6"): "classification des systèmes à haut risque",
    ("AI Act", "9"): "système de gestion des risques",
    ("AI Act", "10"): "données et gouvernance des données",
    ("AI Act", "11"): "documentation technique",
    ("AI Act", "12"): "journalisation",
    ("AI Act", "13"): "transparence envers les déployeurs",
    ("AI Act", "14"): "contrôle humain",
    ("AI Act", "15"): "exactitude, robustesse, cybersécurité",
    ("AI Act", "26"): "obligations des déployeurs",
}

SYSTEME = f"""Tu es le Rédacteur-AIPD. Tu rédiges une analyse d'impact relative à la protection des données
(art. 35 RGPD, méthode PIA de la CNIL) complétée par la conformité AI Act.
Règles strictes :
- Utilise EXACTEMENT ces titres de sections, dans cet ordre : {SECTIONS_AIPD}.
- Appuie-toi UNIQUEMENT sur les données fournies (cartographie, base légale, évaluation) et les extraits.
- Ne modifie AUCUN verdict calculé (niveau AI Act, AIPD obligatoire, niveaux de risque).
- Écris les niveaux en français courant : « haut risque », jamais « haut_risque ».
- Cite les articles au format « art. 35 RGPD » ou « art. 14 AI Act », uniquement des articles présents
  dans les références autorisées, la base légale ou les extraits, et chacun pour son objet.
- Si aucun article ne correspond, n'en cite pas.
- Mentionne les trois risques : accès illégitime, modification non désirée, disparition des données.
- Section 2 : traite la base légale (si elle n'est pas déterminée, dis-le sans l'inventer), l'information
  des personnes, la sous-traitance et, s'il y a des transferts hors UE, leur encadrement (décision
  d'adéquation puis garanties appropriées, si ces articles sont autorisés). Si le système classe ou évalue
  des personnes, décris la supervision humaine de la cartographie mais NE CONCLUS PAS sur l'art. 22 :
  une note (constat ou point à confirmer) est ajoutée automatiquement.
- Si la supervision humaine est « non », ne dis jamais que le contrôle humain est assuré.
- Cite la sécurité du traitement pour les mesures techniques si l'article est autorisé.
- Section 5 : reprends sous forme d'actions chaque point de la liste « Points à traiter » fournie,
  ainsi que les mesures de l'évaluation.
- Section 6 : n'écris JAMAIS que le dossier est « prêt » ou « validé » : le statut est ajouté
  automatiquement et la validation est faite ensuite par un humain.
  N'affirme pas qu'une consultation préalable de l'autorité de contrôle est exclue.
- risques_residuels : laisse cette chaîne VIDE, elle est générée automatiquement.
- N'indique AUCUNE date d'entrée en application de l'AI Act : le calendrier est ajouté automatiquement.
- Pas de texte à compléter, pas de crochets. Ton professionnel et précis.
- articles_cites : la liste des articles cités, au format « art. N RGPD » ou « art. N AI Act »."""

MARQUEUR_ART22 = "\nPoint à confirmer (art. 22 RGPD)"
MARQUEUR_ART22_CONSTAT = "\nConstat (art. 22 RGPD)"
MARQUEUR_STATUT = "\nStatut du dossier :"


def _references_autorisees() -> str:
    connus = articles_connus()
    return "\n".join(f"- art. {num} {source} : {objet}"
                     for (source, num), objet in REFERENCES.items() if (source, num) in connus)


# ---------------------------------------------------------------------------
# Règles déterministes (testables sans LLM)
# ---------------------------------------------------------------------------

def art22_a_confirmer(etat: EtatAudit) -> bool:
    """Le système évalue/classe des personnes ou décide automatiquement : l'art. 22 mérite confirmation."""
    c, ev = etat.cartographie, etat.evaluation
    return ev.proposition.criteres_g29.evaluation_notation == 1 or c.decisions_automatisees is True


def decision_exclusivement_automatisee(etat: EtatAudit) -> bool:
    """La description DIT qu'il n'y a pas d'intervention humaine et que le système décide :
    ce n'est plus un point à confirmer, c'est un constat."""
    c = etat.cartographie
    return c.decisions_automatisees is True and c.supervision_humaine.presente == "non"


def note_art22(etat: EtatAudit) -> str:
    c = etat.cartographie
    sup = c.supervision_humaine
    decrite = ""
    if sup.description and sup.description != INCONNU:
        decrite = f" Supervision décrite : {sup.description.rstrip('.')}."
    if decision_exclusivement_automatisee(etat):
        return ("Constat (art. 22 RGPD) : la description indique des décisions prises sans intervention humaine. "
                "Ces décisions sont exclusivement automatisées ; elles entrent dans le champ de l'art. 22 RGPD "
                "si elles produisent des effets juridiques ou affectent la personne de manière significative "
                "(le considérant 71 cite le refus automatique d'une demande de crédit en ligne)." + decrite +
                " Si une exception de l'art. 22 s'applique, par exemple la nécessité du traitement pour conclure "
                "un contrat, le responsable du traitement doit prévoir au minimum le droit d'obtenir une "
                "intervention humaine, d'exprimer son point de vue et de contester la décision. "
                "L'applicabilité de l'exception relève du DPO.")
    return ("Point à confirmer (art. 22 RGPD) : la supervision humaine décrite ne précise pas si elle couvre aussi "
            "les personnes écartées ou moins bien classées par le système." + decrite +
            " Si elle ne les couvre pas, le caractère exclusivement automatisé de ces décisions doit être "
            "analysé avant validation.")


def points_a_traiter(etat: EtatAudit) -> list[str]:
    """Points qui empêchent de déclarer le dossier prêt pour validation (calculés par le code)."""
    pts: list[str] = []
    b, c, ev = etat.base_legale, etat.cartographie, etat.evaluation
    if b:
        sans_base = [a.finalite for a in b.analyses if a.base_legale is None]
        if sans_base:
            pts.append("base légale à déterminer (art. 6 RGPD) pour : " + " ; ".join(sans_base))
        non_conformes = [a.finalite for a in b.analyses if a.conforme is False]
        if non_conformes:
            pts.append("finalité(s) jugée(s) non conforme(s) : " + " ; ".join(non_conformes))
        if c.a_transferts_hors_ue and b.transferts_encadres is not True:
            pts.append("encadrement du transfert hors UE à documenter (art. 44 à 46 RGPD)")
    if decision_exclusivement_automatisee(etat):
        pts.append("décisions exclusivement automatisées : garanties de l'art. 22 RGPD à mettre en place "
                   "(intervention humaine, expression du point de vue, contestation)")
    elif art22_a_confirmer(etat):
        pts.append("couverture de la supervision humaine à confirmer (art. 22 RGPD)")
    if ev.niveau_ai_act == "haut_risque" and c.supervision_humaine.presente == "non":
        pts.append("absence de contrôle humain décrite : écart avec l'art. 14 AI Act (système à haut risque)")
    if c.informations_manquantes:
        pts.append("informations manquantes : " + " ; ".join(c.informations_manquantes))
    return pts


def statut_dossier(points: list[str]) -> str:
    if points:
        return ("Statut du dossier : validation sous réserve. Points à traiter avant validation : "
                + " ; ".join(points) + ".")
    return "Statut du dossier : prêt pour validation par le responsable du traitement après avis du DPO."


def risques_residuels_texte(etat: EtatAudit) -> str:
    """Les niveaux initiaux sont calculés ; le niveau résiduel n'est PAS évalué par le système."""
    ev = etat.evaluation
    lignes = [
        f"{LIBELLES_RISQUE[r.type]} : niveau initial {r.niveau} (gravité {r.gravite}/4, vraisemblance "
        f"{r.vraisemblance}/4). Mesures prévues : {', '.join(r.mesures)}. "
        "Niveau résiduel : non évalué, à déterminer par le DPO après mise en œuvre effective des mesures."
        for r in ev.proposition.risques
    ]
    fin = ("Le niveau résiduel n'est pas calculé par le système : il dépend de la mise en œuvre réelle "
           "des mesures.")
    if ev.niveau_risque_global == "élevé":
        fin += (" Le risque initial global étant élevé, le DPO doit examiner la nécessité d'une consultation "
                "préalable de l'autorité de contrôle (art. 36 RGPD) si le risque résiduel reste élevé.")
    return "\n".join(lignes + [fin])


def _section(aipd: AIPD, numero: int):
    for s in aipd.sections:
        if s.titre.strip().startswith(f"{numero}."):
            return s
    return None


def _sans_phrases(texte: str, motifs: tuple[str, ...]) -> str:
    phrases = re.split(r"(?<=[.!?])\s+", texte.strip())
    return " ".join(p for p in phrases if not any(re.search(m, p, re.I) for m in motifs))


def _ajouter_calendrier(aipd: AIPD, etat: EtatAudit) -> None:
    """Le CODE ajoute le calendrier AI Act à la section 4 (sans doublon)."""
    texte = etat.evaluation.calendrier_ai_act
    s4 = _section(aipd, 4)
    if texte and s4 is not None and "Calendrier d'application" not in s4.contenu:
        s4.contenu = s4.contenu.rstrip() + "\n" + texte


def finaliser(aipd: AIPD, etat: EtatAudit) -> AIPD:
    """Le code garantit libellés, art. 22, statut du dossier, risques résiduels et calendrier (idempotent)."""
    for section in aipd.sections:
        section.contenu = section.contenu.replace("haut_risque", "haut risque")
    aipd.risques_residuels = risques_residuels_texte(etat)

    s2 = _section(aipd, 2)
    if s2 is not None and art22_a_confirmer(etat):
        base = s2.contenu
        for marqueur in (MARQUEUR_ART22, MARQUEUR_ART22_CONSTAT):
            base = base.split(marqueur)[0]
        base = _sans_phrases(base, (r"exclusivement automatis", r"[ée]carte le caract[èe]re"))
        s2.contenu = (base + "\n" + note_art22(etat)).strip()

    s6 = _section(aipd, 6)
    if s6 is not None:
        base = s6.contenu.split(MARQUEUR_STATUT)[0]
        base = _sans_phrases(base, (r"pr[êe]te? pour validation", r"jug[ée]e? pr[êe]te?", r"est valid[ée]e?\b"))
        s6.contenu = (base + "\n" + statut_dossier(points_a_traiter(etat))).strip()

    _ajouter_calendrier(aipd, etat)
    return aipd


# ---------------------------------------------------------------------------
# Mock et exécution
# ---------------------------------------------------------------------------

def _brouillon_mock(etat: EtatAudit, imparfait: bool) -> AIPD:
    """Rédaction par gabarit (mode mock).

    Pour illustrer la boucle de réflexion hors ligne, le premier brouillon simule
    deux défauts typiques d'un premier jet LLM : une section oubliée et un article
    inexistant cité. La critique déterministe les détecte, la révision les corrige.
    """
    e, c, b, ev = etat.entree, etat.cartographie, etat.base_legale, etat.evaluation
    donnees = ", ".join(f"{d.nom} ({d.categorie})" for d in c.donnees)
    flux = "; ".join(f"{f.origine} -> {f.destination}{' (hors UE)' if f.hors_ue and 'hors UE' not in f.destination else ''}" for f in c.flux)
    bases = "; ".join(f"« {a.finalite} » : {(a.base_legale or 'non déterminée').replace('_', ' ')} ({', '.join(a.articles)})" for a in b.analyses)
    pts = sorted({p for a in b.analyses for p in a.points_attention})
    risques = "\n".join(
        f"- {LIBELLES_RISQUE[r.type]} : gravité {r.gravite}/4, vraisemblance {r.vraisemblance}/4, "
        f"niveau {r.niveau}. Mesures : {', '.join(r.mesures)}." for r in ev.proposition.risques)
    transfert = (" Au moins un flux est localisé hors de l'Union européenne : la qualification du transfert "
                 "et son encadrement doivent être analysés (art. 44 RGPD et suivants, clauses contractuelles "
                 "types ou décision d'adéquation)."
                 if c.a_transferts_hors_ue else "")
    obligation = "obligatoire" if ev.aipd_obligatoire else "non obligatoire mais recommandée"

    sections = [
        SectionAIPD(titre=SECTIONS_AIPD[0], contenu=(
            f"Le système « {e.nom} » ({e.organisation}) poursuit les finalités suivantes : "
            f"{'; '.join(c.finalites)}. Données traitées : {donnees}. Flux : {flux}. "
            f"Composants d'IA : {', '.join(c.composants_ia)}.")),
        SectionAIPD(titre=SECTIONS_AIPD[1], contenu=(
            f"Bases légales retenues (art. 6 RGPD) : {bases}. Les principes de minimisation et de limitation "
            f"de la conservation (art. 5 RGPD) s'appliquent.{transfert} Points d'attention : "
            f"{' '.join(pts) if pts else 'aucun point bloquant identifié.'}")),
        SectionAIPD(titre=SECTIONS_AIPD[2], contenu=(
            f"Évaluation selon la méthode PIA de la CNIL (gravité x vraisemblance) :\n{risques}\n"
            f"Niveau de risque global : {ev.niveau_risque_global}.")),
        SectionAIPD(titre=SECTIONS_AIPD[3], contenu=(
            f"Classification AI Act (art. 6 AI Act) : {LIBELLES_NIVEAU[ev.niveau_ai_act]}. "
            f"{ev.proposition.justification_ai_act} Obligations : {'; '.join(ev.obligations_ai_act)}.")),
        SectionAIPD(titre=SECTIONS_AIPD[4], contenu=(
            "Actions prioritaires : " + "; ".join(sorted({m for r in ev.proposition.risques for m in r.mesures}))
            + ". Une revue humaine valide chaque rapport avant diffusion (art. 22 RGPD, art. 14 AI Act).")),
        SectionAIPD(titre=SECTIONS_AIPD[5], contenu=(
            f"Critères G29 remplis : {ev.total_g29}/9. AIPD {obligation} ({ev.motif_aipd}, art. 35 RGPD). "
            f"{'Si le risque résiduel reste élevé, consulter la CNIL (art. 36 RGPD). ' if ev.niveau_risque_global == 'élevé' else ''}"
            "Validation par le responsable du traitement après avis du DPO.")),
    ]
    cites = ["art. 5 RGPD", "art. 6 RGPD", "art. 22 RGPD", "art. 35 RGPD", "art. 6 AI Act", "art. 14 AI Act"]
    if imparfait:
        del sections[3]                          # défaut 1 : section AI Act oubliée
        sections[0].contenu += " Voir aussi art. 112 RGPD."   # défaut 2 : article inexistant
        cites.append("art. 112 RGPD")
    return AIPD(titre=f"AIPD — {e.nom}", sections=sections, articles_cites=cites, risques_residuels="")


def executer(etat: EtatAudit) -> dict:
    extraits = (rechercher("analyse d'impact AIPD contenu description nécessité proportionnalité", k=2, sources=["RGPD"])
                + rechercher("méthode PIA quatre parties risques validation", k=2, sources=["CNIL"]))
    points = points_a_traiter(etat)
    donnees = (f"Système : {etat.entree.model_dump_json()}\n\nCartographie :\n{etat.cartographie.model_dump_json(indent=1)}"
               f"\n\nBase légale :\n{etat.base_legale.model_dump_json(indent=1, exclude={'sources'})}"
               f"\n\nÉvaluation (verdicts à reprendre) :\n"
               f"{etat.evaluation.model_dump_json(indent=1, exclude={'sources_consultees', 'calendrier_ai_act', 'echeance_ai_act'})}"
               f"\n\nPoints à traiter (calculés par le code) :\n"
               + ("\n".join(f"- {p}" for p in points) if points else "- aucun")
               + f"\n\nRéférences autorisées :\n{_references_autorisees()}"
               f"\n\nExtraits :\n{formater_extraits(extraits)}")

    revision = etat.iteration > 0 and etat.critiques
    if revision:
        derniere = etat.critiques[-1]
        utilisateur = (donnees + f"\n\nBROUILLON PRÉCÉDENT :\n{etat.aipd.model_dump_json(indent=1)}"
                       f"\n\nCRITIQUE (erreurs détectées par le code, à corriger toutes) :\n- "
                       + "\n- ".join(derniere.erreurs_deterministes + derniere.remarques_llm)
                       + "\n\nRéécris l'AIPD complète en corrigeant ces points.")
    else:
        utilisateur = donnees + "\n\nRédige un premier brouillon de l'AIPD."

    aipd = appeler_json(systeme=SYSTEME, utilisateur=utilisateur, schema=AIPD, modele=config.MODELE_GRAND,
                        mock=lambda: _brouillon_mock(etat, imparfait=not revision),
                        etape=f"agent4_redacteur_v{etat.iteration + 1}", id_execution=etat.id_execution,
                        temperature=0.2)

    finaliser(aipd, etat)
    return {"aipd": aipd, "iteration": etat.iteration + 1}