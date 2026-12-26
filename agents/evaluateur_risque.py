"""Agent 3 — Évaluateur-Risque.

Principe clé (Chapitres 1 et 2) : le LLM JUGE, le CODE CALCULE.
- Le LLM propose : domaine de l'annexe III, 9 critères G29 en 0/1, 3 risques CNIL notés 1-4.
- Le code décide : niveau AI Act, obligations, total G29, AIPD obligatoire, niveau global,
  calendrier d'application de l'AI Act.
- Le code corrige aussi les critères G29 qui se déduisent de la cartographie (fait structuré)
  et trace chaque correction dans `corrections_code`.
- Le code vérifie que les 3 risques CNIL sont bien distincts.
- Filet de sécurité : si la description contient explicitement une pratique interdite évidente
  (notation sociale), le code la retient même si le LLM ne l'a pas signalée (correction tracée).

Limites assumées (à citer dans le rapport / la soutenance) :
- La classification « haut risque » est prudente : toute détection d'un domaine de l'annexe III
  entraîne ce niveau ; les dérogations de l'art. 6(3) de l'AI Act ne sont pas évaluées
  automatiquement (elles exigent une analyse humaine).
- Le seuil de deux critères G29 (WP248) est un indicateur, pas une règle juridique absolue.
- La grille de niveau de risque (gravité x vraisemblance) est une convention du projet.
"""
import re

import config
from agents.preuves import INFO_INDICE_ECHELLE
from agents import heuristiques as h
from core.llm import appeler_json
from schemas.audit import (CriteresG29, EtatAudit, EvaluationRisque, Extrait, PropositionRisque, RisqueCNIL)
from rag.search import formater_extraits, rechercher

SYSTEME = """Tu es l'Évaluateur-Risque, expert AI Act et méthode PIA de la CNIL.
À partir de la description, de la cartographie, de l'analyse de base légale et des extraits fournis :
1) AI Act : indique si le système relève d'une pratique interdite (art. 5), son domaine de l'annexe III
   ("aucun" sinon), s'il interagit directement avec des personnes et s'il génère du contenu synthétique ;
   justifie en citant les articles.
2) Note chacun des 9 critères du G29 par 0 ou 1 (sans les additionner).
3) Évalue EXACTEMENT 3 risques CNIL, UN SEUL de chaque type : acces_illegitime, modification_non_desiree,
   disparition_donnees ;
   pour chacun : sources de risque, impacts sur les personnes, gravité (1-4), vraisemblance (1-4),
   mesures concrètes. Reste prudent et justifié."""

TYPES_RISQUE = {"acces_illegitime", "modification_non_desiree", "disparition_donnees"}

# Libellés lisibles des 9 critères du G29 (WP248). Les clés DOIVENT correspondre
# exactement aux champs de schemas.audit.CriteresG29 (vérifié par un test).
LIBELLES_G29 = {
    "evaluation_notation": "Évaluation ou notation (profilage, scoring)",
    "decision_automatique_effet_juridique": "Décision automatisée avec effet juridique ou similaire",
    "surveillance_systematique": "Surveillance systématique",
    "donnees_sensibles": "Données sensibles ou à caractère hautement personnel",
    "grande_echelle": "Traitement à grande échelle",
    "croisement_donnees": "Croisement ou combinaison de jeux de données",
    "personnes_vulnerables": "Personnes vulnérables",
    "usage_innovant": "Usage innovant ou nouvelle solution technologique",
    "exclusion_droit_service": "Traitement pouvant exclure d'un droit, d'un service ou d'un contrat",
}

