"""Évaluation du système (Chapitre 1 §7 et Chapitre 2 §4.3 et §5).

1) Évaluation OBJECTIVE de bout en bout : niveau AI Act et AIPD obligatoire
   comparés à une vérité terrain établie à la main (comparaison par code).
2) Évaluation SUBJECTIVE : grille binaire 0/1 (5 critères) appliquée à chaque AIPD
   ISOLÉMENT (pas de comparaison par paires => pas de biais de position).
   Mode groq : un LLM juge remplit la grille. Mode mock : grille calculée par règles.
3) Comparaison SANS / AVEC réflexion.

Lancement : python -m evaluation.run_eval
"""
import json
from typing import Literal

from pydantic import BaseModel

import config
from agents.critique import texte_complet, verifier
from core.llm import appeler_json
from schemas.audit import DescriptionSysteme, EtatAudit
from orchestration.graph import auditer


class GrilleAIPD(BaseModel):
    sections_completes: Literal[0, 1]
    verdicts_coherents: Literal[0, 1]
    articles_sources: Literal[0, 1]
    risques_cnil_traites: Literal[0, 1]
    mesures_concretes: Literal[0, 1]


def _grille_regles(etat: EtatAudit) -> GrilleAIPD:
    err = " ".join(verifier(etat.aipd, etat))
    return GrilleAIPD(
        sections_completes=int("Section manquante" not in err),
        verdicts_coherents=int("Incohérence" not in err and "niveau AI Act" not in err),
        articles_sources=int("Article inexistant" not in err),
        risques_cnil_traites=int("Risque CNIL" not in err),
        mesures_concretes=int(all(len(r.mesures) >= 2 for r in etat.evaluation.proposition.risques)),
    )


def juger(etat: EtatAudit) -> int:
    grille = appeler_json(
        systeme=("Tu es un juge expert en protection des données. Évalue l'AIPD ci-dessous avec la grille : "
                 "chaque critère vaut 1 s'il est pleinement satisfait, 0 sinon. Ne calcule pas de total."),
        utilisateur=f"Verdicts attendus : {etat.evaluation.model_dump_json(exclude={'proposition'})}\n\n"
                    f"AIPD :\n{texte_complet(etat.aipd)}",
        schema=GrilleAIPD, modele=config.MODELE_GRAND, mock=lambda: _grille_regles(etat), etape="juge",
        id_execution=etat.id_execution)
    return sum(grille.model_dump().values())   # la somme est faite par le CODE


def main():
    cas = json.load(open(config.RACINE / "evaluation" / "cas_test.json", encoding="utf-8"))
    lignes, stats = [], {"sans": [0, 0, 0, 0], "avec": [0, 0, 0, 0]}   # niveau, aipd, grille, erreurs
    for c in cas:
        entree = DescriptionSysteme.model_validate(c["entree"])
        res = {}
        for mode, refl in (("sans", False), ("avec", True)):
            etat = auditer(entree, avec_reflexion=refl)
            if etat.erreur:
                print(f"[{c['id']}] erreur : {etat.erreur}")
                continue
            ok_niv = etat.evaluation.niveau_ai_act == c["attendu"]["niveau_ai_act"]
            ok_aipd = etat.evaluation.aipd_obligatoire == c["attendu"]["aipd_obligatoire"]
            note = juger(etat)
            nb_err = len(etat.critiques[-1].erreurs_deterministes)
            s = stats[mode]
            s[0] += ok_niv; s[1] += ok_aipd; s[2] += note; s[3] += nb_err
            res[mode] = (etat, ok_niv, ok_aipd, note, nb_err)
        e_avec = res["avec"][0]
        lignes.append(f"| {c['id']} | {c['attendu']['niveau_ai_act']} | {e_avec.evaluation.niveau_ai_act} "
                      f"| {'✔' if res['avec'][1] else '✘'} | {'✔' if res['avec'][2] else '✘'} "
                      f"| {res['sans'][3]}/5 | {res['avec'][3]}/5 | {res['sans'][4]} | {res['avec'][4]} |")
        print(f"[{c['id']}] OK")

    n = len(cas)
    rapport = [
        f"# Rapport d'évaluation — mode LLM : {config.LLM_MODE}", "",
        "| Cas | AI Act attendu | AI Act obtenu | Niveau OK | AIPD OK | Grille sans réflexion | Grille avec réflexion | Erreurs sans | Erreurs avec |",
        "|---|---|---|---|---|---|---|---|---|", *lignes, "",
        "## Synthèse", "",
        "| Indicateur | Sans réflexion | Avec réflexion |", "|---|---|---|",
        f"| Exactitude niveau AI Act | {stats['sans'][0]/n:.0%} | {stats['avec'][0]/n:.0%} |",
        f"| Exactitude AIPD obligatoire | {stats['sans'][1]/n:.0%} | {stats['avec'][1]/n:.0%} |",
        f"| Note moyenne grille (/5) | {stats['sans'][2]/n:.2f} | {stats['avec'][2]/n:.2f} |",
        f"| Erreurs déterministes restantes | {stats['sans'][3]} | {stats['avec'][3]} |",
    ]
    sortie = config.DOSSIER_RAPPORTS / "evaluation.md"
    sortie.write_text("\n".join(rapport), encoding="utf-8")
    print("\n".join(rapport))
    print(f"\n-> {sortie}")


if __name__ == "__main__":
    main()
