"""Robustesse (cahier §10.4), cohérence entre agents (§4.5) et validation humaine (§10.5).

Tout est simulé : aucun appel réseau, aucun appel Gemini.
"""
import json

import pytest  # noqa: E402
from pydantic import BaseModel, ValidationError  # noqa: E402

import config  # noqa: E402
from agents import critique, evaluateur_risque  # noqa: E402
from agents.critique import verdict_aipd_exprime, verifier, verifier_coherence_agents  # noqa: E402
from agents.evaluateur_risque import appliquer_regles, informations_insuffisantes  # noqa: E402
from agents.heuristiques import norm  # noqa: E402
from core import llm  # noqa: E402
from orchestration import graph  # noqa: E402
from reports import file_revue  # noqa: E402
from schemas.audit import (AIPD, SECTIONS_AIPD, AnalyseFinalite, Cartographie, Critique,  # noqa: E402
                           CriteresG29, DescriptionSysteme, DonneeTraitee, EtatAudit, Flux,
                           PropositionRisque, RisqueCNIL, SectionAIPD, VerificationBaseLegale)


# --- utilitaires -------------------------------------------------------------
class _Sortie(BaseModel):
    valeur: int


class _Erreur(Exception):
    def __init__(self, code, message="erreur"):
        super().__init__(message)
        self.code = code


class _Reponse:
    def __init__(self, texte):
        self.text = texte
        self.usage_metadata = None


class _FauxGemini:
    """Rejoue une liste de comportements : Exception levée ou texte renvoyé."""

    def __init__(self, scenario):
        self.scenario = list(scenario)
        self.appels = []
        self.models = self

    def generate_content(self, model, contents, config):
        self.appels.append(model)
        action = self.scenario.pop(0)
        if isinstance(action, Exception):
            raise action
        return _Reponse(action)


@pytest.fixture
def gemini(monkeypatch):
    """Mode réel simulé : faux client Gemini, pas d'attente, traces neutralisées."""
    monkeypatch.setattr(config, "LLM_MODE", "reel")
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(config, "MODELE_SECOURS", "")
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setattr(llm, "tracer", lambda *a, **k: None)

    def installer(scenario):
        faux = _FauxGemini(scenario)
        monkeypatch.setattr(llm, "_gemini", lambda: faux)
        return faux
    return installer


def _appel():
    return llm.appeler_json(systeme="s", utilisateur="u", schema=_Sortie, modele="principal",
                            mock=lambda: _Sortie(valeur=0), etape="t")


# --- API : erreurs temporaires, réponses invalides, secours --------------------
def test_503_puis_succes(gemini):
    faux = gemini([_Erreur(503), _Erreur(503), '{"valeur": 7}'])
    assert _appel().valeur == 7 and len(faux.appels) == 3


def test_erreur_non_temporaire_sans_reessai(gemini):
    faux = gemini([_Erreur(400, "requête invalide")])
    with pytest.raises(_Erreur):
        _appel()
    assert len(faux.appels) == 1


def test_bascule_sur_modele_de_secours(gemini, monkeypatch):
    monkeypatch.setattr(config, "MODELE_SECOURS", "secours")
    faux = gemini([_Erreur(429)] * (len(llm.ATTENTES) + 1) + ['{"valeur": 1}'])
    assert _appel().valeur == 1 and faux.appels[-1] == "secours"


def test_tous_les_modeles_indisponibles(gemini, monkeypatch):
    monkeypatch.setattr(config, "MODELE_SECOURS", "secours")
    gemini([_Erreur(503)] * 2 * (len(llm.ATTENTES) + 1))
    with pytest.raises(RuntimeError, match="aucun modèle disponible"):
        _appel()


def test_json_invalide_puis_corrige(gemini):
    faux = gemini(["pas du json", '{"valeur": 3}'])
    assert _appel().valeur == 3 and len(faux.appels) == 2


def test_reponse_vide_reessayee(gemini):
    faux = gemini(["", '{"valeur": 4}'])
    assert _appel().valeur == 4 and len(faux.appels) == 2


def test_json_toujours_invalide_leve_une_erreur(gemini, monkeypatch):
    gemini(['{"valeur": "x"}'] * (config.MAX_REESSAIS_JSON + 1))
    with pytest.raises(RuntimeError, match="invalide"):
        _appel()


# --- Orchestration : arrêt propre et boucle bornée -----------------------------
DESC = DescriptionSysteme(nom="TriCV", description="Tri automatique des CV des candidats pour le recrutement.")


