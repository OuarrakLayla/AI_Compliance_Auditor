"""Agent 1 — Cartographe-Flux.

Rôle unique : décrire QUELLES données le système traite, D'OÙ elles viennent,
OÙ elles vont (flux), et les caractéristiques utiles aux agents suivants.
Modèle : PETIT (tâche d'extraction, routage de modèles — Chapitre 1 §4.3).
"""
import config
from agents import heuristiques as h
from core.llm import appeler_json
from schemas.audit import Cartographie, DescriptionSysteme, DonneeTraitee, EtatAudit, Flux

SYSTEME = """Tu es le Cartographe-Flux, expert en registre des traitements (art. 30 RGPD).
À partir de la description d'un système d'IA, tu établis la cartographie des données :
- les finalités du traitement ;
- chaque donnée personnelle traitée, avec sa catégorie (utilise exactement les valeurs autorisées),
  les personnes concernées, sa source et sa durée de conservation (« Non précisée » si absente) ;
- les flux (origine -> destination), en indiquant hors_ue=true si la destination est hors de l'Union
  européenne (par exemple une API de LLM hébergée aux États-Unis) ;
- les destinataires, les composants d'IA (modèles, API) ;
- decisions_automatisees : true si le système prend seul des décisions affectant des personnes ;
- grande_echelle et personnes_vulnerables (salariés, patients, enfants, personnes âgées).
N'invente rien : si une information manque, indique « Non précisée ». Ne fais aucune analyse juridique."""


def _mock(entree: DescriptionSysteme) -> Cartographie:
    d = entree.description
    cats = h.categories_detectees(d)
    donnees = [DonneeTraitee(nom=f"Données de type {c}", categorie=c,
                             personnes_concernees="Utilisateurs / personnes visées par le système",
                             source="Saisie ou collecte par le système") for c in cats]
    flux = [Flux(origine="Utilisateur", destination=entree.nom, donnees=cats,
                 description="Saisie des données d'entrée")]
    if h.hors_ue(d) or h.hors_ue(entree.pays_hebergement):
        flux.append(Flux(origine=entree.nom, destination="API LLM externe (hors UE)",
                         donnees=cats, hors_ue=True, description="Inférence par un modèle distant"))
    return Cartographie(
        finalites=[f"Finalité principale de {entree.nom} (voir description)"],
        donnees=donnees, flux=flux,
        destinataires=["Équipe exploitante"],
        composants_ia=["Modèle de langage"] if h.contient(d, "llm", "langage", "gpt", "groq", "agent") else ["Modèle d'IA"],
        decisions_automatisees=(h.contient(d, "automatiquement", "decide", "rejet", "tri automatique", "sans intervention")
                                and not h.contient(d, "aucune decision", "ne prend aucune")),
        grande_echelle=h.contient(d, "grande echelle", "milliers", "millions", "national"),
        personnes_vulnerables=h.contient(d, "salarie", "candidat", "patient", "enfant", "mineur", "eleve", "personnes agees"),
    )


def executer(etat: EtatAudit) -> dict:
    e = etat.entree
    utilisateur = (f"Système : {e.nom}\nOrganisation : {e.organisation}\n"
                   f"Hébergement : {e.pays_hebergement}\nDescription :\n{e.description}")
    carto = appeler_json(systeme=SYSTEME, utilisateur=utilisateur, schema=Cartographie,
                         modele=config.MODELE_PETIT, mock=lambda: _mock(e),
                         etape="agent1_cartographe", id_execution=etat.id_execution)
    return {"cartographie": carto}
