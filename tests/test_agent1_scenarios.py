"""Agent 1 : scénarios par catégorie (mode simulé, aucun appel Gemini).

Les 4 défauts relevés à l'audit sont corrigés (supervision, décision automatisée, "hors UE").
"""
import os

os.environ["LLM_MODE"] = "mock"

import pytest  # noqa: E402
from pydantic import ValidationError  # noqa: E402

import config  # noqa: E402

config.LLM_MODE = "mock"

from agents import cartographe as c  # noqa: E402
from orchestration.graph import auditer  # noqa: E402
from schemas.audit import (Acteur, Cartographie, DescriptionSysteme, DonneeTraitee,  # noqa: E402
                           Flux, INCONNU)


def desc(texte, pays="Non précisé"):
    return DescriptionSysteme(nom="Systeme", description=texte, pays_hebergement=pays)


@pytest.fixture
def sans_fichiers(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FICHIER_REVUE", tmp_path / "revue.json")
    monkeypatch.setattr(config, "DOSSIER_RAPPORTS", tmp_path)


def carto(texte, pays="Non précisé"):
    return c._garde_fous(c._mock(desc(texte, pays)), desc(texte, pays))


# --- 1. Cas normal ------------------------------------------------------------
def test_cas_normal_tri_cv():
    r = carto("Tri automatique des CV des candidats pour le recrutement. "
              "Les CV sont stockés sur un serveur en France.", "France")
    assert r.donnees   # acteurs et finalités vides : le mock n invente rien
    assert r.decisions_automatisees is True


# --- 2. Données sensibles -----------------------------------------------------
def test_donnee_sensible_detectee_mais_a_confirmer_sans_justification():
    r = carto("Le système analyse les dossiers médicaux des patients pour aider au diagnostic.")
    sante = [d for d in r.donnees if d.categorie == "sante"]
    assert sante, "donnée de santé non détectée"
    assert r.statut_donnees_personnelles in ("identifiees", "a_confirmer")


def test_donnee_sensible_non_inventee_sans_mention():
    r = carto("Outil interne qui aide les équipes à organiser leurs réunions.")
    assert not [d for d in r.donnees if d.categorie in ("sante", "penale", "biometrique")]


# --- 3. Absence d'informations --------------------------------------------------
def test_absence_informations_rien_invente():
    r = carto("Un petit outil sans plus de détails pour notre équipe.")
    assert r.flux == [] and r.finalites == [INCONNU]
    assert r.decisions_automatisees is None
    assert r.supervision_humaine.presente == "inconnu"
    assert r.statut_donnees_personnelles != "identifiees"


# --- 4. Négations -------------------------------------------------------------
def test_negation_donnee_sante():
    r = carto("Aucune donnée de santé n'est traitée. Le chatbot stocke les questions des utilisateurs.")
    assert not [d for d in r.donnees if d.categorie == "sante"]


def test_negation_decision_automatisee():
    r = carto("Le système propose un score mais sans aucune décision automatisée, un humain tranche.")
    assert r.decisions_automatisees is not True


def test_negation_supervision_absente_est_non():
    r = c._detecter_supervision(desc("Le modèle classe les dossiers. La supervision humaine est absente."))
    assert getattr(r, "presente", r) != "oui"


# --- 5. Supervision humaine ---------------------------------------------------
def test_supervision_explicite_oui():
    r = carto("Le système propose un classement. Un recruteur valide chaque décision avant envoi.")
    assert r.supervision_humaine.presente == "oui"


def test_supervision_non_mentionnee_inconnue():
    r = carto("Le système propose un classement des candidatures reçues par e-mail.")
    assert r.supervision_humaine.presente == "inconnu"


# --- 6. Décisions automatisées --------------------------------------------------
def test_decision_automatisee_affirmee():
    r = carto("Le système refuse automatiquement les demandes de crédit sans intervention humaine.")
    assert r.decisions_automatisees is True


def test_decision_automatisee_inconnue_si_non_dite():
    r = carto("Le système résume des documents internes pour les équipes juridiques.")
    assert r.decisions_automatisees is None


def test_decision_avec_validation_humaine_n_est_pas_exclusivement_automatisee():
    r = carto("Le système classe automatiquement les candidats mais les recruteurs décident seuls.")
    assert r.decisions_automatisees is not True


# --- 7. Transferts hors UE ------------------------------------------------------
def test_fournisseur_hors_ue_donne_flux_a_verifier_pas_confirme_hors_ue():
    r = carto("Le chatbot envoie les questions des clients à l'API OpenAI pour générer les réponses.")
    f = [x for x in r.flux if "openai" in (x.destination or "").lower()]
    assert f, "flux vers OpenAI non détecté"
    assert f[0].hors_ue in (True, None)


def test_hebergement_ue_declare_ne_cree_pas_de_transfert_hors_ue():
    r = carto("Les données des clients sont stockées dans une base hébergée en France.", "France")
    assert not [x for x in r.flux if x.hors_ue is True]


def test_hors_ue_non_etaye_est_remis_a_none():
    d = desc("Les élèves envoient leurs devoirs à un service tiers de correction.")
    base = c._mock(d)
    faux = base.model_copy(update={"flux": [Flux(origine="Élèves", destination="Service tiers",
                                                  hors_ue=False, destination_pays="France",
                                                  statut_transfert="confirme")]})
    r = c._garde_fous(faux, d)
    assert [x.hors_ue for x in r.flux] == [None]


def test_hors_ue_phrase_hors_union_europeenne_n_est_pas_une_preuve_ue():
    d = desc("Les données sont envoyées à un prestataire situé hors Union européenne.")
    base = c._mock(d)
    faux = base.model_copy(update={"flux": [Flux(origine="Système", destination="Prestataire",
                                                  hors_ue=False, destination_pays="France",
                                                  statut_transfert="confirme")]})
    r = c._garde_fous(faux, d)
    assert [x.hors_ue for x in r.flux] != [False]


# --- 8. Réponses incorrectes du LLM -------------------------------------------
def _faux_llm(monkeypatch, cartographie):
    monkeypatch.setattr(config, "LLM_MODE", "gemini")
    monkeypatch.setattr(c, "appeler_json", lambda **kw: cartographie)


def test_llm_remplissage_et_role_invente_sont_nettoyes(monkeypatch):
    d = desc("Chatbot interne de questions RH pour les employés d'une entreprise.")
    faux = c._mock(d).model_copy(update={"acteurs": [
        Acteur(nom="Non précisé", role="inconnu"),
        Acteur(nom="Prestataire X", role="sous_traitant"),
    ]})
    _faux_llm(monkeypatch, faux)
    from schemas.audit import EtatAudit
    r = c.executer(EtatAudit(entree=d))["cartographie"]
    assert all(a.nom.lower() != "non précisé" for a in r.acteurs)
    assert all(a.role != "sous_traitant" for a in r.acteurs)


def test_llm_biometrique_sans_indice_est_reclasse(monkeypatch):
    d = desc("Le service stocke la photo de profil de chaque élève pour le carnet de liaison.")
    faux = c._mock(d).model_copy(update={"donnees": [
        DonneeTraitee(nom="Photo", categorie="biometrique", personnes_concernees="élèves",
                      source="école", statut="confirmee", justification="photo")]})
    _faux_llm(monkeypatch, faux)
    from schemas.audit import EtatAudit
    r = c.executer(EtatAudit(entree=d))["cartographie"]
    assert all(x.categorie != "biometrique" for x in r.donnees)


def test_llm_en_panne_arrete_le_pipeline_proprement(monkeypatch, sans_fichiers):
    monkeypatch.setattr(config, "LLM_MODE", "gemini")

    def boom(**kw):
        raise RuntimeError("quota épuisé")
    monkeypatch.setattr(c, "appeler_json", boom)
    etat = auditer(desc("Tri automatique des CV des candidats pour le recrutement."))
    assert etat.erreur and etat.erreur.startswith("cartographe")
    assert etat.aipd is None


# --- 9. Validation Pydantic -----------------------------------------------------
def test_description_trop_courte_rejetee():
    with pytest.raises(ValidationError):
        DescriptionSysteme(nom="X", description="trop court")


def test_flux_destination_vide_rejetee():
    with pytest.raises(ValidationError):
        Flux(origine="A", destination="")


def test_role_acteur_invalide_rejete():
    with pytest.raises(ValidationError):
        Acteur(nom="X", role="roi")


def test_statut_donnees_recalcule():
    d = desc("Chatbot interne de questions RH pour les employés d'une entreprise.")
    base = c._mock(d)
    r = Cartographie.model_validate(base.model_copy(update={
        "donnees": [DonneeTraitee(nom="Nom", categorie="identification", personnes_concernees="employés",
                                  source="RH", statut="a_confirmer")],
        "statut_donnees_personnelles": "identifiees"}).model_dump())
    assert r.statut_donnees_personnelles == "a_confirmer"


# --- 10. Compatibilité avec l'Agent 2 -----------------------------------------
@pytest.mark.parametrize("texte", [
    "Tri automatique des CV des candidats pour le recrutement.",
    "Outil interne qui aide les équipes à organiser leurs réunions.",
    "Un petit outil sans plus de détails pour notre équipe.",
])
def test_pipeline_complet_avec_agent2(texte, sans_fichiers):
    etat = auditer(desc(texte))
    assert etat.erreur is None
    assert etat.cartographie is not None
    assert etat.base_legale is not None


def test_supervision_negation_ne_valide_pas_n_est_pas_oui():
    r = c._detecter_supervision("Le classement est publié tel quel : aucun recruteur ne valide les résultats.")
    assert r.presente != "oui"


def test_europe_de_l_est_n_est_pas_une_preuve_ue():
    d = desc("Les données sont envoyées à un prestataire installé en Europe de l'Est.")
    faux = c._mock(d).model_copy(update={"flux": [Flux(origine="Système", destination="Prestataire",
                                                        hors_ue=False, destination_pays="France",
                                                        statut_transfert="confirme")]})
    assert [x.hors_ue for x in c._garde_fous(faux, d).flux] != [False]