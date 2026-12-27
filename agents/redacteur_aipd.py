"""Agent 4 — Rédacteur-AIPD (Générateur du motif Réflexion).

- Itération 0 : rédige un PREMIER BROUILLON (et non « l'AIPD parfaite », Chapitre 1 §6.2).
- Itérations suivantes : réécrit en appliquant la critique (erreurs détectées par le code).
- Le LLM RÉDIGE, le CODE FINALISE : le code ajoute le calendrier AI Act, la note art. 22,
  le statut de l'analyse à la rédaction (non validée, sous réserve) et les risques résiduels. Le LLM n'écrit
  ni date réglementaire, ni conclusion sur la validation, ni niveau résiduel.
Modèle : GRAND (rédaction, raisonnement).
"""
import re

import config
from agents.cartographe import questions_supervision_humaine
from agents.heuristiques import norm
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
    ("AI Act", "50"): "transparence (interaction directe avec des personnes, contenus synthétiques)",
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
- Transferts vers les États-Unis : n'affirme jamais l'absence de décision d'adéquation (le EU-US Data
  Privacy Framework du 10 juillet 2023 couvre les organisations américaines certifiées) et ne suppose
  pas qu'un fournisseur, notamment OpenAI, est certifié. Écris : « Vérifier si le destinataire est
  certifié au EU-US Data Privacy Framework (art. 45 RGPD) ; à défaut, prévoir des garanties au titre
  de l'art. 46 RGPD. » Cette règle s'applique aux sections 2, 3 et 5 ainsi qu'aux mesures.
- Base légale : écris qu'elle est « proposée » et « à confirmer par le responsable du traitement », jamais
  « retenue » ni « choisie » : le rapport ne décide pas de la base légale.
- N'écris jamais qu'un principe ou une obligation est « respecté », « satisfait » ou « garanti » : écris
  « doit être respecté » ou « reste à vérifier ».
- Ne décris jamais le fonctionnement du système dans le texte (pas de « note ajoutée automatiquement »).
- Si la supervision humaine est « non », ne dis jamais que le contrôle humain est assuré.
- Si la supervision humaine est « inconnu », écris qu'elle est à préciser, sans parler de « supervision
  décrite » ni de « couverture de la supervision ».
- Cite la sécurité du traitement pour les mesures techniques si l'article est autorisé.
- Section 3 : ne présente jamais les risques comme « couverts », « maîtrisés » ou « sous contrôle » :
  les risques résiduels ne sont pas évalués. Indique que les mesures sont prévues et que leur efficacité
  reste à évaluer.
- Section 4 : reprends exactement les obligations présentes dans evaluation.obligations_ai_act, sans en
  ajouter ni en retirer ; si une obligation mentionne une applicabilité à confirmer, présente-la ainsi.
- Section 5 : reprends sous forme d'actions chaque point de la liste « Points à traiter » fournie,
  ainsi que les mesures de l'évaluation.
- Section 6 : n'écris JAMAIS que le dossier est « prêt », « validé » ou « conforme » : le statut est
  ajouté automatiquement et la validation est faite ensuite par un humain.
  N'affirme pas qu'une consultation préalable de l'autorité de contrôle est exclue.