OBLIGATIONS = {
    "interdit": ["Retrait ou abandon du système : pratique interdite (AI Act, art. 5)"],
    "haut_risque": [
        "Système de gestion des risques (AI Act, art. 9)",
        "Gouvernance et qualité des données, examen des biais (art. 10)",
        "Documentation technique (art. 11)",
        "Journalisation automatique des événements (art. 12)",
        "Transparence et notice pour les déployeurs (art. 13)",
        "Contrôle humain effectif (art. 14)",
        "Exactitude, robustesse et cybersécurité (art. 15)",
        "Obligations des déployeurs (art. 26)",
    ],
    "transparence": ["Informer les personnes qu'elles interagissent avec une IA / marquer les contenus (art. 50)"],
    "minimal": ["Aucune obligation spécifique ; maîtrise de l'IA du personnel (art. 4) et codes de conduite volontaires"],
}


def calendrier_ai_act(niveau: str, transparence: bool) -> tuple[str, str]:
    """Calendrier d'application (calculé par le code, pas par le LLM).

    Source : règlement (UE) 2026/1744 du 8 juillet 2026 (publié au JOUE le 24 juillet 2026,
    entré en vigueur le 27 juillet 2026) : les exigences des systèmes à haut risque de l'annexe III
    s'appliquent à compter du 2 décembre 2027 (initialement 2 août 2026). Ce règlement ajoute
    aussi des interdictions à l'art. 5, applicables depuis le 2 décembre 2026.
    À revérifier sur EUR-Lex (texte officiel) avant la version finale.
    Le texte évite volontairement toute référence « art. N AI Act » non couverte par le corpus RAG.
    """
    if niveau == "haut_risque":
        echeance = "2 décembre 2027"
        texte = (
            "Calendrier d'application : les exigences applicables aux systèmes à haut risque de l'annexe III "
            "(art. 9 à 15 et 26 AI Act) s'appliquent à compter du 2 décembre 2027, le règlement (UE) 2026/1744 "
            "ayant reporté la date initiale du 2 août 2026. Le système doit être conforme à cette échéance ; "
            "il est recommandé de préparer dès maintenant la documentation technique, la journalisation "
            "et la procédure de contrôle humain."
        )
        if transparence:
            texte += " Les obligations de transparence du chapitre IV sont applicables depuis le 2 août 2026."
        return echeance, texte
    if niveau == "interdit":
        return ("2 février 2025 (déjà applicable)",
                "Calendrier d'application : les pratiques interdites sont applicables depuis le 2 février 2025 ; "
                "les interdictions complémentaires introduites par le règlement (UE) 2026/1744 "
                "sont applicables depuis le 2 décembre 2026.")
    if niveau == "transparence":
        return ("2 août 2026 (déjà applicable)",
                "Calendrier d'application : les obligations de transparence du chapitre IV de l'AI Act "
                "sont applicables depuis le 2 août 2026.")
    return ("Aucune échéance spécifique",
            "Calendrier d'application : aucune échéance spécifique, le système n'est ni interdit, "
            "ni à haut risque, ni soumis à des obligations de transparence.")


# Pratiques interdites évidentes (art. 5 AI Act) détectées par le code, en filet de sécurité
# derrière le LLM. Liste volontairement courte : seuls des termes sans ambiguïté y figurent.
_MARQUEURS_INTERDITS = (
    (re.compile(r"notation sociale|score social|scoring social|credit social"),
     "notation sociale (art. 5 AI Act)"),
)
_NEGATION_AVANT = re.compile(r"\b(pas|aucun\w*|sans|jamais|interdit\w*|evite\w*|exclu\w*)\b")


def pratique_interdite_evidente(description: str) -> str | None:
    """Renvoie le libellé d'une pratique interdite explicitement décrite, sinon None.

    Une négation dans les 40 caractères qui précèdent (« aucune notation sociale ») annule la détection.
    """
    texte = h.norm(description)
    for motif, libelle in _MARQUEURS_INTERDITS:
        for m in motif.finditer(texte):
            avant = texte[max(0, m.start() - 40):m.start()]
            if not _NEGATION_AVANT.search(avant):
                return libelle
    return None


