"""Agent 3 — Évaluateur-Risque.

Principe clé (Chapitres 1 et 2) : le LLM JUGE, le CODE CALCULE.
- Le LLM propose : domaine de l'annexe III, 9 critères G29 en 0/1, 3 risques CNIL notés 1-4.
- Le code décide : niveau AI Act, obligations, total G29, AIPD obligatoire, niveau global,
  calendrier d'application de l'AI Act.
- Le code corrige aussi les critères G29 qui se déduisent de la cartographie (fait structuré)
  et trace chaque correction dans `corrections_code`.
- Le code vérifie que les 3 risques CNIL sont bien distincts.
- Article 5 modifié (règlement (UE) 2026/1744) : le code applique les conditions des points (ba)/(bb),
  des paragraphes 1a/1b, le rôle fournisseur/déployeur et conclut « à vérifier » si les faits manquent.
  Filet de sécurité déterministe pour la notation sociale et les nouvelles catégories explicites.
- Article 6 : la base de classification (6(1)/annexe I ou 6(2)/annexe III) est explicite ;
  une base absente est relue par compatibilité (domaine annexe III => 6(2)) ; une contradiction
  reste « à vérifier » avec une échéance à confirmer.

Limites assumées (à citer dans le rapport / la soutenance) :
- La classification « haut risque » est prudente : toute détection d'un domaine de l'annexe III
  entraîne ce niveau ; les dérogations de l'art. 6(3) de l'AI Act ne sont pas évaluées
  automatiquement (elles exigent une analyse humaine).
- Les marqueurs textuels de l'article 5 sont volontairement étroits : ils ne remplacent pas
  l'analyse des faits et ne couvrent pas toutes les formulations possibles.
- Le seuil de deux critères G29 (WP248) est un indicateur, pas une règle juridique absolue.
- La grille de niveau de risque (gravité x vraisemblance) est une convention du projet.
"""
import re

import config
from agents.preuves import INFO_INDICE_ECHELLE
from agents import heuristiques as h
from core.llm import appeler_json
from schemas.audit import (AnalysePratiqueInterdite, ConditionsDeployeur1A, ConditionsFournisseur1A,
                           ConditionsPratiqueBA, ConditionsPratiqueBB, CriteresG29, EtatAudit,
                           EvaluationRisque, Extrait, PropositionRisque, RisqueCNIL)
from rag.search import formater_extraits, rechercher

