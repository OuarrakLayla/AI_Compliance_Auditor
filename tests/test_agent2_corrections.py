"""Agent 2 : article 6.3, transferts (nationalité ≠ localisation) et article 22.

Aucun appel Gemini : la réponse du modèle est SIMULÉE (monkeypatch de `appeler_json`), la
recherche réglementaire est BM25 (voir conftest.py). On teste ce que le code garantit, pas ce que
dirait le modèle. Les cartographies viennent des tests de régression de l'Agent 1.
"""
import pytest  # noqa: E402

import config  # noqa: E402

from agents import verificateur_base_legale as v2  # noqa: E402
from orchestration.graph import auditer  # noqa: E402
from schemas.audit import (AnalyseFinalite, Cartographie, DescriptionSysteme, EtatAudit,  # noqa: E402
                           Flux, INCONNU, LegalAnalysis, VerificationBaseLegale)
from schemas.legal_analysis import LegalObligation  # noqa: E402
from tests.test_agent1_regression import desc, llm_cas1, llm_cas4, llm_cas5  # noqa: E402


# --- utilitaires ------------------------------------------------------------------------------
def analyse(finalite, base=None, conforme=None, points=(), justification="Justification."):
    return AnalyseFinalite(finalite=finalite, base_legale=base, conforme=conforme,
                           points_attention=list(points), justification=justification)


def obligation(reference, statut="applicable", texte="Obligation."):
    return LegalObligation(regulation="RGPD", reference=reference, obligation=texte,
                           justification="Parce que.", source="RGPD_2016_679_FR.pdf", page=62, status=statut)


def executer_agent2(monkeypatch, i, cartographie, reponse):
    """Exécute l'Agent 2 sur le scénario i avec une réponse simulée du modèle."""
    monkeypatch.setattr(v2, "appeler_json", lambda **kw: reponse)
    etat = EtatAudit(entree=desc(i), cartographie=cartographie)
    return v2.executer(etat)["base_legale"]


def reponse_scenario5(**kw):
    """Réponse simulée proche de celle observée avec Gemini sur le scénario 5."""
    defaut = dict(
        analyses=[
            analyse("Évaluation du risque de décrochage scolaire des élèves mineurs", "mission_interet_public",
                    conforme=True, points=["Transfert éventuel de données vers un fournisseur américain à clarifier"],
                    justification="Le rectorat est une autorité publique (art. 6.1.e)."),
            analyse("Envoi automatique d'alertes aux parents", "mission_interet_public",
                    points=["Caractère automatisé de l'alerte : intervention humaine à vérifier"]),
        ],
        transferts_encadres=True,
        analyse_juridique=LegalAnalysis(
            obligations=[obligation("Article 46", "applicable")],
            missing_information=["Garanties appropriées pour le transfert hors UE vers le fournisseur américain"],
            general_observations=["Le transfert hors UE vers les États-Unis doit être encadré."]),
    )
    defaut.update(kw)
    return VerificationBaseLegale(**defaut)


def carto_flux_hors_ue_etabli():
    return Cartographie(finalites=["Hébergement"], flux=[
        Flux(origine="Système", destination="Prestataire", hors_ue=True, destination_pays="États-Unis",
             statut_transfert="confirme")])


# --- Problème 1 : article 6.3 ------------------------------------------------------------------
def test_art63_signale_pour_mission_d_interet_public(monkeypatch):
    res = executer_agent2(monkeypatch, 5, llm_cas5_garde(), reponse_scenario5())
    for a in res.analyses:
        assert any(p.startswith("Art. 6.3 RGPD") for p in a.points_attention)
    assert any(m.startswith("Art. 6.3 RGPD") for m in res.analyse_juridique.missing_information)


def test_art63_ne_declare_pas_la_base_conforme_sans_texte(monkeypatch):
    res = executer_agent2(monkeypatch, 5, llm_cas5_garde(), reponse_scenario5())
    assert res.analyses[0].conforme is None            # le modèle avait répondu True


def test_art63_n_invente_aucun_texte_juridique(monkeypatch):
    res = executer_agent2(monkeypatch, 5, llm_cas5_garde(), reponse_scenario5())
    assert [o.reference for o in res.analyse_juridique.obligations] == ["Article 46"]   # rien d'ajouté
    assert "code de l'éducation" not in " ".join(a.justification for a in res.analyses).lower()