- risques_residuels : laisse cette chaîne VIDE, elle est générée automatiquement.
- N'indique AUCUNE date d'entrée en application de l'AI Act : le calendrier est ajouté automatiquement.
- Pas de texte à compléter, pas de crochets. Ton professionnel et précis.
- articles_cites : la liste des articles cités, au format « art. N RGPD » ou « art. N AI Act »."""

MARQUEUR_ART22 = "\nPoint à confirmer (art. 22 RGPD)"
MARQUEUR_ART22_CONSTAT = "\nConstat (art. 22 RGPD)"
MARQUEUR_VERDICT_AIPD = "\nVerdict AIPD (calculé par le code) :"
MARQUEUR_STATUT = "\nStatut de l'analyse à la rédaction :"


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
    description = getattr(getattr(etat, "entree", None), "description", "") or ""
    questions = questions_supervision_humaine(str(description))
    if sup.presente == "inconnu":
        constat = ("Point à confirmer (art. 22 RGPD) : la supervision humaine est à préciser : les informations "
                   "fournies ne permettent pas de savoir si elle couvre aussi les personnes écartées ou moins bien "
                   "classées, ni si elle constitue une intervention humaine effective.")
    else:
        constat = ("Point à confirmer (art. 22 RGPD) : la supervision humaine décrite ne précise pas si elle couvre aussi "
                   "les personnes écartées ou moins bien classées, ni si elle constitue une intervention humaine effective.")
    return (constat
            + decrite +
            " Informations manquantes à préciser, sans présumer des réponses : " + " ".join(questions) +
            " Si la supervision ne couvre pas ces décisions ou ne permet pas une intervention humaine effective, "
            "le caractère exclusivement automatisé de ces décisions doit être analysé au regard de l'art. 22 RGPD "
            "avant validation.")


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
        if c.supervision_humaine.presente == "inconnu":
            pts.append("supervision humaine à préciser (art. 22 RGPD)")
        else:
            pts.append("couverture de la supervision humaine à confirmer (art. 22 RGPD)")
    if ev.niveau_ai_act == "haut_risque" and c.supervision_humaine.presente == "non":
        pts.append("absence de contrôle humain décrite : écart avec l'art. 14 AI Act (système à haut risque)")
    if c.informations_manquantes:
        pts.append("informations manquantes : " + " ; ".join(c.informations_manquantes))
    return pts


STATUT_NON_VALIDE = (
    "Statut de l'analyse à la rédaction : non validée, sous réserve. Ce rapport constitue une analyse préparatoire "
    "et ne constitue pas une validation de conformité. La décision finale appartient au responsable du "
    "traitement après examen des réserves et avis du DPO."
)


def statut_dossier(points: list[str]) -> str:
    if points:
        return (STATUT_NON_VALIDE + " Réserves et points à traiter : "
                + " ; ".join(points) + ".")
    return (STATUT_NON_VALIDE
            + " Aucun point bloquant identifié : dossier à soumettre à la validation humaine.")


def verdict_aipd_texte(etat: EtatAudit) -> str:
    """Verdict AIPD calculé par l'Agent 3, injecté par le code dans la section 6."""
    ev = etat.evaluation
    motif = str(getattr(ev, "motif_aipd", "") or "").strip().rstrip(".").strip()
    suffixe = f" Motif : {motif}." if motif else ""
    if ev.aipd_obligatoire:
        return f"{MARQUEUR_VERDICT_AIPD} L'AIPD est obligatoire au titre de l'art. 35 RGPD.{suffixe}"
    return f"{MARQUEUR_VERDICT_AIPD} L'AIPD n'est pas obligatoire mais recommandée.{suffixe}"


_AIPD_MENTION = re.compile(r"\b(?:aipd|analyse d.impact)\b", re.I)
_AIPD_OBLIGATOIRE = re.compile(r"obligatoir", re.I)
_AIPD_NEGATION = re.compile(r"\b(?:non|pas|nullement)\b[^.;\n]{0,40}$", re.I)
_AIPD_FACULTATIVE = re.compile(r"\bfacultative\b", re.I)


def _verdict_aipd_phrase(phrase: str) -> tuple[bool, bool]:
    t = phrase.lower().replace("’", "'")
    oblig = non_oblig = False
    for mention in _AIPD_MENTION.finditer(t):
        segment = t[mention.end():]
        for mot in _AIPD_OBLIGATOIRE.finditer(segment):
            avant = segment[max(0, mot.start() - 45):mot.start()]
            if _AIPD_NEGATION.search(avant):
                non_oblig = True
            else:
                oblig = True
        if _AIPD_FACULTATIVE.search(segment):
            non_oblig = True
    return oblig, non_oblig


