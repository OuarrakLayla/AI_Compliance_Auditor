"""Régressions de l'Agent 1 sur les 5 scénarios de evaluation/cas_agent1.py.

Aucun appel Gemini : les sorties du LLM sont SIMULÉES (reprises des JSON réels observés pour
les scénarios 2, 3 et 4 ; reconstituées pour 1 et 5) et passent par `executer`, donc par les
garde-fous réels. On teste ce que le code garantit, pas ce que dit le modèle.
"""
import pytest  # noqa: E402

import config  # noqa: E402

from agents import cartographe as c  # noqa: E402
from orchestration.graph import auditer  # noqa: E402
from schemas.audit import (Acteur, Cartographie, ComposantIA, DescriptionSysteme,  # noqa: E402
                           DonneeTraitee, EtatAudit, Flux, INCONNU, Stockage, SupervisionHumaine)

from evaluation.cas_agent1 import CAS  # noqa: E402


# --- utilitaires --------------------------------------------------------------------------
def desc(i):
    """Description exacte du scénario i (1 à 5) de evaluation/cas_agent1.py."""
    _, texte, pays, _ = CAS[i - 1]
    return DescriptionSysteme(nom="Systeme", description=texte, pays_hebergement=pays)


def donnee(nom, categorie, statut="confirmee", pers="Personnes concernées", source="Description"):
    return DonneeTraitee(nom=nom, categorie=categorie, personnes_concernees=pers, source=source,
                         justification="cité dans la description", statut_identification=statut)


def flux(origine, destination, hors_ue=None, pays=INCONNU, statut="confirme", donnees=()):
    return Flux(origine=origine, destination=destination, hors_ue=hors_ue, destination_pays=pays,
                statut_transfert=statut, donnees=list(donnees))


def passer_par_agent1(monkeypatch, description, sortie_llm):
    """Exécute `executer` en simulant la réponse du LLM (mode non-mock)."""
    monkeypatch.setattr(config, "LLM_MODE", "gemini")
    monkeypatch.setattr(c, "appeler_json", lambda **kw: sortie_llm)
    return c.executer(EtatAudit(entree=description))["cartographie"]


def a_manquante(carto, debut):
    return any(m.startswith(debut) for m in carto.informations_manquantes)


