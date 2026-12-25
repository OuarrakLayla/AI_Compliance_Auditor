"""Enchaîne l'Agent 1 puis l'Agent 2 sur un scénario de cas_agent1.py et affiche l'analyse juridique.

    python -m evaluation.voir_agent2 5

Avec LLM_MODE=gemini : au moins 2 appels réels. Ne modifie rien, n'écrit aucun fichier.
"""
import sys

import config
from agents import cartographe, verificateur_base_legale as v2
from evaluation.cas_agent1 import CAS
from schemas.audit import DescriptionSysteme, EtatAudit


def main(n: int) -> None:
    titre, texte, pays, attendu = CAS[n - 1]
    print(f"Mode LLM : {config.LLM_MODE} | cas {titre}\n")

    etat = EtatAudit(entree=DescriptionSysteme(nom="Systeme", description=texte, pays_hebergement=pays))
    etat.cartographie = cartographe.executer(etat)["cartographie"]
    c = etat.cartographie
    print("Agent 1 :", [(f.destination, f.hors_ue, f.statut_transfert) for f in c.flux],
          "| décisions =", c.decisions_automatisees, "\n")

    res = v2.executer(etat)["base_legale"]

    print("=== Analyses par finalité")
    for a in res.analyses:
        print(f"- {a.finalite}\n  base={a.base_legale} | conforme={a.conforme} | articles={a.articles}")
        print(f"  justification : {a.justification}")
        for p in a.points_attention:
            print(f"  attention : {p}")
    print(f"\nexception_art9={res.exception_art9} | transferts_encadres={res.transferts_encadres}")

    aj = res.analyse_juridique
    print(f"\n=== Obligations ({len(aj.obligations)})")
    for o in aj.obligations:
        print(f"- [{o.status}] {o.regulation} {o.reference} ({o.source}, p. {o.page}) : {o.obligation}")
    print("\n=== Informations manquantes")
    for m in aj.missing_information:
        print("-", m)
    print("\n=== Observations")
    for o in aj.general_observations:
        print("-", o)

    articles = {e.article for e in res.sources}
    print("\n=== Articles récupérés par le RAG :", sorted(a for a in articles if a))
    for art, libelle in (("Art. 6", "base légale (6.3)"), ("Art. 22", "décisions automatisées"),
                         ("Art. 44", "transferts (principe général)")):
        print(f"{art} ({libelle}) : {'oui' if art in articles else 'NON'}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 5)