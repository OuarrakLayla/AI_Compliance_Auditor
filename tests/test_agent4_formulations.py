"""Agent 4 : le rapport n'affirme ni base légale « retenue », ni respect d'un principe, ni texte interne."""
import pytest

from agents import redacteur_aipd as r4
from schemas.audit import AIPD, SECTIONS_AIPD, SectionAIPD
from tests.test_agent4_regles import _etat

PHRASE_META = ("La cartographie indique qu'un recruteur valide chaque présélection ; la qualification juridique "
               "de l'effectivité de ce contrôle humain au regard de l'art. 22 RGPD est une note ajoutée automatiquement.")
PHRASE_BASE = ("La base légale retenue sur le fondement de l'art. 6 RGPD est l'exécution de mesures "
               "précontractuelles (art. 6.1.b RGPD).")
PHRASE_RESPECT = "Le traitement respecte le principe de minimisation et de limitation des durées de conservation."


def _section2(texte):
    return AIPD(titre="AIPD — T", sections=[SectionAIPD(titre=SECTIONS_AIPD[1], contenu=texte)])


def _contenu2(aipd):
    return next(s.contenu for s in aipd.sections if s.titre == SECTIONS_AIPD[1])


# --- texte interne ---------------------------------------------------------

def test_meta_systeme_retire_sans_laisser_de_fragment():
    texte = r4._retirer_meta_systeme("Phrase utile. " + PHRASE_META + " Autre phrase utile.")
    assert "ajoutée automatiquement" not in texte
    assert "l'art." not in texte.replace("l'art. 6", "")         # pas de « art. » orphelin
    assert texte == "Phrase utile. Autre phrase utile."


@pytest.mark.parametrize("texte", [
    "Le calendrier est ajouté automatiquement.",
    "Une mention a été ajoutée par le code.",
])
def test_meta_systeme_autres_formes(texte):
    assert r4._retirer_meta_systeme("Avant. " + texte + " Après.") == "Avant. Après."


def test_phrase_normale_avec_art_22_conservee():
    texte = "Le recruteur valide chaque présélection (art. 22 RGPD à confirmer). Suite."
    assert r4._retirer_meta_systeme(texte) == texte


# --- base légale -----------------------------------------------------------

def test_base_legale_retenue_devient_proposee():
    texte = r4._base_legale_proposee(PHRASE_BASE)
    assert "retenue" not in texte
    assert "base légale proposée" in texte
    assert r4.PHRASE_BASE_A_CONFIRMER in texte


def test_base_legale_pluriel():
    texte = r4._base_legale_proposee("Les bases légales retenues sont : exécution d'un contrat.")
    assert "bases légales proposées" in texte
    assert "retenues" not in texte


def test_base_legale_non_determinee_inchangee():
    texte = "La base légale du traitement n'est pas déterminée pour cette finalité."
    assert r4._base_legale_proposee(texte) == texte


def test_mention_confirmation_ajoutee_une_seule_fois():
    texte = r4._base_legale_proposee(PHRASE_BASE + " " + PHRASE_BASE)
    assert texte.count(r4.PHRASE_BASE_A_CONFIRMER) == 1


# --- respect d'un principe -------------------------------------------------

@pytest.mark.parametrize("avant, apres", [
    (PHRASE_RESPECT, "Le traitement doit respecter le principe de minimisation"),
    ("Les traitements respectent les exigences de l'art. 5 RGPD.", "doivent respecter"),
    ("Le système respecte les obligations du règlement.", "doit respecter"),
])
def test_respect_non_affirme(avant, apres):
    assert apres in r4._conformite_non_affirmee(avant)


@pytest.mark.parametrize("texte", [
    "Le recruteur respecte un délai de réponse de huit jours.",       # pas de principe ni d'obligation
    "Le traitement doit respecter le principe de minimisation.",      # déjà prudent
    "Il faut respecter la minimisation.",
])
def test_respect_sans_affirmation_inchange(texte):
    assert r4._conformite_non_affirmee(texte) == texte


# --- de bout en bout : finaliser ------------------------------------------

def test_finaliser_nettoie_la_section_2():
    aipd = r4.finaliser(_section2(" ".join([PHRASE_RESPECT, PHRASE_BASE, PHRASE_META])), _etat())
    s2 = _contenu2(aipd)
    assert "retenue" not in s2
    assert "ajoutée automatiquement" not in s2
    assert "doit respecter le principe de minimisation" in s2
    assert "à confirmer par le responsable du traitement" in s2


def test_finaliser_idempotent():
    etat = _etat()
    une = r4.finaliser(_section2(PHRASE_RESPECT + " " + PHRASE_BASE + " " + PHRASE_META), etat)
    deux = r4.finaliser(une, etat)
    assert _contenu2(une) == _contenu2(deux)


def test_finaliser_ne_touche_pas_au_statut_ni_au_verdict():
    aipd = r4.finaliser(AIPD(titre="AIPD — T", sections=[
        SectionAIPD(titre=SECTIONS_AIPD[5], contenu="Conclusion générale du dossier.")]), _etat())
    s6 = next(s.contenu for s in aipd.sections if s.titre == SECTIONS_AIPD[5])
    assert "Verdict AIPD (calculé par le code)" in s6
    assert "Statut de l'analyse à la rédaction : non validée, sous réserve" in s6
