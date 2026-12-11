"""Tests déterministes des règles de finalisation de l'Agent 4 (sans LLM)."""
from agents import evaluateur_risque as ev3
from agents import redacteur_aipd as r4
from schemas.audit import (AIPD, SECTIONS_AIPD, AnalyseFinalite, Cartographie, CriteresG29,
                           DescriptionSysteme, EtatAudit, PropositionRisque, RisqueCNIL,
                           SectionAIPD, VerificationBaseLegale)

TYPES = ("acces_illegitime", "modification_non_desiree", "disparition_donnees")


def _etat(base_legale=None, notation=1):
    crit = CriteresG29(**{k: (notation if k == "evaluation_notation" else 0) for k in CriteresG29.model_fields})
    risques = [RisqueCNIL(type=t, sources_risque=["s"], impacts=["i"], gravite=3, vraisemblance=3, mesures=["m"])
               for t in TYPES]
    prop = PropositionRisque(domaine_annexe_iii="emploi", pratique_interdite=False,
                             interaction_directe_humains=False, genere_contenu_synthetique=False,
                             justification_ai_act="j", criteres_g29=crit, risques=risques)
    etat = EtatAudit(entree=DescriptionSysteme(nom="T", description="Description suffisamment longue pour valider."),
                     cartographie=Cartographie(finalites=["f"]),
                     base_legale=VerificationBaseLegale(
                         analyses=[AnalyseFinalite(finalite="Tri", base_legale=base_legale, justification="j")]))
    return etat.model_copy(update={"evaluation": ev3.appliquer_regles(prop, etat)})


def _aipd():
    return AIPD(titre="AIPD — T", sections=[
        SectionAIPD(titre=SECTIONS_AIPD[1], contenu=(
            "La base légale est discutable. Le système classe des personnes, ce qui écarte le caractère "
            "exclusivement automatisé de la décision. Autre phrase utile pour le dossier.")),
        SectionAIPD(titre=SECTIONS_AIPD[5], contenu=(
            "Conclusion générale du dossier. Le dossier est jugé prêt pour validation par le responsable. "
            "Fin du texte.")),
    ])


def test_risques_residuels_non_evalues():
    texte = r4.risques_residuels_texte(_etat())
    assert "non évalué" in texte
    assert "limité" not in texte
    assert "art. 36 RGPD" in texte          # risque initial global élevé


def test_base_legale_absente_est_un_point_a_traiter():
    assert any("base légale" in p for p in r4.points_a_traiter(_etat(base_legale=None)))


def test_finaliser_remplace_statut_et_conclusion_art22():
    aipd = r4.finaliser(_aipd(), _etat())
    s2, s6 = aipd.sections[0].contenu, aipd.sections[1].contenu
    assert "écarte le caractère" not in s2
    assert "Point à confirmer (art. 22 RGPD)" in s2
    assert "jugé prêt" not in s6
    assert "Statut du dossier : validation sous réserve" in s6
    assert "non évalué" in aipd.risques_residuels


def test_finaliser_sans_reserve_dossier_pret():
    etat = _etat(base_legale="contrat", notation=0)
    aipd = r4.finaliser(_aipd(), etat)
    assert "prêt pour validation par le responsable du traitement après avis du DPO" in aipd.sections[1].contenu


def test_finaliser_est_idempotent():
    etat = _etat()
    une = r4.finaliser(_aipd(), etat)
    contenus = [s.contenu for s in une.sections]
    deux = r4.finaliser(une, etat)
    assert [s.contenu for s in deux.sections] == contenus