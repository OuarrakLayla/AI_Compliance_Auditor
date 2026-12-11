"""Agent 4 — Rédacteur-AIPD (Générateur du motif Réflexion).

- Itération 0 : rédige un PREMIER BROUILLON (et non « l'AIPD parfaite », Chapitre 1 §6.2).
- Itérations suivantes : réécrit en appliquant la critique (erreurs détectées par le code).
- Le calendrier d'application de l'AI Act est AJOUTÉ PAR LE CODE à la section 4
  (le LLM n'écrit aucune date réglementaire).
Modèle : GRAND (rédaction, raisonnement).
"""
import config
from core.llm import appeler_json
from schemas.audit import AIPD, SECTIONS_AIPD, EtatAudit, SectionAIPD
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
- Section 2 : traite la base légale, l'information des personnes, la sous-traitance et, s'il y a des
  transferts hors UE, leur encadrement (décision d'adéquation puis garanties appropriées, si ces articles
  sont autorisés). Si le système classe ou évalue des personnes, indique si la supervision humaine
  décrite dans la cartographie écarte ou non le caractère exclusivement automatisé de la décision
  (décision individuelle automatisée).
- Cite la sécurité du traitement pour les mesures techniques si l'article est autorisé.
- Section 6 : n'écris JAMAIS que l'AIPD est « validée » : la validation est faite ensuite par un humain.
  Écris « prête pour validation par le responsable du traitement après avis du DPO ».
  N'affirme pas qu'une consultation préalable de l'autorité de contrôle est exclue : indique que le DPO
  doit le confirmer.
- risques_residuels : un court paragraphe par risque (accès illégitime, modification non désirée,
  disparition des données) avec le niveau calculé et les mesures prévues. N'invente aucun nouveau niveau.
- N'indique AUCUNE date d'entrée en application de l'AI Act : le calendrier est ajouté automatiquement.
- Pas de texte à compléter, pas de crochets. Ton professionnel et précis.
- articles_cites : la liste des articles cités, au format « art. N RGPD » ou « art. N AI Act »."""


def _references_autorisees() -> str:
    connus = articles_connus()
    return "\n".join(f"- art. {num} {source} : {objet}"
                     for (source, num), objet in REFERENCES.items() if (source, num) in connus)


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
    transfert = (" Des transferts hors de l'Union européenne ont lieu : ils doivent être encadrés "
                 "(art. 44 RGPD et suivants, clauses contractuelles types ou décision d'adéquation)."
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
            "Prête pour validation par le responsable du traitement après avis du DPO.")),
    ]
    cites = ["art. 5 RGPD", "art. 6 RGPD", "art. 22 RGPD", "art. 35 RGPD", "art. 6 AI Act", "art. 14 AI Act"]
    if imparfait:
        del sections[3]                          # défaut 1 : section AI Act oubliée
        sections[0].contenu += " Voir aussi art. 112 RGPD."   # défaut 2 : article inexistant
        cites.append("art. 112 RGPD")
    return AIPD(titre=f"AIPD — {e.nom}", sections=sections, articles_cites=cites,
                risques_residuels=f"Niveau global {ev.niveau_risque_global} après application du plan d'action.")


def _ajouter_calendrier(aipd: AIPD, etat: EtatAudit) -> None:
    """Le CODE ajoute le calendrier AI Act à la section 4 (sans doublon)."""
    texte = etat.evaluation.calendrier_ai_act
    if not texte:
        return
    for section in aipd.sections:
        if section.titre.strip().startswith("4."):
            if "Calendrier d'application" not in section.contenu:
                section.contenu = section.contenu.rstrip() + "\n" + texte
            return


def executer(etat: EtatAudit) -> dict:
    extraits = (rechercher("analyse d'impact AIPD contenu description nécessité proportionnalité", k=2, sources=["RGPD"])
                + rechercher("méthode PIA quatre parties risques validation", k=2, sources=["CNIL"]))
    donnees = (f"Système : {etat.entree.model_dump_json()}\n\nCartographie :\n{etat.cartographie.model_dump_json(indent=1)}"
               f"\n\nBase légale :\n{etat.base_legale.model_dump_json(indent=1, exclude={'sources'})}"
               f"\n\nÉvaluation (verdicts à reprendre) :\n"
               f"{etat.evaluation.model_dump_json(indent=1, exclude={'sources_consultees', 'calendrier_ai_act', 'echeance_ai_act'})}"
               f"\n\nRéférences autorisées :\n{_references_autorisees()}"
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

    # Le code garantit le libellé lisible, quel que soit le modèle
    for section in aipd.sections:
        section.contenu = section.contenu.replace("haut_risque", "haut risque")
    aipd.risques_residuels = aipd.risques_residuels.replace("haut_risque", "haut risque")
    _ajouter_calendrier(aipd, etat)
    return {"aipd": aipd, "iteration": etat.iteration + 1}