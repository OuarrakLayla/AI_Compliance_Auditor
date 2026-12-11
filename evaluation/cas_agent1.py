"""Teste l'Agent 1 sur 5 descriptions avec le vrai LLM (Gemini) et affiche un résumé par cas.

    python -m evaluation.cas_agent1

Sans clé API, le script tourne en mode simulé (utile seulement pour vérifier qu'il s'exécute).
Chaque cas indique ce qu'on attend ; compare à la ligne « obtenu ».
"""
import time

import config
from agents.cartographe import executer
from schemas.audit import DescriptionSysteme, EtatAudit

CAS = [
    ("1. Court, transfert à vérifier",
     "Application de tri automatique des CV pour le recrutement, hébergée aux États-Unis via OpenAI. "
     "Les candidats envoient leur CV et leurs coordonnées.", "États-Unis",
     "professionnelle + contact ; flux hors UE confirmé (hébergement déclaré)"),
    ("2. Santé + supervision humaine",
     "Assistant d'aide au diagnostic : les médecins valident chaque proposition avant décision. "
     "Les dossiers de patients (symptômes, antécédents) sont conservés 5 ans sur un serveur en France.", "France",
     "sante ; supervision_humaine = oui ; decisions_automatisees = False ou None ; pas de hors UE"),
    ("3. Aucune donnée personnelle annoncée",
     "Outil interne qui génère des résumés de textes publics de la presse, sans aucune donnée personnelle "
     "ni décision automatisée.", "France",
     "donnees vides ; decisions_automatisees = False ; statut_donnees_personnelles = a_confirmer ou non_identifiees"),
    ("4. Fournisseur seul, sans localisation",
     "Chatbot de support client qui interroge l'API Groq pour répondre aux questions des utilisateurs. "
     "Les conversations sont enregistrées pour améliorer le service.", "Non précisé",
     "flux a_verifier ou hors_ue = None ; pas de transfert confirmé"),
    ("5. Description longue",
     "La plateforme EduScore, déployée dans des lycées, collecte les notes, les absences, les messages des "
     "élèves mineurs et leurs adresses email. Un modèle de langage hébergé chez un fournisseur américain "
     "calcule un score de risque de décrochage. Les conseillers pédagogiques consultent les scores, mais "
     "le système envoie automatiquement une alerte aux parents au-delà d'un seuil. Les données sont "
     "stockées dans une base en France pendant trois ans. L'outil concerne plusieurs milliers d'élèves "
     "répartis dans toute la région. Le responsable du traitement est le rectorat.", "Non précisé",
     "personnes_vulnerables = True ; grande_echelle = True ; decisions automatisées plausibles ; stockage France ; "
     "fournisseur américain sans pays = a_verifier"),
]

if __name__ == "__main__":
    print(f"Mode LLM : {config.LLM_MODE} | modèle : {config.MODELE_PETIT}\n")
    for titre, texte, pays, attendu in CAS:
        debut = time.time()
        try:
            e = EtatAudit(entree=DescriptionSysteme(nom="Systeme", description=texte, pays_hebergement=pays))
            c = executer(e)["cartographie"]
        except Exception as err:   # noqa: BLE001
            print(f"{titre}\n  ERREUR : {type(err).__name__}: {str(err)[:300]}\n")
            continue
        print(titre)
        print(f"  attendu  : {attendu}")
        print(f"  obtenu   : cats={[d.categorie for d in c.donnees]} | statut={c.statut_donnees_personnelles}")
        print(f"             decisions={c.decisions_automatisees} échelle={c.grande_echelle} "
              f"vulnérables={c.personnes_vulnerables} supervision={c.supervision_humaine.presente}")
        print(f"             flux={[(f.destination, f.hors_ue, f.statut_transfert) for f in c.flux]}")
        print(f"             destinataires={c.destinataires} acteurs={[(a.nom, a.role) for a in c.acteurs]}")
        print(f"             manquantes={len(c.informations_manquantes)} | {time.time()-debut:.1f}s\n")