def _sans_verdict_aipd_contraire(texte: str, obligatoire: bool) -> str:
    """Retire de la section 6 les phrases de verdict contraires au calcul de l'Agent 3."""
    phrases = re.split(r"(?<=[.!?])\s+", texte.strip())
    gardees = []
    for phrase in phrases:
        dit_oblig, dit_non_oblig = _verdict_aipd_phrase(phrase)
        if (obligatoire and dit_non_oblig) or (not obligatoire and dit_oblig):
            continue
        gardees.append(phrase)
    return " ".join(gardees)


PHRASE_ADEQUATION_ETATS_UNIS = (
    "Vérifier si le destinataire est certifié au EU-US Data Privacy Framework (art. 45 RGPD) ; "
    "à défaut, prévoir des garanties au titre de l'art. 46 RGPD."
)
_ETATS_UNIS = re.compile(r"\b(?:etats[- ]?unis|usa|united\s+states|amerique)\b")
_ABSENCE_ADEQUATION = re.compile(
    r"\b(?:absence|inexistence|defaut|depourvu)\b[^.;!?\n]{0,50}"
    r"\b(?:adequation|niveau\s+de\s+protection\s+adequat)\b"
    r"|\b(?:aucune?|pas|jamais|sans|ni)\b[^.;!?\n]{0,45}"
    r"\b(?:adequation|niveau\s+de\s+protection\s+adequat)\b"
    r"|\b(?:adequation|niveau\s+de\s+protection\s+adequat)\b[^.;!?\n]{0,35}"
    r"\b(?:inexistante?s?|absente?s?|nulle?s?|non\s+applicable|n[' ]est\s+pas)\b"
)


def _transfert_vers_etats_unis(etat: EtatAudit) -> bool:
    """Vrai si la cartographie ou la description mentionne les États-Unis."""
    c = getattr(etat, "cartographie", None)
    if c is None:
        return False
    morceaux = []
    for f in getattr(c, "flux", []) or []:
        morceaux += [getattr(f, "destination_pays", ""), getattr(f, "destination", ""),
                     getattr(f, "description", "")]
    for x in getattr(c, "composants_ia_detail", []) or []:
        morceaux += [getattr(x, "pays_hebergement", ""), getattr(x, "nom", "")]
    for s in getattr(c, "stockage", []) or []:
        morceaux.append(getattr(s, "pays", ""))
    entree = getattr(etat, "entree", None)
    morceaux += [getattr(entree, "pays_hebergement", "") or "", getattr(entree, "description", "") or ""]
    return bool(_ETATS_UNIS.search(norm(" ".join(str(m or "") for m in morceaux))))


def _phrase_affirme_absence_adequation(phrase: str, transfert_us: bool) -> bool:
    t = norm(str(phrase or ""))
    if not _ABSENCE_ADEQUATION.search(t):
        return False
    return transfert_us or bool(_ETATS_UNIS.search(t)) or "openai" in t


def _neutraliser_adequation_us(texte: str, transfert_us: bool) -> str:
    """Remplace toute phrase affirmant l'absence d'adéquation pour les États-Unis par la vérification DPF."""
    brut = str(texte or "")
    if not brut.strip():
        return texte
    phrases = re.split(r"(?<!art\.)(?<=[.!?])\s+", brut.strip())
    if not any(_phrase_affirme_absence_adequation(p, transfert_us) for p in phrases):
        return texte
    deja = PHRASE_ADEQUATION_ETATS_UNIS in brut
    gardees = []
    inseree = deja
    for phrase in phrases:
        if phrase and _phrase_affirme_absence_adequation(phrase, transfert_us):
            if not inseree:
                gardees.append(PHRASE_ADEQUATION_ETATS_UNIS)
                inseree = True
            continue
        if phrase:
            gardees.append(phrase)
    if not inseree:
        gardees.append(PHRASE_ADEQUATION_ETATS_UNIS)
    return " ".join(gardees).strip()


