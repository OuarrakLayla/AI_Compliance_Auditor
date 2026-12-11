"""Tests de l'Agent 1 (mode simulé) : prudence, tri-états, flux, garde-fous."""
import os

os.environ["LLM_MODE"] = "mock"

import config  # noqa: E402

config.LLM_MODE = "mock"

from agents import cartographe as c  # noqa: E402
from agents import heuristiques as h  # noqa: E402
from orchestration.graph import auditer  # noqa: E402
from schemas.audit import Cartographie, DescriptionSysteme, DonneeTraitee, INCONNU  # noqa: E402


def desc(texte, pays="Non précisé", org="Non précisée"):
    return DescriptionSysteme(nom="Systeme", description=texte, pays_hebergement=pays, organisation=org)


def test_rien_invente_sur_description_vide_de_signal():
    r = c._mock(desc("Outil interne qui aide les équipes à organiser leurs réunions."))
    assert r.finalites == [INCONNU] and r.flux == []
    assert r.decisions_automatisees is None and r.grande_echelle is None and r.personnes_vulnerables is None
    assert r.supervision_humaine.presente == "inconnu"


def test_negation_ne_deborde_pas_sur_la_phrase_suivante():
    cats = h.categories_detectees("Aucune donnée de santé n'est traitée. Il stocke les questions des utilisateurs.")
    assert "sante" not in cats and "contenu_utilisateur" in cats


def test_fournisseur_seul_donne_un_flux_a_verifier_pas_un_transfert_confirme():
    r = c._mock(desc("Le système interroge l'API OpenAI pour résumer des textes."))
    assert r.transferts_a_verifier and not r.a_transferts_hors_ue
    assert r.flux[0].hors_ue is None and r.flux[0].statut_transfert == "a_verifier"


def test_hebergement_hors_ue_declare_donne_un_flux_confirme():
    r = c._mock(desc("Application de gestion de dossiers clients.", pays="États-Unis"))
    assert r.a_transferts_hors_ue


def test_nom_organisation_ne_declenche_pas_de_fournisseur():
    r = c._mock(desc("Outil interne de gestion des réunions des équipes.", org="Groq Labs"))
    assert r.flux == [] and r.composants_ia == []


def test_decisions_automatisees_tri_etat():
    assert c._mock(desc("Tri automatique des CV des candidats pour le recrutement.")).decisions_automatisees is True
    assert c._mock(desc("Le système ne prend aucune décision automatisée, il propose des CV.")).decisions_automatisees is False


def test_garde_fou_donnee_sensible_sans_justification():
    d = DonneeTraitee(nom="x", categorie="sante", personnes_concernees="a", source="b",
                      statut_identification="confirmee")
    res = c._garde_fous(Cartographie(finalites=["f"], donnees=[d]))
    assert res.donnees[0].statut_identification == "a_confirmer"


def test_pipeline_avec_valeurs_inconnues_ne_plante_pas(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FICHIER_REVUE", tmp_path / "revue.json")
    monkeypatch.setattr(config, "DOSSIER_RAPPORTS", tmp_path)
    etat = auditer(desc("Outil interne qui aide les équipes à organiser leurs réunions."))
    assert etat.erreur is None


def test_pipeline_avec_agent2_base_legale_inconnue(tmp_path, monkeypatch):
    """L'Agent 2 peut répondre « base légale indéterminée » (None) ou sans analyses : pas de plantage en aval."""
    from agents import verificateur_base_legale as v2
    from schemas.audit import AnalyseFinalite, VerificationBaseLegale
    monkeypatch.setattr(config, "FICHIER_REVUE", tmp_path / "revue.json")
    monkeypatch.setattr(config, "DOSSIER_RAPPORTS", tmp_path)
    inconnue = VerificationBaseLegale(analyses=[AnalyseFinalite(finalite="f", base_legale=None, justification="insuffisant")])
    monkeypatch.setattr(v2, "executer", lambda etat: {"base_legale": inconnue})
    import orchestration.graph as g
    if hasattr(g, "v2"):
        monkeypatch.setattr(g.v2, "executer", lambda etat: {"base_legale": inconnue})
    etat = auditer(desc("Tri automatique des CV des candidats pour le recrutement."))
    assert etat.erreur is None


def test_garde_fou_retire_remplissage_et_roles_non_etayes():
    from schemas.audit import Acteur
    carto = Cartographie(
        finalites=["f"], destinataires=["OpenAI", INCONNU],
        acteurs=[Acteur(nom="Candidats", role="personne_concernee"),
                 Acteur(nom="OpenAI", role="sous_traitant"),
                 Acteur(nom=INCONNU, role="responsable_traitement")])
    res = c._garde_fous(carto, desc("Tri des CV via OpenAI.", org="Acme"))
    assert res.destinataires == ["OpenAI"]
    assert [a.nom for a in res.acteurs] == ["Candidats", "OpenAI"]
    assert res.acteurs[1].role == "inconnu"          # sous-traitance non indiquée
    assert res.acteurs[0].role == "personne_concernee"


def test_garde_fou_conserve_un_role_explicite():
    from schemas.audit import Acteur
    carto = Cartographie(finalites=["f"], acteurs=[Acteur(nom="OpenAI", role="sous_traitant")])
    res = c._garde_fous(carto, desc("OpenAI intervient comme sous-traitant pour le traitement des CV."))
    assert res.acteurs[0].role == "sous_traitant"


def test_decision_automatisee_niee_par_sans_ni():
    r = c._mock(desc("Outil de résumé de textes publics, sans aucune donnée personnelle ni décision automatisée."))
    assert r.decisions_automatisees is False
    assert c._mock(desc("Tri automatique des CV des candidats pour le recrutement.")).decisions_automatisees is True


def test_garde_fou_retire_les_acteurs_de_remplissage_avec_parentheses():
    from schemas.audit import Acteur
    carto = Cartographie(finalites=["f"], acteurs=[Acteur(nom="Entité recruteuse (Non précisée)"),
                                                   Acteur(nom="Candidats", role="personne_concernee")])
    assert [a.nom for a in c._garde_fous(carto, desc("Tri des CV pour le recrutement.")).acteurs] == ["Candidats"]