def verifier_risques(prop: PropositionRisque) -> None:
    """Exactement un risque de chaque type CNIL, sinon ValueError."""
    types = [r.type for r in prop.risques]
    if set(types) != TYPES_RISQUE or len(types) != len(set(types)):
        manquants = sorted(TYPES_RISQUE - set(types))
        raise ValueError(
            f"Les 3 risques CNIL doivent être distincts (types reçus : {types}"
            + (f" ; manquants : {manquants}" if manquants else "") + ")."
        )


def _dedoublonner(extraits: list[Extrait]) -> list[Extrait]:
    """Garde un extrait par (source, article, document, page), sans le texte (allège l'état)."""
    vus, resultat = set(), []
    for e in extraits:
        cle = (e.source, e.article, e.document, e.page)
        if cle in vus:
            continue
        vus.add(cle)
        resultat.append(e.model_copy(update={"texte": ""}))
    return resultat


def _mock(etat: EtatAudit) -> PropositionRisque:
    c, d = etat.cartographie, etat.entree.description
    domaine = h.domaine_annexe_iii(d)
    interdit = h.contient(d, "notation sociale", "manipulation subliminale", "emotions des salaries",
                          "emotions des eleves", "moissonnage")
    g = 3 if (c.a_donnees_sensibles or domaine != "aucun") else 2
    v_acces = 3 if c.a_transferts_hors_ue else 2
    criteres = CriteresG29(
        evaluation_notation=int(h.contient(d, "score", "notation", "evalue", "profil", "classe", "=tri")),
        decision_automatique_effet_juridique=int(c.decisions_automatisees is True),
        surveillance_systematique=int(h.contient(d, "surveillance", "camera", "videosurveillance", "suivi continu")),
        donnees_sensibles=int(c.a_donnees_sensibles),
        grande_echelle=int(c.grande_echelle is True),
        croisement_donnees=int(h.contient(d, "croise", "combine", "plusieurs sources")),
        personnes_vulnerables=int(c.personnes_vulnerables is True),
        usage_innovant=int(h.contient(d, "=ia", "llm", "agent", "apprentissage", "modele")),
        exclusion_droit_service=int(h.contient(d, "refus", "rejet", "eligibilite", "acces au credit")),
    )
    risques = [
        RisqueCNIL(type="acces_illegitime", sources_risque=["Attaquant externe", "Fournisseur d'API", "Injection de prompt"],
                   impacts=["Divulgation de données personnelles"], gravite=g, vraisemblance=v_acces,
                   mesures=["Chiffrement en transit et au repos", "Pseudonymisation avant envoi au LLM",
                            "Contrôle d'accès et journalisation"]),
        RisqueCNIL(type="modification_non_desiree", sources_risque=["Hallucination du modèle", "Erreur humaine"],
                   impacts=["Décision ou rapport erroné concernant une personne"], gravite=g, vraisemblance=2,
                   mesures=["Validation Pydantic des sorties", "Revue humaine avant toute décision"]),
        RisqueCNIL(type="disparition_donnees", sources_risque=["Panne", "Suppression accidentelle"],
                   impacts=["Perte de traçabilité de l'analyse"], gravite=2, vraisemblance=1,
                   mesures=["Sauvegardes régulières", "Traces JSONL conservées"]),
    ]
    return PropositionRisque(domaine_annexe_iii=domaine, pratique_interdite=interdit,
                             interaction_directe_humains=h.contient(d, "chatbot", "conversation", "assistant", "agent conversationnel"),
                             genere_contenu_synthetique=h.contient(d, "genere des images", "deepfake", "synthese vocale", "genere du texte"),
                             justification_ai_act=f"Domaine annexe III détecté : {domaine} (AI Act, art. 6 et annexe III).",
                             criteres_g29=criteres, risques=risques)


# Critères G29 qui dépendent d'un fait de la cartographie (Agent 1) : inconnu = non compté.
CRITERES_SELON_CARTOGRAPHIE = {
    "grande_echelle": "grande_echelle",
    "personnes_vulnerables": "personnes_vulnerables",
    "decision_automatique_effet_juridique": "decisions_automatisees",
}