def test_art63_non_applicable_a_une_base_contractuelle(monkeypatch):
    rep = VerificationBaseLegale(analyses=[analyse("Support client", "contrat", conforme=True)])
    res = executer_agent2(monkeypatch, 4, llm_cas4(), rep)
    assert not any("6.3" in p for p in res.analyses[0].points_attention)
    assert not any("6.3" in m for m in res.analyse_juridique.missing_information)


def test_art63_recherche_declenchee_par_une_autorite_publique(monkeypatch):
    res = executer_agent2(monkeypatch, 5, llm_cas5_garde(), reponse_scenario5())
    assert any(e.article == "Art. 6" for e in res.sources)


# --- Problème 2 : transferts ---------------------------------------------------------------------
def test_transfert_non_affirme_quand_seul_le_fournisseur_est_americain(monkeypatch):
    res = executer_agent2(monkeypatch, 5, llm_cas5_garde(), reponse_scenario5())
    textes = " ".join(res.analyse_juridique.missing_information + res.analyse_juridique.general_observations)
    assert "transfert hors UE vers" not in textes
    assert "transfert éventuel (localisation non établie) hors UE" in " ".join(res.analyse_juridique.missing_information)


def test_phrase_deja_prudente_non_modifiee(monkeypatch):
    res = executer_agent2(monkeypatch, 5, llm_cas5_garde(), reponse_scenario5())
    assert "Transfert éventuel de données vers un fournisseur américain à clarifier" in res.analyses[0].points_attention


def test_transfert_jamais_encadre_ni_conforme_sans_preuve(monkeypatch):
    res = executer_agent2(monkeypatch, 5, llm_cas5_garde(), reponse_scenario5())
    assert res.transferts_encadres is None
    assert all(a.conforme is None for a in res.analyses)


def test_obligation_chapitre_v_passe_a_verifier_sans_localisation_etablie(monkeypatch):
    res = executer_agent2(monkeypatch, 5, llm_cas5_garde(), reponse_scenario5())
    ob = res.analyse_juridique.obligations[0]
    assert ob.status in ("à vérifier", "non déterminé")      # jamais « applicable »


def test_pays_cite_sans_preuve_est_signale(monkeypatch):
    """Le modèle écrit « États-Unis » alors que la description ne donne que la nationalité."""
    res = executer_agent2(monkeypatch, 5, llm_cas5_garde(), reponse_scenario5())
    assert any(o.startswith("Localisation du traitement ou de l'hébergement non établie")
               for o in res.analyse_juridique.general_observations)


def test_localisation_hors_ue_etablie_conserve_le_texte_du_modele(monkeypatch):
    d = DescriptionSysteme(nom="Systeme", pays_hebergement="États-Unis",
                           description="Application hébergée aux États-Unis qui traite les coordonnées des clients.")
    rep = VerificationBaseLegale(
        analyses=[analyse("Gestion clients", "contrat")], transferts_encadres=True,
        analyse_juridique=LegalAnalysis(obligations=[], general_observations=[
            "Le transfert hors UE vers les États-Unis doit être encadré."]))
    monkeypatch.setattr(v2, "appeler_json", lambda **kw: rep)
    carto = carto_flux_hors_ue_etabli()
    res = v2.executer(EtatAudit(entree=d, cartographie=carto))["base_legale"]
    assert "Le transfert hors UE vers les États-Unis doit être encadré." in res.analyse_juridique.general_observations
    assert res.transferts_encadres is None                    # aucune garantie prouvée


def test_articles_44_a_49_recuperes_si_fournisseur_non_localise(monkeypatch):
    for i, carto in ((4, llm_cas4_garde()), (5, llm_cas5_garde())):
        res = executer_agent2(monkeypatch, i, carto, VerificationBaseLegale(analyses=[analyse("f", None)]))
        assert any(e.article in ("Art. 44", "Art. 45", "Art. 46", "Art. 49") for e in res.sources)
        assert any(e.article == "Art. 44" for e in res.sources)


def test_pas_de_recherche_chapitre_v_sans_flux_a_verifier(monkeypatch):
    sans = Cartographie(finalites=["Résumés de textes publics"])
    res = executer_agent2(monkeypatch, 3, sans, VerificationBaseLegale(analyses=[analyse("f", None)]))
    assert not any(e.article == "Art. 44" for e in res.sources)