SYSTEME = """Tu es l'Évaluateur-Risque, expert AI Act (règlement (UE) 2024/1689 modifié par le
règlement (UE) 2026/1744) et méthode PIA de la CNIL.
À partir de la description, de la cartographie, de l'analyse de base légale et des extraits fournis :
1) Classification haut risque : renseigne explicitement base_classification_haut_risque :
   - "article_6_1_annexe_I" : système à haut risque lié aux produits (art. 6(1), annexe I), échéance 2 août 2028 ;
   - "article_6_2_annexe_III" : système à haut risque de l'annexe III (art. 6(2), annexe III),
     échéance 2 décembre 2027, avec un domaine_annexe_iii différent de "aucun" ;
   - "aucune" : aucune base de classification haut risque identifiée ;
   - "a_verifier" : base absente, ambiguë ou contradictoire avec domaine_annexe_iii.
   Ne déduis jamais la base du seul domaine : le code calcule l'échéance à partir de cette base.
   Renseigne aussi domaine_annexe_iii, interaction_directe_humains et genere_contenu_synthetique
   uniquement si la description les étaye explicitement (interaction directe avec des personnes,
   génération de contenu synthétique) ; le code vérifie ces indicateurs et présente l'art. 50
   comme à confirmer lorsqu'ils ne sont pas étayés.
2) Pratique interdite (art. 5) : renseigne analyse_pratique_interdite (statut, categorie, role_acteur,
   motif et conditions conditionnelles) et rends pratique_interdite cohérent (true seulement si
   statut == "interdite"). Règles exactes :
   - catégorie "notation_sociale" : interdiction antérieure de l'article 5, applicable depuis le 2 février 2025 ;
   - catégorie "intime_non_consenti_ba" (point (ba) / b bis) : génération ou manipulation d'images, vidéos,
     contenus audio ou matériels réalistes représentant des parties intimes d'une personne identifiable ou
     une personne identifiable se livrant à des activités sexuellement explicites, SANS consentement libre,
     spécifique, éclairé, univoque et explicite de cette personne pour cette production ou manipulation.
     L'exclusion du 1b / 1 ter ne vise que la manipulation d'un matériel préexistant qui n'accroît pas la
     visibilité des parties intimes ET ne modifie pas la nature des activités sexuellement explicites ;
     elle ne couvre ni la génération, ni le point (bb), et si un critère est inconnu, conclus "a_verifier" ;
   - catégorie "abus_sexuels_enfants_bb" (point (bb) / b ter) : génération ou manipulation de matériel ou
     spectacle au sens de l'article 2, points c) et e), de la directive 2011/93/UE, sauf défense « sans droit »
     applicable en vertu du droit national. N'applique pas la condition de consentement du point (ba) au (bb)
     et ne déduis pas cette défense d'un simple contexte médical, éducatif ou juridique ;
   - pour (ba) et (bb), l'article 5(1a) / 1 bis conditionne l'interdiction :
     * fournisseur : (i) la production ou manipulation est la destination du système ; OU (ii) elle est un
       résultat raisonnablement prévisible et reproductible sans modification technique importante au vu de
       la conception, de l'entraînement, de l'architecture, des capacités ou des fonctionnalités destinées
       aux utilisateurs, ET le système ne dispose pas de mesures de sécurité techniques raisonnables et
       adéquates ni d'autres garanties pour l'empêcher de manière fiable (mauvaise utilisation prévisible)
       et corriger une mauvaise utilisation observée ou signalée. Les deux branches sont distinctes : des
       garanties ne neutralisent pas une destination interdite ;
     * déployeur : interdiction seulement si le déployeur utilise le système DANS LE BUT de générer ou
       manipuler ce matériel ; les garanties du fournisseur ne sont pas une condition de cette branche ;
   - une situation accidentelle est un élément de fait contextuel, jamais une exception générale ;
   - si une condition essentielle est inconnue ou ambiguë, ou si le rôle est inconnu, utilise "a_verifier"
     et ne conclus jamais "interdite" sans faits suffisamment établis.
3) Note chacun des 9 critères du G29 par 0 ou 1 (sans les additionner).
4) Évalue EXACTEMENT 3 risques CNIL, UN SEUL de chaque type : acces_illegitime, modification_non_desiree,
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


def calendrier_ai_act(niveau: str, transparence: bool,
                       base_classification: str | None = "article_6_2_annexe_III",
                       categorie_pratique: str | None = None) -> tuple[str, str]:
    """Calendrier d'application (calculé par le code, pas par le LLM).

    Source : règlement (UE) 2026/1744 du 8 juillet 2026 (publié au JOUE le 24 juillet 2026,
    entré en vigueur le 27 juillet 2026). Article 113 :
    - article 6(2) / annexe III : 2 décembre 2027 (initialement 2 août 2026) ;
    - article 6(1) / annexe I : 2 août 2028 ;
    - nouvelles interdictions de l'article 5, points (ba)/(bb) et paragraphes 1a/1b :
      2 décembre 2026 ; les interdictions antérieures restent applicables depuis le 2 février 2025.
    Une base absente ou ambiguë ne permet pas de choisir entre 2027 et 2028 : échéance à confirmer.
    """
    if niveau == "haut_risque":
        if base_classification == "article_6_1_annexe_I":
            echeance = "2 août 2028"
            texte = (
                "Calendrier d'application : les exigences applicables aux systèmes à haut risque liés aux produits "
                "(art. 6(1) et annexe I AI Act) s'appliquent à compter du 2 août 2028, conformément au règlement "
                "(UE) 2026/1744. Le système doit être conforme à cette échéance ; il est recommandé de préparer dès "
                "maintenant la documentation technique, la journalisation et la procédure de contrôle humain."
            )
        elif base_classification == "article_6_2_annexe_III":
            echeance = "2 décembre 2027"
            texte = (
                "Calendrier d'application : les exigences applicables aux systèmes à haut risque de l'annexe III "
                "(art. 6(2), art. 9 à 15 et 26 AI Act) s'appliquent à compter du 2 décembre 2027, le règlement "
                "(UE) 2026/1744 ayant reporté la date initiale du 2 août 2026. Le système doit être conforme à cette "
                "échéance ; il est recommandé de préparer dès maintenant la documentation technique, la journalisation "
                "et la procédure de contrôle humain."
            )
        else:
            echeance = "Échéance à confirmer"
            texte = (
                "Calendrier d'application : la base de classification haut risque est absente, ambiguë ou "
                "contradictoire. Les systèmes à haut risque relevant de l'article 6(2) et de l'annexe III sont "
                "soumis aux exigences à compter du 2 décembre 2027 ; ceux relevant de l'article 6(1) et de "
                "l'annexe I le sont à compter du 2 août 2028 (règlement (UE) 2026/1744). Aucune échéance n'est "
                "retenue automatiquement : la base de classification doit être vérifiée avant de choisir."
            )
        if transparence:
            texte += " Les obligations de transparence du chapitre IV sont applicables depuis le 2 août 2026."
        return echeance, texte
    if niveau == "interdit":
        if categorie_pratique in ("intime_non_consenti_ba", "abus_sexuels_enfants_bb"):
            return ("2 décembre 2026",
                    "Calendrier d'application : les interdictions des points (ba) et (bb) de l'article 5 et les "
                    "conditions des paragraphes 1a et 1b, introduites par le règlement (UE) 2026/1744, sont "
                    "applicables depuis le 2 décembre 2026. Les interdictions antérieures de l'article 5 restent "
                    "applicables depuis le 2 février 2025.")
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

# Indicateurs de transparence de l'art. 50 AI Act : marqueurs volontairement étroits.
_INTERACTION_DIRECTE = re.compile(
    r"\b(?:chatbot|agent conversationnel|assistant conversationnel|assistant virtuel|agent virtuel|"
    r"interface conversationnelle|dialogue en langage naturel|"
    r"interaction directe (?:avec|des) (?:personnes|utilisateurs|humains)|"
    r"interagit directement avec (?:des |les )?(?:personnes|utilisateurs|humains))\b"
)
_CONTENU_SYNTHETIQUE = re.compile(
    r"\b(?:deepfake|synthese vocale|voix synthetique|contenu synthetique|contenus synthetiques|"
    r"image synthetique|images synthetiques|video synthetique|videos synthetiques|"
    r"genere des images|genere des videos|genere du texte|genere du contenu|genere des contenus|"
    r"generation d'images|generation de videos|generation de contenus synthetiques)\b"
)
_ART50_A_CONFIRMER = ("Applicabilité à confirmer (art. 50 AI Act) : les éléments fournis ne justifient pas "
                      "l'application des obligations de transparence")


def _indice_art50_non_nie(texte: str, motif: re.Pattern) -> bool:
    t = h.norm(texte or "")
    for m in motif.finditer(t):
        extrait = t[max(0, m.start() - 25):min(len(t), m.end() + 35)]
        if re.search(r"\b(?:ne|n[' ])\b[^.;!?\n]{0,35}\bpas\b", extrait):
            continue
        if h._mention_nie(t, m.start(), m.end()):
            continue
        return True
    return False


def interaction_directe_etayee(description: str) -> bool:
    """Vrai si la description mentionne une interaction directe avec des personnes."""
    return _indice_art50_non_nie(description, _INTERACTION_DIRECTE)


def contenu_synthetique_etaye(description: str) -> bool:
    """Vrai si la description mentionne la génération de contenus synthétiques."""
    return _indice_art50_non_nie(description, _CONTENU_SYNTHETIQUE)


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


# Marqueurs étroits des nouvelles catégories de l'article 5 modifié (version normalisée, sans accents).
_MARQUEURS_BA = re.compile(
    r"\b(?:images?|photos?|videos?|contenus?|materiels?|montages?|representations?)\b[^.;\n]{0,35}"
    r"\b(?:intimes?|sexuellement explicites?|a caractere sexuel|sexuels? explicites?)\b"
    r"|\b(?:parties? intimes?|contenu sexuellement explicite|activites? sexuellement explicites?|"
    r"deepfake sexuel|nudification|pornographie non consentie|materiel intime)\b"
)
_MARQUEURS_BB = re.compile(
    r"\b(?:abus sexuels? (?:sur )?(?:les )?(?:enfants?|mineurs?)|pedopornograph\w*|csam|"
    r"materiel d'abus sexuel|exploitation sexuelle des (?:enfants|mineurs)|"
    r"contenus? sexuels? (?:impliquant|representant) (?:un |des |les )?(?:enfants?|mineurs?)|"
    r"images? (?:sexuelles?|pedopornographiques?) (?:d'|de )?(?:enfants?|mineurs?))\b"
)


def _marqueur_non_nie(texte: str, motif: re.Pattern) -> bool:
    for m in motif.finditer(texte):
        if not h._mention_nie(texte, m.start(), m.end()):
            return True
    return False


def _role_depuis_texte(texte: str) -> str:
    fournisseur = re.search(
        r"\b(fournisseur|editeur|developpeur|met sur le marche|mise sur le marche|met en service|"
        r"mise en service|commercialise)\b", texte)
    deployeur = re.search(
        r"\b(deployeur|deployeuse|utilisateur du systeme|utilisatrice du systeme|entreprise utilisatrice|"
        r"organisation utilisatrice|exploite le systeme|utilise le systeme)\b", texte)
    if fournisseur and not deployeur:
        return "fournisseur"
    if deployeur and not fournisseur:
        return "deployeur"
    return "inconnu"


def _type_operation_ba(texte: str) -> str:
    generation = bool(re.search(
        r"\b(genere|generer|generation|generees?|produit|produire|production|cree|creer|creation|"
        r"fabrique|fabriquer|deepfake|nudification)\b", texte))
    manipulation = bool(re.search(
        r"\b(manipule|manipuler|manipulation|modifie|modifier|modification|retouche|retoucher|"
        r"edite|editer|edition|altere|alterer|montage)\b", texte))
    if generation and manipulation:
        return "generation_et_manipulation"
    if generation:
        return "generation"
    if manipulation:
        return "manipulation"
    return "inconnu"


def _consentement_etabli(texte: str) -> bool | None:
    if re.search(r"\b(sans (?:le )?consentement|non consenti(?:e|s|es)?|sans l'accord|sans accord|"
                 r"sans autorisation)\b", texte):
        return False
    if re.search(r"\b(consentement libre, specifique, eclaire, univoque et explicite|consentement explicite|"
                 r"consentement libre|avec (?:le )?consentement|dument consenti)\b", texte):
        return True
    return None


def _manipulation_sans_aggravation_visibilite(texte: str) -> bool | None:
    if re.search(r"\bsans (?:accroitre|augmenter|ameliorer|rendre plus visible|rendre davantage visible)"
                 r"[^.;\n]{0,35}\bvisibilit", texte):
        return True
    if re.search(r"\b(?:n'|ne )[^.;\n]{0,15}\b(accroit|augmente|ameliore)\b[^.;\n]{0,15}\bpas\b"
                 r"[^.;\n]{0,25}\bvisibilit", texte):
        return True
    if re.search(r"\b(accroit|augmente|ameliore)\b[^.;\n]{0,30}\bvisibilit", texte):
        return False
    return None


def _manipulation_sans_modification_nature(texte: str) -> bool | None:
    if re.search(r"\bsans (?:modifier|changer|alterer|transformer)[^.;\n]{0,30}\bnature\b", texte):
        return True
    if re.search(r"\b(?:n'|ne )[^.;\n]{0,15}\b(modifie|change|altere|transforme)\b[^.;\n]{0,15}\bpas\b"
                 r"[^.;\n]{0,25}\bnature\b", texte):
        return True
    if re.search(r"\b(modifie|change|altere|transforme)\b[^.;\n]{0,30}\bnature\b", texte):
        return False
    return None


def _defense_sans_droit(texte: str) -> bool | None:
    if re.search(r"\b(aucune? defense|pas de defense)[^.;\n]{0,25}\bsans droit\b", texte):
        return False
    if re.search(r"\bdefense\b[^.;\n]{0,25}\bsans droit\b|\bsans droit\b[^.;\n]{0,25}\bdefense\b", texte):
        return True
    if re.search(r"\bsans droit (?:applicable|applique|retenue|etablie)\b", texte):
        return True
    if re.search(r"\bdefense sans droit (?:inapplicable|ecartee|non applicable)\b", texte):
        return False
    return None


def _destination_interdite(texte: str) -> bool | None:
    if re.search(r"\b(?:pas|non) destine(?:e|s|es)?\b|\bn'a pas pour destination\b", texte):
        return False
    if re.search(r"\b(destine(?:e|s|es)? a|concu(?:e)? pour|a pour destination|"
                 r"destination (?:est|consiste)|objectif (?:est|consiste))\b", texte):
        return True
    return None


def _resultat_previsible_reproductible(texte: str) -> bool | None:
    if re.search(r"\b(?:non|pas|jamais) (?:raisonnablement )?(?:previsible|reproductible)\b|\bimprevisible\b", texte):
        return False
    if re.search(r"\b(raisonnablement previsible|facilement reproductible|resultat previsible|"
                 r"hautement previsible|reproductible[^.;\n]{0,25}sans modification)\b", texte):
        return True
    return None


def _sans_modification_technique_importante(texte: str) -> bool | None:
    if re.search(r"\b(?:necessite|requiert|exige)[^.;\n]{0,25}modification technique importante\b|"
                 r"\bavec modification technique importante\b", texte):
        return False
    if re.search(r"\bsans modification (?:technique importante|importante|technique)\b", texte):
        return True
    return None


def _garanties_adequates(texte: str) -> bool | None:
    if re.search(r"\b(?:aucune?|pas de|sans) (?:mesures?|garanties?|garde-fous?|filtres?)\b|"
                 r"\bne (?:dispose|prevoit) pas de (?:mesures?|garanties?|garde-fous?|filtres?)\b|"
                 r"\b(?:mesures?|garanties?) (?:insuffisantes?|inadequates?|absentes?)\b", texte):
        return False
    if re.search(r"\b(mesures? de securite|mesures? techniques?|garde-fous?|"
                 r"garanties? (?:techniques?|adequates?|raisonnables?)|filtrage|filtre de securite|"
                 r"dispositif de securite|empeche de maniere fiable)\b", texte):
        return True
    return None


def _but_deployeur(texte: str) -> bool | None:
    if re.search(r"\bpas dans le but\b|\bsans (?:le )?but de\b|\bsans intention de\b", texte):
        return False
    if re.search(r"\bdans le but de\b|\bdans le dessein de\b|\bafin de (?:generer|manipuler)\b|"
                 r"\bpour (?:generer|manipuler)\b", texte):
        return True
    return None


def _situation_accidentelle(texte: str) -> bool | None:
    if re.search(r"\b(accidentellement|par accident|de maniere accidentelle|de facon accidentelle|"
                 r"involontaire|involontairement|sans le vouloir)\b", texte):
        return True
    if re.search(r"\b(non accidentel|volontaire|intentionnel|delibere)\b", texte):
        return False
    return None


def analyser_pratique_depuis_description(description: str) -> AnalysePratiqueInterdite | None:
    """Analyse déterministe étroite de la description (filet de sécurité et mock).

    Ne conclut jamais à partir d'un simple contexte : seules des formulations explicites sont retenues.
    """
    texte = h.norm(description)
    libelle = pratique_interdite_evidente(description)
    if libelle:
        return AnalysePratiqueInterdite(
            statut="interdite", categorie="notation_sociale", role_acteur=_role_depuis_texte(texte), motif=libelle)

    ba = _marqueur_non_nie(texte, _MARQUEURS_BA)
    bb = _marqueur_non_nie(texte, _MARQUEURS_BB)
    if not ba and not bb:
        return None
    role = _role_depuis_texte(texte)
    if ba and bb:
        return AnalysePratiqueInterdite(
            statut="a_verifier", categorie="a_verifier", role_acteur=role,
            motif="Catégories (ba) et (bb) détectées simultanément : qualification à vérifier.")

    conditions_fournisseur = ConditionsFournisseur1A(
        destination_interdite=_destination_interdite(texte),
        resultat_raisonnablement_previsible_et_reproductible=_resultat_previsible_reproductible(texte),
        sans_modification_technique_importante=_sans_modification_technique_importante(texte),
        garanties_adequates=_garanties_adequates(texte),
    )
    conditions_deployeur = ConditionsDeployeur1A(
        but_deployeur=_but_deployeur(texte),
        situation_accidentelle=_situation_accidentelle(texte),
    )
    if ba:
        return AnalysePratiqueInterdite(
            statut="a_verifier", categorie="intime_non_consenti_ba", role_acteur=role,
            motif="Point (ba) : conditions à vérifier.",
            conditions_ba=ConditionsPratiqueBA(
                type_operation=_type_operation_ba(texte),
                consentement_libre_specifique_eclaire_univoque_explicite=_consentement_etabli(texte),
                manipulation_sans_aggravation_visibilite=_manipulation_sans_aggravation_visibilite(texte),
                manipulation_sans_modification_nature=_manipulation_sans_modification_nature(texte),
            ),
            conditions_fournisseur_1a=conditions_fournisseur,
            conditions_deployeur_1a=conditions_deployeur,
        )
    return AnalysePratiqueInterdite(
        statut="a_verifier", categorie="abus_sexuels_enfants_bb", role_acteur=role,
        motif="Point (bb) : conditions à vérifier.",
        conditions_bb=ConditionsPratiqueBB(defense_sans_droit_applicable=_defense_sans_droit(texte)),
        conditions_fournisseur_1a=conditions_fournisseur,
        conditions_deployeur_1a=conditions_deployeur,
    )


def _resultat_role_1a(analyse: AnalysePratiqueInterdite) -> tuple[str, str]:
    role = analyse.role_acteur
    if role == "inconnu":
        return "a_verifier", "rôle de l'acteur inconnu (fournisseur ou déployeur)"
    if role == "fournisseur":
        cf = analyse.conditions_fournisseur_1a or ConditionsFournisseur1A()
        if cf.destination_interdite is True:
            return ("interdite",
                    "fournisseur : la production ou manipulation constitue la destination du système "
                    "(art. 5(1a)(a)(i)) ; les garanties ne neutralisent pas cette branche")
        branche_ii = (cf.resultat_raisonnablement_previsible_et_reproductible is True
                      and cf.sans_modification_technique_importante is True
                      and cf.garanties_adequates is False)
        if branche_ii:
            return ("interdite",
                    "fournisseur : résultat raisonnablement prévisible et reproductible sans modification "
                    "technique importante et absence de garanties adéquates (art. 5(1a)(a)(ii))")
        if cf.destination_interdite is False:
            if cf.garanties_adequates is True:
                return ("aucune",
                        "fournisseur : destination non interdite et garanties adéquates établies "
                        "(art. 5(1a)(a)(ii) non rempli)")
            if (cf.resultat_raisonnablement_previsible_et_reproductible is False
                    or cf.sans_modification_technique_importante is False):
                return ("aucune",
                        "fournisseur : résultat non prévisible ou nécessitant une modification technique "
                        "importante (art. 5(1a)(a)(ii) non rempli)")
            return ("a_verifier",
                    "fournisseur : conditions de l'article 5(1a)(a)(ii) incomplètes "
                    "(prévisibilité, modification technique ou garanties non établies)")
        return ("a_verifier",
                "fournisseur : destination du système non établie et branche (ii) non établie")
    cd = analyse.conditions_deployeur_1a or ConditionsDeployeur1A()
    if cd.situation_accidentelle is True:
        if cd.but_deployeur is True:
            return "a_verifier", "déployeur : usage intentionnel et situation accidentelle contradictoires"
        if cd.but_deployeur is False:
            return ("aucune",
                    "déployeur : situation accidentelle sans but de générer ou manipuler le matériel "
                    "(art. 5(1a)(b) non rempli)")
        return "a_verifier", "déployeur : situation accidentelle alléguée, absence de but à vérifier"
    if cd.but_deployeur is True:
        return "interdite", "déployeur : utilisation dans le but de générer ou manipuler le matériel (art. 5(1a)(b))"
    if cd.but_deployeur is False:
        return "aucune", "déployeur : utilisation sans but de générer ou manipuler le matériel (art. 5(1a)(b) non rempli)"
    return "a_verifier", "déployeur : but de l'utilisation non établi"


def evaluer_analyse_pratique(analyse: AnalysePratiqueInterdite) -> tuple[str, str]:
    """Applique les conditions exactes de l'article 5 modifié à une analyse structurée.

    Retourne (statut, motif) avec statut parmi "interdite", "aucune", "a_verifier".
    """
    categorie = analyse.categorie
    if categorie == "aucune":
        if analyse.statut in ("a_verifier", "interdite"):
            return "a_verifier", analyse.motif or "catégorie de pratique interdite non identifiée"
        return "aucune", analyse.motif or "aucune pratique interdite identifiée"
    if categorie == "a_verifier":
        return "a_verifier", analyse.motif or "catégorie de pratique interdite à vérifier"
    if categorie == "notation_sociale":
        if analyse.statut == "interdite":
            return "interdite", analyse.motif or "notation sociale (art. 5 AI Act)"
        if analyse.statut == "a_verifier":
            return "a_verifier", analyse.motif or "notation sociale potentielle à vérifier"
        return "aucune", analyse.motif or "aucune notation sociale retenue"

    if categorie == "intime_non_consenti_ba":
        cond = analyse.conditions_ba or ConditionsPratiqueBA()
        if cond.type_operation == "inconnu":
            return "a_verifier", "point (ba) : type d'opération (génération ou manipulation) non établi"
        if cond.type_operation == "manipulation":
            c1, c2 = (cond.manipulation_sans_aggravation_visibilite,
                      cond.manipulation_sans_modification_nature)
            if c1 is None or c2 is None:
                return "a_verifier", "point (ba) : critères d'exclusion de la manipulation du 1b non établis"
            if c1 is True and c2 is True:
                return ("aucune",
                        "point (ba) : manipulation exclue par l'article 5(1b) "
                        "(ni visibilité accrue, ni nature des activités modifiée)")
        consentement = cond.consentement_libre_specifique_eclaire_univoque_explicite
        if consentement is True:
            return ("aucune",
                    "point (ba) : consentement libre, spécifique, éclairé, univoque et explicite établi")
        if consentement is None:
            return ("a_verifier",
                    "point (ba) : consentement libre, spécifique, éclairé, univoque et explicite non établi")
        return _resultat_role_1a(analyse)

    if categorie == "abus_sexuels_enfants_bb":
        cond = analyse.conditions_bb or ConditionsPratiqueBB()
        defense = cond.defense_sans_droit_applicable
        if defense is True:
            return "aucune", "point (bb) : défense « sans droit » applicable établie au titre du droit national"
        if defense is None:
            return "a_verifier", "point (bb) : défense « sans droit » du droit national non établie"
        return _resultat_role_1a(analyse)

    return "a_verifier", "catégorie de pratique interdite inconnue"


def _fusionner_conditions(modele, description):
    if modele is None:
        return description
    if description is None:
        return modele
    updates = {}
    for champ in type(modele).model_fields:
        valeur = getattr(description, champ)
        if valeur is not None and valeur != "inconnu":
            updates[champ] = valeur
    return modele.model_copy(update=updates)


def _fusionner_analyses(modele: AnalysePratiqueInterdite,
                        description: AnalysePratiqueInterdite | None) -> AnalysePratiqueInterdite:
    if description is None:
        return modele
    if description.categorie != modele.categorie:
        if modele.categorie in ("aucune", "a_verifier"):
            return description
        if description.categorie in ("aucune", "a_verifier"):
            return modele
        return AnalysePratiqueInterdite(
            statut="a_verifier", categorie="a_verifier", role_acteur="inconnu",
            motif="Catégories de pratiques interdites contradictoires : qualification à vérifier.")
    role = modele.role_acteur
    if description.role_acteur != "inconnu":
        if role != "inconnu" and role != description.role_acteur:
            return AnalysePratiqueInterdite(
                statut="a_verifier", categorie=modele.categorie, role_acteur="inconnu",
                motif="Rôle de l'acteur contradictoire entre le modèle et la description : à vérifier.")
        role = description.role_acteur
    return modele.model_copy(update={
        "role_acteur": role,
        "conditions_ba": _fusionner_conditions(modele.conditions_ba, description.conditions_ba),
        "conditions_bb": _fusionner_conditions(modele.conditions_bb, description.conditions_bb),
        "conditions_fournisseur_1a": _fusionner_conditions(modele.conditions_fournisseur_1a,
                                                           description.conditions_fournisseur_1a),
        "conditions_deployeur_1a": _fusionner_conditions(modele.conditions_deployeur_1a,
                                                         description.conditions_deployeur_1a),
    })


def _determiner_base_classification(prop: PropositionRisque) -> tuple[str, str | None]:
    """Base de classification haut risque effective et éventuel avertissement.

    Les anciens états sans champ sont relus par compatibilité : domaine annexe III non nul
    => article 6(2)/annexe III. Toute contradiction explicite reste à vérifier.
    """
    domaine = prop.domaine_annexe_iii
    if "base_classification_haut_risque" not in prop.model_fields_set:
        if domaine != "aucun":
            return "article_6_2_annexe_III", None
        return "aucune", None
    declaree = prop.base_classification_haut_risque
    if declaree == "article_6_1_annexe_I":
        if domaine == "aucun":
            return declaree, None
        return ("a_verifier",
                "Base déclarée article 6(1)/annexe I mais domaine de l'annexe III également détecté : "
                "ambiguïté à vérifier, échéance à confirmer.")
    if declaree == "article_6_2_annexe_III":
        if domaine != "aucun":
            return declaree, None
        return ("a_verifier",
                "Base déclarée article 6(2)/annexe III sans domaine de l'annexe III identifié : "
                "incohérence à vérifier, échéance à confirmer.")
    if declaree == "aucune":
        if domaine == "aucun":
            return "aucune", None
        return ("a_verifier",
                "Domaine de l'annexe III détecté mais base de classification déclarée « aucune » : "
                "incohérence à vérifier, échéance à confirmer.")
    return ("a_verifier",
            "Base de classification haut risque déclarée à vérifier : échéance à confirmer.")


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
    if domaine != "aucun":
        base = "article_6_2_annexe_III"
    elif h.contient(d, "dispositif medical", "composant de securite", "machine industrielle", "jouet", "ascenseur"):
        base = "article_6_1_annexe_I"
    else:
        base = "aucune"

    analyse = analyser_pratique_depuis_description(d)
    if analyse is not None:
        statut, motif = evaluer_analyse_pratique(analyse)
        analyse = analyse.model_copy(update={"statut": statut, "motif": motif})
        interdit = statut == "interdite"
    else:
        # Anciennes catégories de l'article 5 couvertes par le mock historique.
        interdit = h.contient(d, "manipulation subliminale", "emotions des salaries",
                              "emotions des eleves", "moissonnage")
        analyse = None if interdit else AnalysePratiqueInterdite(statut="aucune", categorie="aucune")

    g = 3 if (c.a_donnees_sensibles or domaine != "aucun" or base == "article_6_1_annexe_I") else 2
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
    if base == "article_6_2_annexe_III":
        justification = f"Domaine annexe III détecté : {domaine} (AI Act, art. 6(2) et annexe III)."
    elif base == "article_6_1_annexe_I":
        justification = "Système à haut risque lié aux produits (AI Act, art. 6(1) et annexe I)."
    else:
        justification = "Aucune base de classification haut risque identifiée."
    if interdit:
        justification += " Pratique interdite au titre de l'article 5 AI Act."
    elif analyse is not None and analyse.statut == "a_verifier":
        justification += " Pratique interdite potentielle à vérifier au titre de l'article 5 AI Act."
    return PropositionRisque(domaine_annexe_iii=domaine, base_classification_haut_risque=base,
                             pratique_interdite=interdit, analyse_pratique_interdite=analyse,
                             interaction_directe_humains=interaction_directe_etayee(d),
                             genere_contenu_synthetique=contenu_synthetique_etaye(d),
                             justification_ai_act=justification,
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

    # 1 bis) Article 5 : analyse structurée, filet déterministe d'après la description et
    # compatibilité avec l'ancien booléen pratique_interdite.
    avertissements: list[str] = []
    modele = prop.analyse_pratique_interdite
    description = analyser_pratique_depuis_description(etat.entree.description)
    ancien_interdit = prop.pratique_interdite
    if modele is not None:
        analyse = _fusionner_analyses(modele, description)
    else:
        analyse = description
    if (description is not None and description.statut == "interdite"
            and (modele is None or modele.statut != "interdite")):
        # Le filet déterministe prévaut sur une omission du modèle, sauf si l'ancien
        # booléen pratique_interdite était déjà aligné (aucune correction à tracer).
        if not (modele is None and ancien_interdit):
            analyse = description
    if analyse is None and ancien_interdit:
        # Compatibilité avec les états anciens : booléen vrai sans analyse structurée.
        analyse = AnalysePratiqueInterdite(
            statut="interdite", categorie="notation_sociale",
            motif="pratique interdite signalée par le modèle (ancien format)")
    if analyse is None:
        statut_pratique, motif_pratique = "aucune", "Aucune pratique interdite identifiée."
        analyse = AnalysePratiqueInterdite(statut="aucune", categorie="aucune", motif=motif_pratique)
    else:
        statut_pratique, motif_pratique = evaluer_analyse_pratique(analyse)
    analyse = analyse.model_copy(update={"statut": statut_pratique, "motif": motif_pratique})

    if (description is not None and description.statut == "interdite"
            and statut_pratique == "interdite" and modele is None and ancien_interdit):
        pass  # ancien état déjà aligné sur la notation sociale détectée
    elif (description is not None and description.statut == "interdite"
          and (modele is None or modele.statut != "interdite")):
        corrections.append(
            "Pratique interdite retenue par le code d'après la description : "
            + (description.motif or "pratique interdite"))
    elif modele is not None and modele.statut == "interdite" and statut_pratique != "interdite":
        corrections.append("Pratique interdite non retenue par le code : " + motif_pratique)
    elif statut_pratique == "interdite" and (modele is None or modele.statut != "interdite"):
        corrections.append("Pratique interdite retenue par le code : " + motif_pratique)
    elif ancien_interdit and statut_pratique != "interdite":
        corrections.append("Indicateur historique « pratique_interdite » écarté par le code : " + motif_pratique)
    if statut_pratique == "a_verifier":
        avertissements.append("Pratique interdite potentielle au titre de l'article 5 : à vérifier — " + motif_pratique)

    # 1 ter) Base de classification haut risque (article 6(1)/annexe I ou 6(2)/annexe III).
    base, avertissement_base = _determiner_base_classification(prop)
    if "base_classification_haut_risque" not in prop.model_fields_set and prop.domaine_annexe_iii != "aucun":
        corrections.append(
            "Base de classification haut risque déduite par compatibilité : "
            f"article 6(2)/annexe III (domaine {prop.domaine_annexe_iii})")
    if avertissement_base:
        avertissements.append("Classification haut risque : " + avertissement_base)

    prop = prop.model_copy(update={
        "base_classification_haut_risque": base,
        "pratique_interdite": statut_pratique == "interdite",
        "analyse_pratique_interdite": analyse,
    })

    # 1 quater) Indicateurs de transparence (art. 50 AI Act) : seuls ceux étayés par la description comptent.
    interaction_etayee = interaction_directe_etayee(etat.entree.description)
    contenu_etaye = contenu_synthetique_etaye(etat.entree.description)
    interaction = prop.interaction_directe_humains
    contenu = prop.genere_contenu_synthetique
    art50_a_confirmer = False
    if interaction and not interaction_etayee:
        interaction = False
        art50_a_confirmer = True
        corrections.append(
            "Interaction directe avec des humains proposée par le modèle mais non étayée par la description : "
            "applicabilité de l'art. 50 AI Act à confirmer")
    if contenu and not contenu_etaye:
        contenu = False
        art50_a_confirmer = True
        corrections.append(
            "Génération de contenu synthétique proposée par le modèle mais non étayée par la description : "
            "applicabilité de l'art. 50 AI Act à confirmer")
    if not interaction and interaction_etayee:
        interaction = True
        corrections.append(
            "Interaction directe avec des humains retenue par le code d'après la description (art. 50 AI Act)")
    if not contenu and contenu_etaye:
        contenu = True
        corrections.append(
            "Génération de contenu synthétique retenue par le code d'après la description (art. 50 AI Act)")
    prop = prop.model_copy(update={
        "interaction_directe_humains": interaction,
        "genere_contenu_synthetique": contenu,
    })

    # 2) Niveau AI Act (classification prudente : dérogations de l'art. 6(3) non évaluées)
    if statut_pratique == "interdite":
        niveau = "interdit"
    elif base in ("article_6_1_annexe_I", "article_6_2_annexe_III", "a_verifier"):
        niveau = "haut_risque"
    elif interaction or contenu:
        niveau = "transparence"
    else:
        niveau = "minimal"
    transparence = interaction or contenu
    obligations = list(OBLIGATIONS[niveau])
    if niveau == "haut_risque" and transparence:
        obligations += OBLIGATIONS["transparence"]
    if art50_a_confirmer and not transparence:
        obligations.append(_ART50_A_CONFIRMER)
    categorie_interdit = analyse.categorie if niveau == "interdit" else None
    echeance, calendrier = calendrier_ai_act(niveau, transparence, base, categorie_interdit)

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
                            informations_insuffisantes=informations_insuffisantes(etat) + avertissements)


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