@pytest.fixture
def sans_fichiers(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FICHIER_REVUE", tmp_path / "revue.json")
    monkeypatch.setattr(config, "DOSSIER_RAPPORTS", tmp_path)


def test_erreur_d_un_agent_arrete_le_plan(monkeypatch, sans_fichiers):
    def boom(etat):
        raise RuntimeError("API indisponible")
    monkeypatch.setattr(evaluateur_risque, "executer", boom)
    etat = graph.auditer(DESC)
    assert etat.erreur and etat.erreur.startswith("evaluateur")
    assert etat.cartographie is not None and etat.aipd is None   # rien n'est rédigé sur une base fausse


def test_boucle_de_reflexion_bornee(monkeypatch, sans_fichiers):
    monkeypatch.setattr(critique, "verifier", lambda aipd, etat: ["erreur persistante"])
    etat = graph.auditer(DESC)
    assert etat.erreur is None
    assert etat.iteration == config.MAX_ITERATIONS_REFLEXION + 1
    assert len(etat.critiques) == config.MAX_ITERATIONS_REFLEXION + 1
    assert not etat.critiques[-1].ok          # erreur non résolue : visible pour le relecteur


def test_reflexion_corrige_la_critique_et_finit_dans_la_limite(monkeypatch, sans_fichiers):
    monkeypatch.setattr(config, "MAX_ITERATIONS_REFLEXION", 1)
    verdicts = iter([["Le niveau AI Act calculé est absent."], []])
    monkeypatch.setattr(critique, "verifier", lambda aipd, etat: next(verdicts))
    etat = graph.auditer(DESC)
    assert etat.erreur is None
    assert len(etat.critiques) == 2
    assert not etat.critiques[0].ok and etat.critiques[-1].ok
    assert etat.iteration == 2 == config.MAX_ITERATIONS_REFLEXION + 1


@pytest.mark.parametrize("iteration, ok, attendu", [
    (1, False, "redacteur"), (config.MAX_ITERATIONS_REFLEXION + 1, False, graph.END), (1, True, graph.END)])
def test_routage_apres_critique(iteration, ok, attendu):
    etat = EtatAudit(entree=DESC, iteration=iteration,
                     critiques=[Critique(erreurs_deterministes=[] if ok else ["x"])])
    assert graph._apres_critique(etat) == attendu


def test_description_trop_courte_rejetee():
    with pytest.raises(ValidationError):
        DescriptionSysteme(nom="S", description="court")


def test_description_vague_ne_plante_pas(sans_fichiers):
    etat = graph.auditer(DescriptionSysteme(nom="Outil", description="Un outil interne qui aide les équipes."))
    assert etat.erreur is None and etat.aipd is not None


# --- Cohérence entre agents (Critique) -----------------------------------------
def _carto(**kw):
    base = dict(finalites=["Audit"], donnees=[DonneeTraitee(nom="email", categorie="contact",
                                                            personnes_concernees="contacts", source="saisie")])
    base.update(kw)
    return Cartographie(**base)


def _etat(carto, base=None):
    return EtatAudit(entree=DESC, cartographie=carto, base_legale=base)


def _base(bl):
    return VerificationBaseLegale(analyses=[AnalyseFinalite(finalite="Audit", base_legale=bl, justification="j")])


def test_base_legale_indeterminee_doit_etre_signalee():
    etat = _etat(_carto(), _base(None))
    assert verifier_coherence_agents(etat, norm("Le rapport est complet."))
    ok = norm("La base légale (art. 6 RGPD) n'est pas encore déterminée.")
    assert not verifier_coherence_agents(etat, ok)


def test_base_legale_determinee_pas_d_erreur():
    assert not verifier_coherence_agents(_etat(_carto(), _base("interets_legitimes")), norm("Rapport."))


def test_informations_manquantes_doivent_apparaitre():
    etat = _etat(_carto(informations_manquantes=["Durée de conservation des journaux"]))
    assert verifier_coherence_agents(etat, norm("Tout est décrit."))
    assert not verifier_coherence_agents(etat, norm("La durée de conservation reste à préciser."))


def test_transfert_a_verifier_doit_etre_mentionne():
    flux = Flux(origine="App", destination="API", statut_transfert="a_verifier")
    etat = _etat(_carto(flux=[flux]))
    assert verifier_coherence_agents(etat, norm("Sécurité du traitement."))
    assert not verifier_coherence_agents(etat, norm("Le transfert hors UE est à vérifier."))


def test_article_inconnu_ai_act_detecte():
    etat = _etat(_carto())
    aipd = AIPD(titre="t", sections=[SectionAIPD(titre=SECTIONS_AIPD[0], contenu="Voir art. 999 AI Act. " * 3)])
    assert "art. 999 AI Act" in " ".join(verifier(aipd, etat))


def test_remarques_llm_optionnelles_ne_bloquent_pas_la_critique(monkeypatch):
    monkeypatch.setattr(config, "LLM_MODE", "reel")

    def indisponible(**kwargs):
        raise RuntimeError("Gemini indisponible")

    monkeypatch.setattr(critique, "appeler_json", indisponible)
    etat = _etat(_carto())
    etat.aipd = AIPD(titre="t", sections=[SectionAIPD(titre=SECTIONS_AIPD[0], contenu="x" * 30)])
    resultat = critique.executer(etat)
    assert resultat["critiques"][-1].remarques_llm == []


@pytest.mark.parametrize("phrase", [
    "une AIPD n'est pas obligatoirement requise selon les critères G29",
    "une AIPD n'étant pas obligatoire au titre des critères G29 mais recommandée",
    "L'AIPD est non obligatoire mais recommandée.",
    "Cette analyse d'impact est facultative."])
def test_formulations_non_obligatoire(phrase):
    oblig, non_oblig = verdict_aipd_exprime(norm(phrase))
    assert non_oblig and not oblig


@pytest.mark.parametrize("phrase", [
    "Une AIPD est obligatoire (2 critères G29 remplis).",
    "L'AIPD est obligatoire ; la consultation préalable n'est pas obligatoire."])
def test_formulations_obligatoire(phrase):
    oblig, non_oblig = verdict_aipd_exprime(norm(phrase))
    assert oblig and not non_oblig


def test_consultation_non_obligatoire_n_est_pas_un_verdict_aipd():
    assert verdict_aipd_exprime(norm("La consultation préalable n'est pas obligatoire.")) == (False, False)


# --- Agent 3 : informations insuffisantes ------------------------------------
def _prop():
    c = {k: 0 for k in CriteresG29.model_fields}
    risques = [RisqueCNIL(type=t, sources_risque=["x"], impacts=["y"], gravite=2, vraisemblance=2, mesures=["m"])
               for t in ("acces_illegitime", "modification_non_desiree", "disparition_donnees")]
    return PropositionRisque(domaine_annexe_iii="aucun", pratique_interdite=False, interaction_directe_humains=False,
                             genere_contenu_synthetique=False, justification_ai_act="j",
                             criteres_g29=CriteresG29(**c), risques=risques)


def test_agent3_signale_les_informations_insuffisantes():
    flux = Flux(origine="App", destination="API Gemini", statut_transfert="a_verifier")
    etat = _etat(_carto(flux=[flux], informations_manquantes=["Durée de conservation"]), _base(None))
    texte = " | ".join(informations_insuffisantes(etat))
    assert "grande échelle" in texte and "API Gemini" in texte and "Base légale" in texte and "Durée" in texte
    assert appliquer_regles(_prop(), etat).informations_insuffisantes   # exposé dans l'évaluation


def test_agent3_rien_a_signaler_quand_tout_est_connu():
    etat = _etat(_carto(grande_echelle=False, personnes_vulnerables=False, decisions_automatisees=False),
                 _base("interets_legitimes"))
    assert informations_insuffisantes(etat) == []


# --- Validation humaine (cahier §10.5) ---------------------------------------
def _soumis(sans_fichiers):
    etat = _etat(_carto())
    etat.id_execution = "abc123"
    return file_revue.soumettre(etat)


def test_audit_soumis_est_en_attente_sans_pdf(sans_fichiers):
    item = file_revue.obtenir(_soumis(sans_fichiers))
    assert item["statut"] == "en_attente" and item["pdf"] is None and item["validateur"] is None


def test_decision_exige_un_validateur(sans_fichiers):
    id_exec = _soumis(sans_fichiers)
    with pytest.raises(ValueError):
        file_revue.decider(id_exec, "valide", "   ")
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"


def test_statut_inconnu_refuse(sans_fichiers):
    id_exec = _soumis(sans_fichiers)
    with pytest.raises(ValueError):
        file_revue.decider(id_exec, "approuve", "DPO")
    assert file_revue.obtenir(id_exec)["statut"] == "en_attente"


def test_rejet_ne_produit_pas_de_pdf(sans_fichiers):
    id_exec = _soumis(sans_fichiers)
    with pytest.raises(ValueError):
        file_revue.decider(id_exec, "rejete", "DPO", pdf="AIPD_abc123.pdf")
    file_revue.decider(id_exec, "rejete", "DPO", "Base légale à revoir")
    item = file_revue.obtenir(id_exec)
    assert item["statut"] == "rejete" and item["pdf"] is None


def test_decision_definitive(sans_fichiers):
    id_exec = _soumis(sans_fichiers)
    file_revue.decider(id_exec, "valide", "DPO", pdf="AIPD_abc123.pdf")
    with pytest.raises(ValueError):
        file_revue.decider(id_exec, "rejete", "autre")