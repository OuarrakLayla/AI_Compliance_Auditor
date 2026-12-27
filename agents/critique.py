"""Critique de l'AIPD (motif Réflexion avec RÉTROACTION EXTERNE, Chapitre 2 §4).

1) Vérifications déterministes (bloc VERT, zéro token) :
   - sections obligatoires présentes ;
   - chaque article cité existe dans le corpus réglementaire (regex + référentiel) ;
   - l'art. 35 RGPD n'est pas présenté comme base légale ;
   - cohérence avec les verdicts calculés par l'Agent 3 ;
   - les 3 risques CNIL sont traités ; transferts hors UE mentionnés si présents ;
   - aucun texte à compléter.
2) Avec un vrai LLM, remarques qualitatives d'un LLM critique (optionnelles).
"""
import re

import config
from agents.heuristiques import norm
from agents.redacteur_aipd import affirmations_couverture_risques
from core.llm import appeler_json
from schemas.audit import SECTIONS_AIPD, AIPD, Critique, EtatAudit
from pydantic import BaseModel
from rag.search import articles_connus

_REF_APRES = re.compile(r"\bart(?:icle)?s?\.?\s*(\d+)[^\n()]{0,25}?\b(RGPD|AI Act)\b", re.I)
# « (AI Act, art. 9) » — mais pas « RGPD, art. 14 AI Act » (le numéro appartient alors à la source qui suit)
_REF_AVANT = re.compile(r"\b(RGPD|AI Act)[ \t]*,[ \t]*art(?:icle)?s?\.?[ \t]*(\d+)(?![\d.]*[ \t]*(?:RGPD|AI Act))", re.I)
_SOURCE = {"rgpd": "RGPD", "ai act": "AI Act"}
# Texte normalisé : « le traitement repose sur l'article 35 », « base légale : art. 35 »
_ART35_BASE = re.compile(
    r"(?:traitement (?:est )?(?:fonde|repose) sur|base legale)[^\n]{0,90}?\bart(?:icle|\.)?\s*35\b")


def extraire_references(texte: str) -> set[tuple[str, str]]:
    refs = {(_SOURCE[s.lower()], n) for n, s in _REF_APRES.findall(texte)}
    refs |= {(_SOURCE[s.lower()], n) for s, n in _REF_AVANT.findall(texte)}
    return refs


def texte_complet(aipd: AIPD) -> str:
    return "\n".join([aipd.titre] + [f"{s.titre}\n{s.contenu}" for s in aipd.sections]
                     + aipd.articles_cites + [aipd.risques_residuels])


_AIPD = re.compile(r"\b(?:aipd|analyse d.impact)\b")
# « non obligatoire », « n'est pas obligatoire », « n'étant pas obligatoirement requise », « facultative »
_NEGATION = re.compile(r"\b(?:non|pas|nullement)\b[^.;\n]{0,40}?\bobligatoir|\bfacultative\b")
_COUPE = re.compile(r"(?<!art)\.\s|[;\n]")
_BASE_DIT_INCERTAINE = re.compile(r"\bbase legale\b(?:[^.;\n]|(?<=art)\.){0,150}?(?:determin|defini|design|etabli|confirm|precis|documente)")
_MANQUE = re.compile(r"manquant|non precis|a preciser|a confirmer|a verifier|a determiner|inconnu|reste a")


def verdict_aipd_exprime(t: str) -> tuple[bool, bool]:
    """(dit « obligatoire », dit « non obligatoire ») d'après les phrases qui parlent de l'AIPD.

    `t` est le texte normalisé (minuscules, sans accents). On regarde la fin de la phrase après chaque
    mention de l'AIPD, pour accepter les formulations équivalentes sans confondre avec une autre
    obligation (ex. « la consultation préalable n'est pas obligatoire »).
    """
    oblig = non_oblig = False
    for m in _AIPD.finditer(t):
        segment = _COUPE.split(t[m.end():m.end() + 150])[0]
        if _NEGATION.search(segment):
            non_oblig = True
        elif "obligatoir" in segment:
            oblig = True
    return oblig, non_oblig


def verifier_coherence_agents(etat: EtatAudit, t: str) -> list[str]:
    """Le rapport doit refléter ce que les agents 1 et 2 ont signalé comme incertain (texte normalisé `t`)."""
    erreurs: list[str] = []
    c, b = etat.cartographie, etat.base_legale
    if b is not None and any(a.base_legale is None for a in b.analyses) and not _BASE_DIT_INCERTAINE.search(t):
        erreurs.append("La base légale n'est pas déterminée par l'Agent 2 : le rapport doit l'indiquer "
                       "(à déterminer, art. 6 RGPD), sans l'inventer.")
    if c is not None and c.informations_manquantes and not _MANQUE.search(t):
        erreurs.append("La cartographie signale des informations manquantes : le rapport ne les mentionne pas.")
    if c is not None and c.transferts_a_verifier and not c.a_transferts_hors_ue and "transfert" not in t:
        erreurs.append("Des transferts sont à vérifier (localisation inconnue) mais le rapport n'en parle pas.")
    return erreurs