# --- Problème 3 : article 22 ----------------------------------------------------------------------
def test_art22_recupere_et_signale_pour_une_action_automatisee(monkeypatch):
    res = executer_agent2(monkeypatch, 5, llm_cas5_garde(), reponse_scenario5())
    assert any(e.article == "Art. 22" for e in res.sources)
    alerte = res.analyses[1]
    assert any(p.startswith("Art. 22 RGPD") for p in alerte.points_attention)
    assert any(m.startswith("Art. 22 RGPD") for m in res.analyse_juridique.missing_information)


def test_art22_signalement_cible_la_finalite_automatisee(monkeypatch):
    res = executer_agent2(monkeypatch, 5, llm_cas5_garde(), reponse_scenario5())
    assert not any(p.startswith("Art. 22 RGPD") for p in res.analyses[0].points_attention)


def test_art22_non_signale_sans_decision_automatisee(monkeypatch):
    res = executer_agent2(monkeypatch, 4, llm_cas4_garde(), VerificationBaseLegale(analyses=[analyse("f", None)]))
    assert not any("Art. 22 RGPD" in p for a in res.analyses for p in a.points_attention)
    assert not any(e.article == "Art. 22" for e in res.sources)


def test_art22_n_est_pas_qualifie_comme_effet_juridique(monkeypatch):
    res = executer_agent2(monkeypatch, 5, llm_cas5_garde(), reponse_scenario5())
    note = [m for m in res.analyse_juridique.missing_information if m.startswith("Art. 22")][0]
    assert "à qualifier" in note and "non établi" in note


def test_corrections_idempotentes(monkeypatch):
    etat = EtatAudit(entree=desc(5), cartographie=llm_cas5_garde())
    une = v2.appliquer_corrections(reponse_scenario5(), etat)
    deux = v2.appliquer_corrections(une.model_copy(deep=True), etat)
    assert une.model_dump() == deux.model_dump()