def risques_residuels_texte(etat: EtatAudit) -> str:
    """Les niveaux initiaux sont calculés ; le niveau résiduel n'est PAS évalué par le système."""
    ev = etat.evaluation
    transfert_us = _transfert_vers_etats_unis(etat)
    lignes = []
    for r in ev.proposition.risques:
        mesures = [str(m).strip() for m in r.mesures if str(m).strip()]
        remplacee = any(_phrase_affirme_absence_adequation(m, transfert_us) for m in mesures)
        gardees = [m for m in mesures if not _phrase_affirme_absence_adequation(m, transfert_us)]
        morceaux = []
        if gardees:
            morceaux.append("Mesures prévues : " + ", ".join(gardees) + ".")
        if remplacee and not any(PHRASE_ADEQUATION_ETATS_UNIS in m for m in gardees):
            morceaux.append(PHRASE_ADEQUATION_ETATS_UNIS)
        morceaux.append("Niveau résiduel : non évalué, à déterminer par le DPO après mise en œuvre effective des mesures.")
        lignes.append(
            f"{LIBELLES_RISQUE[r.type]} : niveau initial {r.niveau} (gravité {r.gravite}/4, vraisemblance "
            f"{r.vraisemblance}/4). " + " ".join(morceaux)
        )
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


PHRASE_MESURES_A_EVALUER = (
    "Les mesures techniques et organisationnelles prévues visent à réduire ces risques ; leur efficacité "
    "reste à évaluer par le DPO après mise en œuvre effective."
)

_CLAIMS_COUVERTURE_RISQUES = (
    (re.compile(
        r"\b(?:ces\s+)?risques?\b[^.;!?\n]{0,100}?\b(?:sont|est|seront|sera|semble(?:nt)?|restent?|"
        r"deviennent?|devient)\s+(?:[^.;!?\n]{0,25}\s+)?(?:couverts?|couverte?s?|ma[iî]tris[ée]e?s?|"
        r"sous\s+contr[oô]le|neutralis[ée]e?s?|[ée]limin[ée]e?s?|acceptables?|nuls?|inexistants?|"
        r"n[ée]gligeables?)\b"), True),
    (re.compile(
        r"\b(?:risques?\s+r[ée]siduels?|risque\s+r[ée]siduel|niveau\s+r[ée]siduel)\b[^.;!?\n]{0,60}?"
        r"\b(?:ma[iî]tris[ée]e?s?|couverts?|couverte?s?|sous\s+contr[oô]le|faibles?|acceptables?|nuls?|"
        r"inexistants?|n[ée]gligeables?)\b"), True),
    (re.compile(
        r"\b(?:mesures?|dispositifs?|contr[oô]les?)\b[^.;!?\n]{0,80}?\b(?:couvrent|ma[iî]trisent|"
        r"neutralisent|[ée]liminent|garantissent|assurent|permettent\s+de\s+(?:couvrir|ma[iî]triser|"
        r"neutraliser|[ée]liminer|garantir|assurer))\b[^.;!?\n]{0,60}?\b(?:risques?|menaces?)\b"), True),
    (re.compile(
        r"\b(?:couverture|ma[iî]trise|neutralisation|[ée]limination|r[ée]duction)\b[^.;!?\n]{0,50}?"
        r"\b(?:des\s+risques?|du\s+risque)\b[^.;!?\n]{0,30}?\b(?:est|sont|sera|seront|semble)\s+"
        r"(?:[^.;!?\n]{0,15}\s+)?(?:assur[ée]e?s?|garantie?s?|compl[eè]te?s?|totale?s?)\b"), True),
    (re.compile(
        r"\bgr[aâ]ce\s+(?:à|a)\s+(?:ces\s+)?mesures\b[^.;!?\n]{0,60}?\b(?:les\s+)?risques?\b"
        r"[^.;!?\n]{0,30}?\b(?:sont|seront|deviennent)\s+(?:[^.;!?\n]{0,15}\s+)?"
        r"(?:couverts?|ma[iî]tris[ée]e?s?|nuls?|neutralis[ée]e?s?)\b"), True),
    (re.compile(
        r"\b(?:mesures?|dispositifs?)\b[^.;!?\n]{0,80}?\b(?:r[ée]duisent|ram[eè]nent)\b"
        r"[^.;!?\n]{0,40}?\brisques?\b[^.;!?\n]{0,30}?\b(?:à|a)\s+un\s+niveau\s+"
        r"(?:acceptable|faible|n[ée]gligeable)\b"), True),
    # « aucun risque résiduel », « pas de risque résiduel » : affirmation de niveau résiduel nul.
    (re.compile(r"\b(?:aucun|pas\s+de|sans)\s+(?:risque\s+r[ée]siduel|risques\s+r[ée]siduels)\b"), False),
)
_NEGATION_CLAIM = re.compile(
    r"\b(?:ne|n[' ])\b[^.;!?\n]{0,40}\b(?:pas|aucun\w*|jamais)\b|\b(?:pas|non|jamais)\b")