@pytest.fixture
def sans_fichiers(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FICHIER_REVUE", tmp_path / "revue.json")
    monkeypatch.setattr(config, "DOSSIER_RAPPORTS", tmp_path)


# --- sorties simulées ----------------------------------------------------------------------
def llm_cas1(openai_hors_ue=True):
    return Cartographie(
        finalites=["Tri automatique des CV pour le recrutement"],
        donnees=[donnee("CV", "professionnelle", pers="Candidats"),
                 donnee("Coordonnées", "contact", pers="Candidats")],
        flux=[flux("Candidats", "Application de tri automatique des CV", None, INCONNU),
              flux("Application de tri automatique des CV", "OpenAI", openai_hors_ue,
                   "États-Unis" if openai_hors_ue else INCONNU)],
        destinataires=["OpenAI"], composants_ia=["OpenAI"],
        acteurs=[Acteur(nom="Candidats", role="personne_concernee"), Acteur(nom="OpenAI", role="inconnu")])


def llm_cas2():
    return Cartographie(
        finalites=["Aide au diagnostic médical"],
        donnees=[donnee("Dossiers de patients (symptômes, antécédents)", "sante", pers="Patients")],
        flux=[flux("Dossiers patients", "Assistant d'aide au diagnostic", False, "France"),
              flux("Assistant d'aide au diagnostic", "Médecins", False, "France")],
        destinataires=["Médecins"], composants_ia=["Assistant d'aide au diagnostic"],
        personnes_vulnerables=True,
        acteurs=[Acteur(nom="Médecins", role="utilisateur"), Acteur(nom="Patients", role="personne_concernee")],
        stockage=[Stockage(lieu="Serveur en France", pays="France", donnees=["Dossiers de patients"])],
        supervision_humaine=SupervisionHumaine(presente="oui", description="Les médecins valident."))


def llm_cas3():
    return Cartographie(
        finalites=["Génération de résumés de textes publics de la presse"],
        donnees=[], statut_donnees_personnelles="non_identifiees",
        flux=[flux("Presse (sources publiques)", "Outil interne", False, "France",
                   donnees=["Textes publics de la presse"])],
        destinataires=["Utilisateurs internes"], composants_ia=["Outil de génération de résumés textuels"],
        decisions_automatisees=False,
        acteurs=[Acteur(nom="Utilisateurs internes", role="utilisateur")])


def llm_cas4(avec_localisation_manquante=True):
    manq = ["Identité du responsable de traitement", "Volume d'utilisateurs"]
    if avec_localisation_manquante:
        manq.append("Localisation exacte des serveurs et pays d'hébergement de l'API Groq")
    return Cartographie(
        finalites=["Répondre aux questions des utilisateurs", "Enregistrer les conversations"],
        donnees=[donnee("Questions et conversations des utilisateurs", "contenu_utilisateur",
                        pers="Utilisateurs du chatbot")],
        flux=[flux("Utilisateurs", "Chatbot de support client"),
              flux("Chatbot de support client", "API Groq"),
              flux("API Groq", "Chatbot de support client"),
              flux("Chatbot de support client", "Système d'enregistrement / Stockage")],
        destinataires=["API Groq (fournisseur du modèle IA)"], composants_ia=["API Groq"],
        composants_ia_detail=[ComposantIA(nom="API Groq", fournisseur="Groq")],
        acteurs=[Acteur(nom="Utilisateurs du chatbot", role="personne_concernee"),
                 Acteur(nom="Utilisateurs du chatbot", role="utilisateur"),
                 Acteur(nom="Groq", role="inconnu")],
        informations_manquantes=manq)


def llm_cas5(parents_faux=False):
    return Cartographie(
        finalites=["Prévenir le décrochage scolaire"],
        donnees=[donnee("Notes", "autre", pers="Élèves"), donnee("Absences", "autre", pers="Élèves"),
                 donnee("Messages des élèves", "contenu_utilisateur", pers="Élèves mineurs"),
                 donnee("Adresses email", "contact", pers="Élèves")],
        flux=[flux("Plateforme", "Modèle de langage (Fournisseur américain)", None, INCONNU, "a_verifier"),
              flux("Plateforme", "Base de données (France)", False, "France"),
              flux("Plateforme", "Conseillers pédagogiques"),
              flux("Plateforme", "Parents des élèves", False if parents_faux else None,
                   "France" if parents_faux else INCONNU)],
        destinataires=["Conseillers pédagogiques", "Parents d'élèves", "Fournisseur américain du modèle de langage"],
        composants_ia=["Modèle de langage"],
        decisions_automatisees=True, grande_echelle=True, personnes_vulnerables=True,
        acteurs=[Acteur(nom="Rectorat", role="responsable_traitement"),
                 Acteur(nom="Élèves mineurs", role="personne_concernee"),
                 Acteur(nom="Parents d'élèves", role="destinataire")],
        stockage=[Stockage(lieu="Base de données (France)", pays="France", donnees=["Notes"])])


# --- Scénario 1 : hébergement aux États-Unis ------------------------------------------------
def test_s1_hors_ue_conserve_car_la_phrase_relie_openai_aux_etats_unis(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(1), llm_cas1())
    openai = [f for f in r.flux if f.destination == "OpenAI"][0]
    assert openai.hors_ue is True and openai.statut_transfert == "confirme"


def test_s1_localisation_hors_ue_n_est_pas_un_transfert_qualifie(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(1), llm_cas1())
    assert a_manquante(r, "Flux hors UE établi : qualification du transfert")


def test_s1_flux_candidats_vers_application_n_est_pas_localise_par_l_hebergement(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(1), llm_cas1())
    assert r.flux[0].hors_ue is None


def test_s1_hors_ue_true_sans_lien_dans_la_phrase_est_remis_a_none(monkeypatch):
    """Hébergement US déclaré, mais le fournisseur cité est à Paris : pas de hors UE pour lui."""
    d = DescriptionSysteme(nom="Systeme", pays_hebergement="États-Unis",
                           description="Les CV sont hébergés aux États-Unis. Le tri utilise Mistral AI, société installée à Paris.")
    sortie = Cartographie(finalites=["Tri des CV"], flux=[flux("Systeme", "Mistral AI", True, "États-Unis")])
    r = passer_par_agent1(monkeypatch, d, sortie)
    f = r.flux[0]
    assert f.hors_ue is None and f.destination_pays == INCONNU and f.statut_transfert == "a_verifier"
    assert not r.a_transferts_hors_ue


# --- Scénario 2 : santé + validation médicale ------------------------------------------------
def test_s2_sante_et_validation_medicale_conservees(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(2), llm_cas2())
    assert [d.categorie for d in r.donnees] == ["sante"] and r.a_donnees_sensibles
    assert r.supervision_humaine.presente == "oui"
    assert r.decisions_automatisees is None


def test_s2_un_patient_n_est_pas_automatiquement_vulnerable(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(2), llm_cas2())
    assert r.personnes_vulnerables is None


def test_s2_hebergement_france_localise_le_composant_pas_les_medecins(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(2), llm_cas2())
    par_dest = {f.destination: f.hors_ue for f in r.flux}
    assert par_dest["Assistant d'aide au diagnostic"] is False
    assert par_dest["Médecins"] is None


# --- Scénario 3 : textes publics, aucune donnée personnelle ---------------------------------
def test_s3_flux_technique_conserve_sans_donnee_personnelle(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(3), llm_cas3())
    assert r.donnees == [] and r.statut_donnees_personnelles == "non_identifiees"
    assert len(r.flux) == 1 and r.flux[0].donnees == ["Textes publics de la presse"]
    assert r.decisions_automatisees is False
    assert not a_manquante(r, "Confirmer si les données")


def test_s3_flux_technique_hors_ue_n_est_pas_un_transfert_de_donnees_personnelles(monkeypatch):
    d = DescriptionSysteme(
        nom="Systeme", pays_hebergement="France",
        description="Outil qui envoie des textes publics de la presse à un service de traduction situé aux États-Unis, "
                    "sans aucune donnée personnelle.")
    sortie = Cartographie(finalites=["Traduction"], statut_donnees_personnelles="non_identifiees",
                          flux=[flux("Systeme", "Service de traduction", True, "États-Unis",
                                     donnees=["Textes publics"])])
    r = passer_par_agent1(monkeypatch, d, sortie)
    assert r.flux[0].hors_ue is True           # la localisation est un fait de la description
    assert r.a_transferts_hors_ue is False     # mais aucun transfert de données personnelles


# --- Scénario 4 : Groq sans localisation ----------------------------------------------------
def test_s4_fournisseur_identifie_ne_prouve_pas_la_localisation(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(4), llm_cas4())
    assert len(r.flux) == 4
    assert all(f.hors_ue is None and f.destination_pays == INCONNU for f in r.flux)
    assert not r.a_transferts_hors_ue


def test_s4_localisation_du_fournisseur_toujours_signalee_meme_si_le_llm_l_oublie(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(4), llm_cas4(avec_localisation_manquante=False))
    assert a_manquante(r, "Localisation du destinataire « API Groq »")


def test_s4_groq_n_est_pas_qualifie_sous_traitant_et_double_role_conserve(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(4), llm_cas4())
    roles = {(a.nom, a.role) for a in r.acteurs}
    assert ("Groq", "inconnu") in roles
    assert ("Utilisateurs du chatbot", "personne_concernee") in roles
    assert ("Utilisateurs du chatbot", "utilisateur") in roles


def test_s4_contenu_des_conversations_signale_comme_donnee_personnelle_a_confirmer(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(4), llm_cas4())
    assert a_manquante(r, "Confirmer si les données « Questions et conversations")


# --- Scénario 5 : élèves mineurs et alertes automatiques ------------------------------------
def test_s5_indices_etayes_par_la_description_sont_conserves(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(5), llm_cas5())
    assert r.personnes_vulnerables is True          # « élèves mineurs »
    assert r.grande_echelle is None                  # « plusieurs milliers d'élèves » = indice seulement
    assert r.decisions_automatisees is True          # « envoie automatiquement une alerte »


def test_s5_action_automatisee_n_est_pas_qualifiee_art_22(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(5), llm_cas5())
    assert a_manquante(r, "Art. 22 RGPD")
    assert a_manquante(r, "Grande échelle : indice relevé")


def test_s5_fournisseur_americain_et_parents_non_localises(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(5), llm_cas5(parents_faux=True))
    par_dest = {f.destination: f.hors_ue for f in r.flux}
    assert par_dest["Parents des élèves"] is None
    assert par_dest["Modèle de langage (Fournisseur américain)"] is None
    assert par_dest["Base de données (France)"] is False   # phrase « base en France »
    assert not r.a_transferts_hors_ue


def test_s5_les_vrais_vrais_sans_indice_repassent_a_none(monkeypatch):
    d = DescriptionSysteme(nom="Systeme", description="Plateforme qui calcule un score de risque pour chaque élève.")
    sortie = Cartographie(finalites=["Score"], decisions_automatisees=True, grande_echelle=True,
                          personnes_vulnerables=True)
    r = passer_par_agent1(monkeypatch, d, sortie)
    assert (r.decisions_automatisees, r.grande_echelle, r.personnes_vulnerables) == (None, None, None)


# --- Détecteurs : preuves, négations, contradictions ----------------------------------------
@pytest.mark.parametrize("texte,attendu", [
    ("Le système envoie automatiquement une alerte aux parents au-delà d'un seuil.", True),
    ("Le système calcule un score de risque pour chaque élève.", None),
    ("Le système génère automatiquement des résumés de textes.", None),
    ("Le système envoie automatiquement un e-mail de confirmation.", None),
    ("Aucune décision automatisée n'est prise.", False),
    ("Aucune décision automatisée n'est prise. Le système rejette automatiquement les CV.", None),
])
def test_detecteur_decisions(texte, attendu):
    assert c._detecter_decisions(texte) is attendu


@pytest.mark.parametrize("texte,attendu", [
    ("Plusieurs milliers d'élèves sont concernés.", True),
    ("Le service compte 300 000 clients.", True),
    ("Le dépôt contient des milliers de lignes de code.", None),
    ("Traitement à petite échelle.", False),
])
def test_detecteur_grande_echelle(texte, attendu):
    assert c._detecter_grande_echelle(texte) is attendu


@pytest.mark.parametrize("texte,attendu", [
    ("Le dispositif concerne des élèves mineurs.", True),
    ("Le service ne cible pas les enfants.", False),
    ("Les patients consultent leur dossier.", None),
    ("Le service ne cible pas les enfants. Il concerne des mineurs de 15 ans.", None),
])
def test_detecteur_vulnerables(texte, attendu):
    assert c._detecter_personnes_vulnerables(texte) is attendu


@pytest.mark.parametrize("texte,attendu", [
    ("Les médecins valident chaque proposition avant décision.", "oui"),
    ("La supervision humaine est absente.", "non"),
    ("La supervision humaine est absente. Un recruteur valide chaque décision.", "inconnu"),
    ("Aucune décision n'est prise sans validation humaine.", "oui"),
    ("Le système classe les candidatures.", "inconnu"),
])
def test_detecteur_supervision(texte, attendu):
    assert c._detecter_supervision(texte).presente == attendu


# --- Intégration LangGraph --------------------------------------------------------------------
@pytest.mark.parametrize("i,sortie", [(1, llm_cas1), (2, llm_cas2), (3, llm_cas3), (4, llm_cas4), (5, llm_cas5)])
def test_pipeline_langgraph_complet_avec_une_cartographie_realiste(i, sortie, monkeypatch, sans_fichiers):
    """Agent 1 (sortie simulée + garde-fous réels) puis Agents 2, 3, 4 et Critique en mode simulé."""
    monkeypatch.setattr(c, "_mock", lambda description: sortie())
    etat = auditer(desc(i))
    assert etat.erreur is None
    assert etat.cartographie is not None and etat.base_legale is not None
    assert etat.evaluation is not None and etat.aipd is not None


# --- Description vague (test réel du 25/12 : Gemini avait répondu « non_identifiees ») -------
def llm_vague(statut="non_identifiees", avec_flux_hors_ue=False):
    return Cartographie(
        finalites=[INCONNU], statut_donnees_personnelles=statut,
        flux=[flux("Systeme", "Service de traduction", True, "États-Unis")] if avec_flux_hors_ue else [],
        acteurs=[Acteur(nom="Équipe interne", role="utilisateur")],
        informations_manquantes=["Types de données traitées"])


def test_vague_non_identifiees_sans_declaration_devient_a_confirmer(monkeypatch):
    d = DescriptionSysteme(nom="Systeme", description="Un petit outil pour notre equipe.")
    r = passer_par_agent1(monkeypatch, d, llm_vague())
    assert r.statut_donnees_personnelles == "a_confirmer"
    assert r.finalites == [INCONNU] and r.donnees == [] and r.flux == []
    assert (r.decisions_automatisees, r.grande_echelle, r.personnes_vulnerables) == (None, None, None)
    assert r.supervision_humaine.presente == "inconnu"


def test_vague_avec_flux_hors_ue_etabli_n_est_pas_ecarte_a_tort(monkeypatch):
    d = DescriptionSysteme(nom="Systeme", pays_hebergement="France",
                           description="Un petit outil qui envoie les textes de l'equipe a un service de traduction situe aux Etats-Unis.")
    r = passer_par_agent1(monkeypatch, d, llm_vague(avec_flux_hors_ue=True))
    assert r.statut_donnees_personnelles == "a_confirmer"
    assert r.a_transferts_hors_ue is True


def test_non_identifiees_conserve_quand_l_absence_est_declaree(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(3), llm_cas3())
    assert r.statut_donnees_personnelles == "non_identifiees"

# --- Gemini renvoie None alors que la preuve est écrite (observé sur le scénario 5) ----------
def test_cas5_llm_prudent_les_preuves_explicites_sont_retablies(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(5), Cartographie(finalites=["Score"]))
    assert r.decisions_automatisees is True
    assert r.personnes_vulnerables is True
    assert r.grande_echelle is None
    assert a_manquante(r, "Art. 22")
    assert a_manquante(r, "Grande échelle : indice relevé")


def test_grande_echelle_explicite_reste_etablie(monkeypatch):
    d = DescriptionSysteme(nom="S", description="Traitement à grande échelle de données clients.")
    r = passer_par_agent1(monkeypatch, d, Cartographie(finalites=["Suivi"], grande_echelle=True))
    assert r.grande_echelle is True


@pytest.mark.parametrize("texte", [
    "L'outil corrige des erreurs mineures dans les factures.",
    "Un incident mineur déclenche un ticket.",
    "L'application aide les patients et les élèves.",
])
def test_pas_de_vulnerabilite_inventee(monkeypatch, texte):
    d = DescriptionSysteme(nom="S", description=texte)
    r = passer_par_agent1(monkeypatch, d, Cartographie(finalites=["Suivi"]))
    assert r.personnes_vulnerables is None


def test_agent3_ne_dit_pas_absente_quand_un_indice_existe(monkeypatch):
    from agents.evaluateur_risque import informations_insuffisantes

    r = passer_par_agent1(monkeypatch, desc(5), Cartographie(finalites=["Score"]))
    etat = EtatAudit(entree=desc(5), cartographie=r)
    lignes = [i for i in informations_insuffisantes(etat) if "traitement à grande échelle" in i]
    assert len(lignes) == 1 and "à qualifier" in lignes[0] and "absente" not in lignes[0]


# --- Écarts observés dans la trace réelle du scénario 5 (25/12) -----------------------------
def llm_cas5_trace():
    """Extrait fidèle des champs utiles de la réponse réelle de gemini-3.5-flash."""
    base = ["Notes", "Absences", "Messages des élèves"]
    return Cartographie(
        finalites=["Calcul d'un score de risque de décrochage"],
        donnees=[donnee("Notes", "autre"), donnee("Absences", "autre"),
                 donnee("Messages des élèves", "contenu_utilisateur"),
                 donnee("Adresses email", "contact")],
        flux=[flux("Plateforme EduScore", "Modèle de langage (Fournisseur américain)", donnees=base),
              flux("Plateforme EduScore", "Conseillers pédagogiques",
                   donnees=["Score de risque de décrochage"])],
        destinataires=["Fournisseur américain (sous-traitant du modèle de langage)"],
        sorties=["Score de risque de décrochage", "Alerte automatique envoyée aux parents"])


def test_s5_le_score_est_ajoute_aux_donnees(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(5), llm_cas5_trace())
    scores = [d for d in r.donnees if "Score" in d.nom]
    assert len(scores) == 1 and scores[0].statut_identification == "a_confirmer"
    assert r.statut_donnees_personnelles == "a_confirmer"


def test_s5_score_deja_present_non_duplique(monkeypatch):
    sortie = llm_cas5_trace()
    sortie.donnees.append(donnee("Score de risque", "autre"))
    r = passer_par_agent1(monkeypatch, desc(5), sortie)
    assert len([d for d in r.donnees if "Score" in d.nom]) == 1


def test_score_non_ecrit_dans_la_description_n_est_pas_ajoute(monkeypatch):
    d = DescriptionSysteme(nom="S", description="La plateforme collecte les notes des utilisateurs.")
    r = passer_par_agent1(monkeypatch, d, llm_cas5_trace())
    assert not any("Score" in x.nom for x in r.donnees)


def test_s5_contenu_envoye_au_modele_signale_a_confirmer(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(5), llm_cas5_trace())
    assert a_manquante(r, "Données effectivement transmises à « Modèle de langage")
    assert not a_manquante(r, "Données effectivement transmises à « Conseillers")


def test_s5_destinataire_sans_qualification_de_sous_traitant(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(5), llm_cas5_trace())
    assert r.destinataires == ["Fournisseur américain"]


@pytest.mark.parametrize("destination,attendu", [
    ("Stockage", False),
    ("Base PostgreSQL", False),
    ("Stockage chez le fournisseur", None),
    ("Parents", None),
])
def test_s5_localisation_du_stockage(monkeypatch, destination, attendu):
    sortie = Cartographie(finalites=["Score"],
                          flux=[flux("Plateforme", destination, False, "France")])
    r = passer_par_agent1(monkeypatch, desc(5), sortie)
    assert r.flux[0].hors_ue is attendu


@pytest.mark.parametrize("destination,attendu", [
    ("Plateforme EduScore", INCONNU),      # observé : « France » sur le retour du modèle
    ("Parents", INCONNU),
    ("Base de données", "France"),         # « stockées dans une base en France »
])
def test_s5_pays_affirme_avec_hors_ue_inconnu(monkeypatch, destination, attendu):
    sortie = Cartographie(finalites=["Score"],
                          flux=[flux("Modèle de langage", destination, None, "France")])
    r = passer_par_agent1(monkeypatch, desc(5), sortie)
    assert r.flux[0].destination_pays == attendu and r.flux[0].hors_ue is None


# --- Fournisseur externe non localisé : vérifier les art. 44 à 49 sans conclure ---------------
def llm_externe(destination, fournisseur=None):
    return Cartographie(
        finalites=["Service"],
        donnees=[donnee("Données des personnes", "contenu_utilisateur")],
        flux=[flux("Personnes", "Plateforme"), flux("Plateforme", destination)],
        composants_ia_detail=[ComposantIA(nom=destination, fournisseur=fournisseur)] if fournisseur else [])


@pytest.mark.parametrize("i,destination,fournisseur", [
    (4, "API Groq", "Groq"),
    (5, "Modèle de langage (Fournisseur américain)", None),
    (5, "Modèle de langage", "Fournisseur américain"),
])
def test_s4_s5_fournisseur_non_localise_transfert_a_verifier(monkeypatch, i, destination, fournisseur):
    r = passer_par_agent1(monkeypatch, desc(i), llm_externe(destination, fournisseur))
    collecte, externe = r.flux
    assert collecte.statut_transfert == "confirme"          # autre flux inchangé
    assert externe.destination == destination               # le flux reste recensé
    assert externe.statut_transfert == "a_verifier"
    assert externe.hors_ue is None and externe.destination_pays == INCONNU
    assert r.transferts_a_verifier and not r.a_transferts_hors_ue
    assert a_manquante(r, f"Flux vers « {destination} »")


def llm_cas5_confirme():
    """Cas observé avec Gemini : flux vers le fournisseur « confirme », localisation inconnue."""
    sortie = llm_cas5()
    sortie.flux[0].statut_transfert = "confirme"
    return sortie


@pytest.mark.parametrize("sortie", [llm_cas4, llm_cas5_confirme])
def test_s4_s5_l_agent2_recherche_les_articles_44_a_49(sortie, monkeypatch, sans_fichiers):
    from agents import verificateur_base_legale as v

    requetes = []
    origine = v.rechercher

    def espion(q, **kw):
        requetes.append(q)
        return origine(q, **kw)

    monkeypatch.setattr(v, "rechercher", espion)
    monkeypatch.setattr(c, "_mock", lambda description: sortie())
    etat = auditer(desc(4 if sortie is llm_cas4 else 5))

    assert etat.erreur is None
    assert any("articles 44 à 49" in q for q in requetes)
    assert any(s.source == "RGPD" and s.article in {f"Art. {n}" for n in range(44, 50)}
               for s in etat.base_legale.sources)
    assert etat.base_legale.transferts_encadres is None
    assert not etat.cartographie.a_transferts_hors_ue
    assert etat.critiques[-1].erreurs_deterministes == []


@pytest.mark.parametrize("destination,fournisseur", [
    ("Conseillers pédagogiques", None),
    ("Parents", None),
    ("Base de données", None),
    ("Modèle interne", "Équipe interne"),
])
def test_destination_non_externe_inchangee(monkeypatch, destination, fournisseur):
    r = passer_par_agent1(monkeypatch, desc(5), llm_externe(destination, fournisseur))
    assert r.flux[1].statut_transfert == "confirme" and not r.transferts_a_verifier


def test_fournisseur_sans_donnee_personnelle_non_concerne(monkeypatch):
    sortie = llm_cas3()
    sortie.flux = [flux("Outil interne", "Fournisseur du modèle")]
    r = passer_par_agent1(monkeypatch, desc(3), sortie)
    assert r.flux[0].statut_transfert == "confirme" and not r.transferts_a_verifier


def test_fournisseur_localise_hors_ue_reste_confirme(monkeypatch):
    r = passer_par_agent1(monkeypatch, desc(1), llm_cas1())
    assert r.flux[1].hors_ue is True and r.flux[1].statut_transfert == "confirme"


# --- Section 5 : données manifestement personnelles et données ambiguës ----------------------
TEXTE_TRICV = (
    "Application de tri automatique des CV pour le recrutement, hébergée aux États-Unis via OpenAI. "
    "Les candidats envoient leur CV et leurs coordonnées par un formulaire en ligne. "
    "Le système analyse les CV avec un modèle de langage et classe les candidats par pertinence. "
    "Un recruteur valide chaque présélection avant tout contact avec les candidats. "
    "Les données sont conservées 12 mois dans une base de données en France.")


def _cartographie_tricv():
    return Cartographie(
        finalites=["Tri automatique des CV"],
        donnees=[
            donnee("CV", "contenu_utilisateur", pers="Candidats", source="Candidats"),
            donnee("Coordonnées", "contact", pers="Candidats", source="Candidats"),
            donnee("Classement par pertinence", "autre", pers="Candidats", source="Modele de langage"),
            donnee("Données de formulaire", "autre", pers=INCONNU, source="Formulaire", statut="a_confirmer"),
            donnee("Journaux de connexion", "connexion_technique", pers=INCONNU, source="Système",
                   statut="a_confirmer"),
            donnee("Adresse IP", "connexion_technique", pers=INCONNU, source="Serveur", statut="a_confirmer"),
            donnee("Questions et conversations des utilisateurs", "contenu_utilisateur",
                   pers="Utilisateurs", source="Chatbot"),
        ],
        flux=[flux("Candidats", "Application", None, INCONNU, "confirme")],
        statut_donnees_personnelles="identifiees",
        supervision_humaine=SupervisionHumaine(
            presente="oui",
            description="Un recruteur valide chaque présélection avant tout contact avec les candidats."),
    )


def test_s5_cv_coordonnees_et_classement_non_redemandes():
    infos = c._informations_a_qualifier(_cartographie_tricv(), TEXTE_TRICV)
    assert not any("« CV »" in m for m in infos)
    assert not any("« Coordonnées »" in m for m in infos)
    assert not any("« Classement par pertinence »" in m for m in infos)


def test_s5_donnees_ambigues_et_techniques_restent_a_confirmer():
    infos = c._informations_a_qualifier(_cartographie_tricv(), TEXTE_TRICV)
    assert any("« Données de formulaire »" in m for m in infos)
    assert any("« Journaux de connexion »" in m for m in infos)
    assert any("« Adresse IP »" in m for m in infos)
    assert any("« Questions et conversations des utilisateurs »" in m for m in infos)


def test_s5_cv_anonyme_reste_a_confirmer():
    carto = _cartographie_tricv()
    carto.donnees = [DonneeTraitee(
        nom="CV", categorie="contenu_utilisateur", personnes_concernees="Candidats", source="Candidats",
        justification="CV anonyme sans identité.", statut_identification="confirmee")]
    carto.supervision_humaine = SupervisionHumaine(presente="non")
    infos = c._informations_a_qualifier(carto, "Les candidats envoient des CV anonymes.")
    assert any("« CV »" in m for m in infos)


def test_s5_questions_sur_donnees_transmises_au_modele_conservees():
    carto = _cartographie_tricv()
    carto.flux = [flux("Application", "Modele de langage", None, INCONNU, "confirme", donnees=["CV"])]
    carto.supervision_humaine = SupervisionHumaine(presente="non")
    infos = c._informations_a_qualifier(carto, TEXTE_TRICV)
    assert any(m == "Données effectivement transmises à « Modele de langage » : à confirmer" for m in infos)


def test_s2_supervision_presente_ajoute_questions_ciblees_sans_reponse():
    infos = c._informations_a_qualifier(_cartographie_tricv(), TEXTE_TRICV)
    assert "Le recruteur examine-t-il aussi les candidats écartés ou mal classés ?" in infos
    assert "Le recruteur peut-il modifier ou annuler le classement ?" in infos
    assert any("réelle capacité de décision" in m and "pouvoir effectif" in m for m in infos)
    assert "Les candidats sont-ils informés et peuvent-ils contester une décision ?" in infos
    assert not any("Constat" in m or "applicable" in m for m in infos)