def informations_insuffisantes(etat: EtatAudit) -> list[str]:
    """Ce qui manque pour conclure avec certitude (calculé par le code, jamais par le LLM)."""
    c, b = etat.cartographie, etat.base_legale
    infos: list[str] = []
    for champ, libelle in (("grande_echelle", "traitement à grande échelle"),
                           ("personnes_vulnerables", "présence de personnes vulnérables"),
                           ("decisions_automatisees", "décisions automatisées")):
        if champ == "grande_echelle" and INFO_INDICE_ECHELLE in c.informations_manquantes:
            infos.append(f"Critère G29 « {libelle} » à qualifier : indice présent dans la description")
        elif getattr(c, champ) is None:
            infos.append(f"Critère G29 « {libelle} » non établi par la cartographie : "
                         "à qualifier (non compté dans le total)")
    a_verifier = [f for f in c.flux if f.statut_transfert == "a_verifier"]
    if a_verifier:
        infos.append("Localisation à vérifier pour : " + " ; ".join(f.destination for f in a_verifier))
    if b is not None:
        sans_base = [a.finalite for a in b.analyses if a.base_legale is None]
        if sans_base:
            infos.append("Base légale non déterminée pour : " + " ; ".join(sans_base))
    infos += [f"Cartographie : {m}" for m in c.informations_manquantes]
    return infos


def appliquer_regles(prop: PropositionRisque, etat: EtatAudit,
                     sources: list[Extrait] | None = None) -> EvaluationRisque:
    """Partie déterministe (bloc VERT) : testable unitairement."""
    verifier_risques(prop)
    c = etat.cartographie

    # 1) Correction des critères G29 déductibles de la cartographie (fait > avis du LLM).
    #    Le critère « données sensibles ou hautement personnelles » du G29 couvre aussi les
    #    données pénales (art. 10 RGPD) : la cartographie les distingue de l'art. 9, mais elles
    #    comptent bien pour ce critère.
    avant = prop.criteres_g29
    crit = avant.model_copy(update={
        "donnees_sensibles": int(c.a_donnees_sensibles or c.a_donnees_penales or avant.donnees_sensibles),
    })
    # None : ni « Oui » ni « Non ». Le critère n'est pas compté et le rapport l'affiche « Non établi ».
    # True : compté. False : l'avis du LLM est conservé (comportement inchangé).
    non_etablis = []
    for critere, champ in CRITERES_SELON_CARTOGRAPHIE.items():
        valeur = getattr(c, champ)
        if valeur is None:
            non_etablis.append(critere)
            crit = crit.model_copy(update={critere: 0})
        elif valeur is True:
            crit = crit.model_copy(update={critere: 1})
    corrections = [
        f"Critère « {LIBELLES_G29[k]} » passé de 0 à 1 d'après la cartographie"
        for k in LIBELLES_G29 if getattr(avant, k) == 0 and getattr(crit, k) == 1
    ]
    corrections += [
        f"Critère « {LIBELLES_G29[k]} » proposé par le modèle mais non compté : "
        "non établi par la cartographie, à qualifier"
        for k in non_etablis if getattr(avant, k) == 1
    ]
    prop = prop.model_copy(update={"criteres_g29": crit})

    # 1 bis) Filet de sécurité : pratique interdite évidente non signalée par le LLM.
    interdite = pratique_interdite_evidente(etat.entree.description)
    if interdite and not prop.pratique_interdite:
        prop = prop.model_copy(update={"pratique_interdite": True})
        corrections.append(f"Pratique interdite retenue par le code d'après la description : {interdite}")

    # 2) Niveau AI Act (classification prudente : dérogations de l'art. 6(3) non évaluées)
    if prop.pratique_interdite:
        niveau = "interdit"
    elif prop.domaine_annexe_iii != "aucun":
        niveau = "haut_risque"
    elif prop.interaction_directe_humains or prop.genere_contenu_synthetique:
        niveau = "transparence"
    else:
        niveau = "minimal"
    transparence = prop.interaction_directe_humains or prop.genere_contenu_synthetique
    obligations = list(OBLIGATIONS[niveau])
    if niveau == "haut_risque" and transparence:
        obligations += OBLIGATIONS["transparence"]
    echeance, calendrier = calendrier_ai_act(niveau, transparence)

    # 3) AIPD requise ? Règle de décision du projet : au moins 2 critères G29 (indicateur WP248,
    #    à apprécier selon le contexte) ; ou système à haut risque / interdit.
    total = crit.total()
    if total >= 2:
        aipd, motif = True, f"{total} critères G29 remplis (seuil : 2, indicateur WP248 à apprécier selon le contexte)"
    elif niveau == "haut_risque":
        aipd, motif = True, ("Système à haut risque au sens de l'AI Act traitant des données personnelles : "
                             "AIPD retenue par prudence (règle de décision du projet)")
    elif niveau == "interdit":
        aipd, motif = True, ("Système relevant d'une pratique interdite : retrait recommandé ; "
                             "analyse conservée à titre documentaire")
    else:
        aipd, motif = False, f"{total} critère(s) G29 rempli(s) : AIPD non requise selon la règle du projet mais recommandée"

    if non_etablis:
        motif += (" ; critère(s) non établi(s), à qualifier : "
                  + ", ".join(LIBELLES_G29[k] for k in non_etablis))
        if not aipd and total + len(non_etablis) >= 2:
            motif += " (la conclusion sur l'AIPD peut changer après qualification)"

    # 4) Niveau de risque global = le pire des 3 risques CNIL
    ordre = {"faible": 0, "modéré": 1, "élevé": 2}
    pire = max((r.niveau for r in prop.risques), key=ordre.get)

    return EvaluationRisque(proposition=prop, niveau_ai_act=niveau, obligations_ai_act=obligations,
                            total_g29=total, aipd_obligatoire=aipd, motif_aipd=motif,
                            niveau_risque_global=pire, echeance_ai_act=echeance,
                            calendrier_ai_act=calendrier,
                            sources_consultees=_dedoublonner(sources or []),
                            corrections_code=corrections,
                            informations_insuffisantes=informations_insuffisantes(etat))