def verifier(aipd: AIPD, etat: EtatAudit) -> list[str]:
    erreurs = []
    texte = texte_complet(aipd)
    # « haut_risque » et « haut risque » sont équivalents
    t = norm(texte).replace("_", " ")

    # 1. Sections obligatoires
    titres = [norm(s.titre) for s in aipd.sections]
    for attendu in SECTIONS_AIPD:
        num = attendu.split(".")[0]
        if not any(ti.startswith(num + ".") or norm(attendu) in ti for ti in titres):
            erreurs.append(f"Section manquante : « {attendu} ».")

    # 2. Articles cités existants (rétroaction externe : référentiel du corpus)
    connus = articles_connus()
    for source, num in sorted(extraire_references(texte)):
        if (source, num) not in connus:
            erreurs.append(f"Article inexistant ou hors corpus : art. {num} {source}. Supprime-le ou remplace-le.")
    if _ART35_BASE.search(t):
        erreurs.append("L'art. 35 RGPD concerne l'AIPD, ce n'est pas une base légale : cite l'art. 6 RGPD.")

    # 2 bis. Section 3 : pas d'affirmation injustifiée de couverture ou de maîtrise des risques
    for section in aipd.sections:
        titre = norm(section.titre)
        if titre.startswith("3.") or norm(SECTIONS_AIPD[2]) in titre:
            affirmations = affirmations_couverture_risques(section.contenu)
            if affirmations:
                erreurs.append(
                    "Section 3 : affirmation injustifiée de couverture ou de maîtrise des risques alors que "
                    f"les risques résiduels ne sont pas évalués : « {affirmations[0][:180]} ».")
            break

    # 3. Cohérence avec les verdicts calculés
    ev = etat.evaluation
    if ev:
        attendu_niveau = {"interdit": "interdit", "haut_risque": "haut risque",
                          "transparence": "transparence", "minimal": "minimal"}[ev.niveau_ai_act]
        if attendu_niveau not in t:
            erreurs.append(f"Le niveau AI Act calculé (« {attendu_niveau} ») n'apparaît pas.")
        dit_oblig, dit_non_oblig = verdict_aipd_exprime(t)
        if dit_oblig and dit_non_oblig:
            erreurs.append("Incohérence : le rapport exprime à la fois que l'AIPD est obligatoire "
                           "et qu'elle n'est pas obligatoire.")
        if ev.aipd_obligatoire:
            if not dit_oblig:
                erreurs.append("Incohérence : l'AIPD est OBLIGATOIRE selon l'évaluation.")
            if dit_non_oblig:
                erreurs.append("Incohérence : le rapport indique que l'AIPD n'est pas obligatoire alors que "
                               "l'évaluation l'estime OBLIGATOIRE.")
        else:
            if not dit_non_oblig:
                erreurs.append("Incohérence : l'AIPD est NON OBLIGATOIRE (mais recommandée) selon l'évaluation.")
            if dit_oblig:
                erreurs.append("Incohérence : le rapport indique que l'AIPD est obligatoire alors que "
                               "l'évaluation l'estime NON OBLIGATOIRE (mais recommandée).")

    # 4. Les trois risques CNIL
    for libelle in ("acces illegitime", "modification non desiree", "disparition"):
        if libelle not in t:
            erreurs.append(f"Risque CNIL non traité : {libelle}.")

    # 5. Transferts hors UE
    if etat.cartographie and etat.cartographie.a_transferts_hors_ue and "transfert" not in t:
        erreurs.append("Des flux hors UE existent mais les transferts (art. 44 à 49 RGPD) ne sont pas traités.")

    # 6. Cohérence avec les autres agents (base légale, informations manquantes, transferts à vérifier)
    erreurs += verifier_coherence_agents(etat, t)

    # 7. Texte à compléter
    if re.search(r"\[(?:\.\.\.|…|à compléter|todo|xxx)[^\]]*\]|à compléter|\bTODO\b|\bXXX\b", texte, re.I):
        erreurs.append("Le texte contient des éléments à compléter ou entre crochets.")
    return erreurs


class _Remarques(BaseModel):
    remarques: list[str]


def executer(etat: EtatAudit) -> dict:
    erreurs = verifier(etat.aipd, etat)
    remarques: list[str] = []
    if config.LLM_MODE != "mock":
        try:
            rem = appeler_json(
                systeme=("Tu es un DPO expérimenté qui relit une AIPD. Liste au plus 3 remarques concrètes "
                         "sur la précision, l'exhaustivité et la clarté (pas de reformulation globale)."),
                utilisateur=texte_complet(etat.aipd), schema=_Remarques, modele=config.MODELE_PETIT,
                mock=lambda: _Remarques(remarques=[]), etape=f"critique_llm_v{etat.iteration}",
                id_execution=etat.id_execution)
            remarques = rem.remarques[:3]
        except Exception:
            # Les remarques du LLM sont optionnelles : leur panne ne doit pas invalider
            # la critique déterministe ni arrêter un audit dont l'AIPD est déjà produite.
            pass
    critique = Critique(erreurs_deterministes=erreurs, remarques_llm=remarques)
    from core.tracing import tracer
    tracer(etat.id_execution, f"critique_v{etat.iteration}", "regles_deterministes", "AIPD", critique)
    return {"critiques": etat.critiques + [critique]}