# --- Intégration LangGraph -----------------------------------------------------------------------------
@pytest.fixture
def sans_fichiers(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FICHIER_REVUE", tmp_path / "revue.json")
    monkeypatch.setattr(config, "DOSSIER_RAPPORTS", tmp_path)


@pytest.mark.parametrize("i,sortie", [(1, llm_cas1), (4, llm_cas4), (5, llm_cas5)])
def test_pipeline_complet_avec_les_corrections_de_l_agent_2(i, sortie, monkeypatch, sans_fichiers):
    from agents import cartographe
    monkeypatch.setattr(cartographe, "_mock", lambda description: sortie())
    etat = auditer(desc(i))
    assert etat.erreur is None
    assert etat.base_legale is not None and etat.aipd is not None


# --- cartographies passées par les garde-fous réels de l'Agent 1 ---------------------------------------------
def llm_cas5_garde(monkeypatch=None):
    from agents import cartographe
    old = config.LLM_MODE
    config.LLM_MODE = "gemini"
    orig = cartographe.appeler_json
    cartographe.appeler_json = lambda **kw: llm_cas5()
    try:
        return cartographe.executer(EtatAudit(entree=desc(5)))["cartographie"]
    finally:
        cartographe.appeler_json = orig
        config.LLM_MODE = old


def llm_cas4_garde():
    from agents import cartographe
    old = config.LLM_MODE
    config.LLM_MODE = "gemini"
    orig = cartographe.appeler_json
    cartographe.appeler_json = lambda **kw: llm_cas4()
    try:
        return cartographe.executer(EtatAudit(entree=desc(4)))["cartographie"]
    finally:
        cartographe.appeler_json = orig
        config.LLM_MODE = old

# --- Art. 22 quand l'Agent 1 renvoie None -----------------------------------------------------
def art22_recherche(monkeypatch, texte, valeur):
    """Exécute l'Agent 2 et indique si l'art. 22 a été recherché, avec le résultat."""
    requetes = []
    monkeypatch.setattr(v2, "rechercher", lambda q, **kw: requetes.append(q) or [])
    monkeypatch.setattr(v2, "appeler_json", lambda **kw: VerificationBaseLegale(
        analyses=[analyse("Envoi d'alertes")]))
    carto = Cartographie(finalites=["Envoi d'alertes"], decisions_automatisees=valeur)
    etat = EtatAudit(entree=DescriptionSysteme(nom="S", description=texte), cartographie=carto)
    res = v2.executer(etat)["base_legale"]
    return v2.REQUETE_ART22 in requetes, carto, res


@pytest.mark.parametrize("texte", [
    "Le système émet des alertes automatiques aux parents.",
    "Une décision automatisée classe les dossiers.",
    "L'outil réalise un profilage des élèves.",
    "Le système envoie automatiquement une alerte aux parents.",
    "Les alertes sont envoyées automatiquement.",
    "Des alertes automatiques partent sans validation humaine.",
    "Il n'y a pas de profilage, mais des alertes automatiques sont envoyées.",
])
def test_art22_recherche_si_none_et_indice(monkeypatch, texte):
    cherche, carto, res = art22_recherche(monkeypatch, texte, None)
    assert cherche
    assert carto.decisions_automatisees is None                      # None reste None
    assert v2.NOTE_ART22 not in res.analyses[0].points_attention     # rien n'est affirmé
    assert v2.NOTE_ART22 not in res.analyse_juridique.missing_information


@pytest.mark.parametrize("texte", [
    "Aucune alerte automatique n'est envoyée.",
    "Aucune décision automatisée n'est prise.",
    "Le traitement est réalisé sans profilage.",
    "Le système ne fait aucun profilage.",
    "Le système n'envoie pas d'alertes automatiques.",
    "Il n'y a ni décision automatisée ni profilage.",
    "Le profilage est exclu.",
    "L'outil résume des articles de presse.",
    "Les sauvegardes sont faites automatiquement.",
])
def test_art22_pas_de_recherche_si_negation_ou_aucun_indice(monkeypatch, texte):
    assert art22_recherche(monkeypatch, texte, None)[0] is False


def test_art22_false_n_est_pas_modifie(monkeypatch):
    assert art22_recherche(monkeypatch, "Alertes automatiques.", False)[0] is False


@pytest.mark.parametrize("texte", [
    "Le système émet des alertes automatiques aux parents.",
    "Le système effectue un tri automatique des CV.",
    "Un classement automatique des candidats est réalisé.",
    "Un score automatique est attribué aux dossiers.",
    "Une décision automatique est prise.",
    "Il n'y a pas de profilage, mais un tri automatique des CV est effectué.",
])
def test_art22_indices_etendus_recherche_sans_modifier_none(monkeypatch, texte):
    cherche, carto, res = art22_recherche(monkeypatch, texte, None)
    assert cherche
    assert carto.decisions_automatisees is None
    assert not any("Art. 22" in p for p in res.analyses[0].points_attention)
    assert not any("Art. 22" in m for m in res.analyse_juridique.missing_information)


@pytest.mark.parametrize("texte", [
    "Le système ne prend aucune décision automatique.",
    "Le système ne réalise aucun tri automatique des CV.",
    "Aucun classement automatique n'est effectué.",
    "Aucun score automatique n'est calculé.",
    "Le système gère les dossiers clients.",
])
def test_art22_negations_et_absence_d_indice_ne_declenchent_rien(monkeypatch, texte):
    cherche, carto, res = art22_recherche(monkeypatch, texte, None)
    assert cherche is False
    assert carto.decisions_automatisees is None
    assert not any("Art. 22" in p for p in res.analyses[0].points_attention)
    assert not any("Art. 22" in m for m in res.analyse_juridique.missing_information)


def test_art22_indice_non_nie_dans_une_autre_phrase(monkeypatch):
    texte = "Le système ne prend aucune décision automatique. Un tri automatique des CV est réalisé."
    cherche, carto, res = art22_recherche(monkeypatch, texte, None)
    assert cherche
    assert carto.decisions_automatisees is None
    assert not any("Art. 22" in p for p in res.analyses[0].points_attention)


def test_art22_false_ne_declenche_aucune_recherche_ni_note(monkeypatch):
    cherche, carto, res = art22_recherche(monkeypatch, "Tri automatique des CV.", False)
    assert cherche is False
    assert carto.decisions_automatisees is False
    assert not any("Art. 22" in p for p in res.analyses[0].points_attention)
    assert not any("Art. 22" in m for m in res.analyse_juridique.missing_information)