def _proposer(etat: EtatAudit, utilisateur: str, etape: str) -> PropositionRisque:
    return appeler_json(systeme=SYSTEME, utilisateur=utilisateur, schema=PropositionRisque,
                        modele=config.MODELE_GRAND, mock=lambda: _mock(etat),
                        etape=etape, id_execution=etat.id_execution)


def executer(etat: EtatAudit) -> dict:
    extraits = (rechercher("annexe III domaines haut risque classification", k=2, sources=["AI Act"])
                + rechercher("pratiques interdites transparence", k=2, sources=["AI Act"])
                + rechercher("critères G29 AIPD obligatoire gravité vraisemblance risques", k=3, sources=["CNIL"]))
    utilisateur = (f"Description : {etat.entree.description}\n\n"
                   f"Cartographie :\n{etat.cartographie.model_dump_json(indent=1)}\n\n"
                   f"Base légale :\n{etat.base_legale.model_dump_json(indent=1, exclude={'sources'})}\n\n"
                   f"Extraits :\n{formater_extraits(extraits)}")
    prop = _proposer(etat, utilisateur, "agent3_evaluateur")
    try:
        verifier_risques(prop)
    except ValueError as err:   # un seul nouvel essai, puis arrêt propre via appliquer_regles
        prop = _proposer(etat, utilisateur + f"\n\nCORRECTION DEMANDÉE : {err} "
                         "Fournis exactement un risque de chaque type.", "agent3_evaluateur_v2")
    return {"evaluation": appliquer_regles(prop, etat, extraits)}