def _phrase_affirme_couverture(phrase: str) -> bool:
    t = norm(phrase)
    for motif, sensible_negation in _CLAIMS_COUVERTURE_RISQUES:
        for m in motif.finditer(t):
            if sensible_negation and _NEGATION_CLAIM.search(m.group(0)):
                continue
            return True
    return False


def affirmations_couverture_risques(texte: str) -> list[str]:
    """Phrases affirmant une couverture ou maîtrise des risques alors que le résiduel n'est pas évalué."""
    phrases = re.split(r"(?<=[.!?])\s+", str(texte or "").strip())
    return [p for p in phrases if p and _phrase_affirme_couverture(p)]


def _neutraliser_couverture_s3(texte: str) -> str:
    phrases = re.split(r"(?<=[.!?])\s+", str(texte or "").strip())
    gardees: list[str] = []
    retiree = False
    for phrase in phrases:
        if phrase and _phrase_affirme_couverture(phrase):
            retiree = True
        elif phrase:
            gardees.append(phrase)
    if retiree:
        gardees.append(PHRASE_MESURES_A_EVALUER)
    return " ".join(gardees).strip()


_ART50_MENTION = re.compile(r"\bart(?:icle)?s?\.?\s*50\b", re.I)
_ART50_DOUTE = re.compile(r"\b(?:confirmer|incertain|eventuel|hypoth|sous reserve|non etabli)\b")
_ART50_S4_A_CONFIRMER = (
    "Applicabilité de l'art. 50 AI Act : à confirmer. Les éléments fournis ne permettent pas "
    "d'établir une interaction directe avec des personnes ni une génération de contenu synthétique.")


def _art50_est_applicable(etat: EtatAudit) -> bool:
    ev = getattr(etat, "evaluation", None)
    obligations = getattr(ev, "obligations_ai_act", []) or []
    for o in obligations:
        t = norm(str(o))
        if _ART50_MENTION.search(t) and not ("confirmer" in t and "applicabilite" in t):
            return True
    return False


def _neutraliser_art50_non_etaye(aipd: AIPD, etat: EtatAudit) -> None:
    if _art50_est_applicable(etat):
        return
    s4 = _section(aipd, 4)
    if s4 is None:
        return
    phrases = re.split(r"(?<!art\.)(?<=[.!?])\s+", s4.contenu.strip(), flags=re.I)
    gardees: list[str] = []
    retiree = False
    for phrase in phrases:
        tn = norm(phrase)
        if phrase and _ART50_MENTION.search(tn) and not _ART50_DOUTE.search(tn):
            retiree = True
            continue
        if phrase:
            gardees.append(phrase)
    a_doute = any(_ART50_MENTION.search(norm(p)) and _ART50_DOUTE.search(norm(p)) for p in gardees)
    if retiree:
        if not a_doute:
            gardees.append(_ART50_S4_A_CONFIRMER)
        s4.contenu = " ".join(gardees).strip()
    elif not a_doute:
        s4.contenu = (s4.contenu.rstrip() + "\n" + _ART50_S4_A_CONFIRMER).strip()


