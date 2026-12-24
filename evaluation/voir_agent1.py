"""Affiche la cartographie COMPLÈTE de l'Agent 1 pour un des 5 cas de evaluation/cas_agent1.py.

    python -m evaluation.voir_agent1 5        (un seul appel au LLM)
"""
import sys

import config
from agents.cartographe import executer
from evaluation.cas_agent1 import CAS
from schemas.audit import DescriptionSysteme, EtatAudit

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    titre, texte, pays, attendu = CAS[n - 1]
    print(f"Mode LLM : {config.LLM_MODE} | cas {titre}\nAttendu : {attendu}\n")
    etat = EtatAudit(entree=DescriptionSysteme(nom="Systeme", description=texte, pays_hebergement=pays))
    print(executer(etat)["cartographie"].model_dump_json(indent=1))