"""Orchestration LangGraph — topologie SUPERVISEUR / pipeline contrôlé (Chapitre 5 §5.2).

    entree -> cartographe -> verificateur -> evaluateur -> redacteur -> critique
                                                             ^              |
                                                             |___ si erreurs et iteration < MAX
    Toute erreur d'un agent -> arrêt propre (pas de propagation de données fausses).
    Fin -> file de revue humaine (HITL) : le PDF n'est produit qu'après validation.

Niveau d'autonomie : FAIBLE à SEMI (l'ordre est fixé par le code, la boucle est bornée).
"""
from __future__ import annotations

import uuid
from typing import Callable

from langgraph.graph import END, START, StateGraph

import config
from agents import cartographe, critique, evaluateur_risque, redacteur_aipd, verificateur_base_legale
from schemas.audit import DescriptionSysteme, EtatAudit
from core.tracing import tracer


def _securiser(nom: str, fn: Callable[[EtatAudit], dict]) -> Callable[[EtatAudit], dict]:
    """Une étape en échec arrête le plan (Chapitre 5, règle d'ingénierie §1.4)."""
    def noeud(etat: EtatAudit) -> dict:
        try:
            return fn(etat)
        except Exception as e:  # noqa: BLE001
            tracer(etat.id_execution, nom, "orchestrateur", None, str(e), statut="erreur")
            return {"erreur": f"{nom} : {e}"}
    return noeud


def _suite_ou_arret(suivant: str):
    def route(etat: EtatAudit) -> str:
        return END if etat.erreur else suivant
    return route


def _apres_critique(etat: EtatAudit) -> str:
    if etat.erreur:
        return END
    derniere = etat.critiques[-1]
    if not derniere.ok and etat.iteration <= config.MAX_ITERATIONS_REFLEXION:
        return "redacteur"          # au plus MAX révisions après le 1er brouillon
    return END


def construire_graphe(avec_reflexion: bool = True):
    g = StateGraph(EtatAudit)
    g.add_node("cartographe", _securiser("cartographe", cartographe.executer))
    g.add_node("verificateur", _securiser("verificateur", verificateur_base_legale.executer))
    g.add_node("evaluateur", _securiser("evaluateur", evaluateur_risque.executer))
    g.add_node("redacteur", _securiser("redacteur", redacteur_aipd.executer))
    g.add_node("critique", _securiser("critique", critique.executer))

    g.add_edge(START, "cartographe")
    g.add_conditional_edges("cartographe", _suite_ou_arret("verificateur"))
    g.add_conditional_edges("verificateur", _suite_ou_arret("evaluateur"))
    g.add_conditional_edges("evaluateur", _suite_ou_arret("redacteur"))
    g.add_conditional_edges("redacteur", _suite_ou_arret("critique"))
    if avec_reflexion:
        g.add_conditional_edges("critique", _apres_critique)
    else:
        g.add_edge("critique", END)
    return g.compile()


def auditer(entree: DescriptionSysteme, avec_reflexion: bool = True) -> EtatAudit:
    id_exec = uuid.uuid4().hex[:10]
    graphe = construire_graphe(avec_reflexion)
    resultat = graphe.invoke(EtatAudit(entree=entree, id_execution=id_exec),
                             config={"recursion_limit": 25})
    return EtatAudit.model_validate(resultat)


if __name__ == "__main__":
    import json
    import sys

    chemin = sys.argv[1] if len(sys.argv) > 1 else str(config.RACINE / "cas" / "auto_evaluation.json")
    entree = DescriptionSysteme.model_validate(json.load(open(chemin, encoding="utf-8")))
    etat = auditer(entree)
    if etat.erreur:
        print("ERREUR :", etat.erreur)
        sys.exit(1)
    ev = etat.evaluation
    print(f"Système        : {entree.nom}")
    print(f"Niveau AI Act  : {ev.niveau_ai_act}")
    print(f"Critères G29   : {ev.total_g29}/9 -> AIPD obligatoire : {ev.aipd_obligatoire}")
    print(f"Risque global  : {ev.niveau_risque_global}")
    print(f"Itérations     : {etat.iteration}")
    for i, c in enumerate(etat.critiques, 1):
        print(f"Critique v{i}   : {len(c.erreurs_deterministes)} erreur(s) {c.erreurs_deterministes}")
    print(f"Traces         : traces/{etat.id_execution}.jsonl")