def _completer_obligations_section4(aipd: AIPD, etat: EtatAudit) -> None:
    s4 = _section(aipd, 4)
    if s4 is None:
        return
    ev = getattr(etat, "evaluation", None)
    obligations = [str(o).strip() for o in (getattr(ev, "obligations_ai_act", []) or []) if str(o).strip()]
    if not obligations:
        return
    present = norm(s4.contenu)
    manquantes = [o for o in obligations if norm(o) not in present]
    if manquantes:
        s4.contenu = (s4.contenu.rstrip() + "\nObligations AI Act (reprises de l'évaluation) : "
                      + " ; ".join(manquantes) + ".")


def _ajouter_calendrier(aipd: AIPD, etat: EtatAudit) -> None:
    """Le CODE ajoute le calendrier AI Act à la section 4 (sans doublon)."""
    texte = etat.evaluation.calendrier_ai_act
    s4 = _section(aipd, 4)
    if texte and s4 is not None and "Calendrier d'application" not in s4.contenu:
        s4.contenu = s4.contenu.rstrip() + "\n" + texte


# ---------------------------------------------------------------------------
# Formulations que le rapport ne doit pas affirmer (testables sans LLM)
# ---------------------------------------------------------------------------

_DECOUPE_PHRASES = re.compile(r"(?<!art\.)(?<=[.!?])\s+")
_META_SYSTEME = re.compile(r"ajoutee?s?\s+automatiquement|ajoutee?s?\s+par\s+le\s+code")
_BASE_RETENUE = re.compile(r"\bbases?\s+legales?\b[^.;!?\n]{0,40}?\b(?:retenue?s?|choisie?s?)\b")
_RETENU = re.compile(r"\b(retenue?s?|choisie?s?)\b", re.I)
_RESPECT_AFFIRME = re.compile(
    r"\b(?:traitements?|systemes?|cabinet|organisation|responsable)\b[^.;!?\n]{0,60}?\brespect(?:e|ent)\b")
_OBJET_RESPECT = re.compile(
    r"\b(?:principes?|minimisation|limitation|art\.?\s*5|exigences?|obligations?|reglement|rgpd)\b")
PHRASE_BASE_A_CONFIRMER = (
    "Cette base légale est proposée par l'analyse ; elle reste à confirmer par le responsable du traitement.")


def _par_phrases(texte: str, transformer) -> str:
    """Applique `transformer(phrase) -> str | None` à chaque phrase (None = phrase retirée), ligne par ligne."""
    lignes = []
    for ligne in str(texte or "").split("\n"):
        phrases = [p for p in _DECOUPE_PHRASES.split(ligne.strip()) if p]
        rendues = [r for r in (transformer(p) for p in phrases) if r]
        lignes.append(" ".join(rendues))
    return "\n".join(lignes).strip()


def _retirer_meta_systeme(texte: str) -> str:
    """Retire les phrases qui décrivent le fonctionnement du système (« note ajoutée automatiquement »)."""
    return _par_phrases(texte, lambda p: None if _META_SYSTEME.search(norm(p)) else p)


def _base_legale_proposee(texte: str) -> str:
    """« base légale retenue » devient « proposée » et la phrase précise qu'elle reste à confirmer."""
    ajoutee = [False]

    def transformer(phrase: str):
        if not _BASE_RETENUE.search(norm(phrase)):
            return phrase
        phrase = _RETENU.sub(lambda m: "proposées" if m.group(1).lower().endswith("s") else "proposée", phrase)
        if ajoutee[0]:
            return phrase
        ajoutee[0] = True
        return phrase + " " + PHRASE_BASE_A_CONFIRMER

    return _par_phrases(texte, transformer)


def _conformite_non_affirmee(texte: str) -> str:
    """« le traitement respecte le principe… » devient « doit respecter » : aucune preuve de respect."""
    def transformer(phrase: str):
        n = norm(phrase)
        if _RESPECT_AFFIRME.search(n) and _OBJET_RESPECT.search(n):
            phrase = re.sub(r"\brespectent\b", "doivent respecter", phrase)
            phrase = re.sub(r"\brespecte\b", "doit respecter", phrase)
        return phrase

    return _par_phrases(texte, transformer)


def finaliser(aipd: AIPD, etat: EtatAudit) -> AIPD:
    """Le code garantit libellés, section 3, art. 22, section 4, statut, risques résiduels et calendrier (idempotent)."""
    transfert_us = _transfert_vers_etats_unis(etat)
    for section in aipd.sections:
        section.contenu = section.contenu.replace("haut_risque", "haut risque")
        section.contenu = _retirer_meta_systeme(section.contenu)
        section.contenu = _base_legale_proposee(section.contenu)
        section.contenu = _conformite_non_affirmee(section.contenu)
        section.contenu = _neutraliser_adequation_us(section.contenu, transfert_us)
    aipd.risques_residuels = risques_residuels_texte(etat)

    s2 = _section(aipd, 2)
    if s2 is not None and transfert_us and PHRASE_ADEQUATION_ETATS_UNIS not in s2.contenu:
        s2.contenu = (s2.contenu.rstrip() + " " + PHRASE_ADEQUATION_ETATS_UNIS).strip()

    s3 = _section(aipd, 3)
    if s3 is not None:
        s3.contenu = _neutraliser_couverture_s3(s3.contenu)

    s2 = _section(aipd, 2)
    if s2 is not None and art22_a_confirmer(etat):
        base = s2.contenu
        for marqueur in (MARQUEUR_ART22, MARQUEUR_ART22_CONSTAT):
            base = base.split(marqueur)[0]
        base = _sans_phrases(base, (r"exclusivement automatis", r"[ée]carte le caract[èe]re"))
        s2.contenu = (base + "\n" + note_art22(etat)).strip()

    _neutraliser_art50_non_etaye(aipd, etat)
    _completer_obligations_section4(aipd, etat)

    s6 = _section(aipd, 6)
    if s6 is not None:
        base = s6.contenu.split(MARQUEUR_STATUT)[0]
        base = base.split(MARQUEUR_VERDICT_AIPD)[0]
        base = _sans_phrases(base, (
            r"pr[êe]te? pour validation", r"jug[ée]e? pr[êe]te?", r"est valid[ée]e?\b",
            r"\b(?:dossier|syst[èe]me|traitement)\b[^.;\n]{0,40}\b(?:est|semble|sera|sont)\b[^.;\n]{0,20}\bconformes?\b",
            r"\bconformit[ée]\b[^.;\n]{0,25}\b(?:est\s+)?(?:garantie|assur[ée]e|attest[ée]e|d[ée]montr[ée]e|valid[ée]e)\b",
            r"\b(?:certifi[ée]e?|d[ée]clar[ée]e?)\s+conformes?\b",
        ))
        base = _sans_verdict_aipd_contraire(base, bool(etat.evaluation.aipd_obligatoire))
        s6.contenu = (base.rstrip() + "\n" + verdict_aipd_texte(etat)
                      + "\n" + statut_dossier(points_a_traiter(etat))).strip()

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
    if any("art. 50" in o for o in ev.obligations_ai_act):
        cites.append("art. 50 AI Act")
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