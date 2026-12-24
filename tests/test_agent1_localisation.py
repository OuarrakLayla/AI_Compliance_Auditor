"""Agent 1 : une localisation UE (hors_ue=False) doit être étayée par la description."""
import os

os.environ["LLM_MODE"] = "mock"

import config  # noqa: E402

config.LLM_MODE = "mock"

from agents import cartographe as c  # noqa: E402
from schemas.audit import Cartographie, DescriptionSysteme, DonneeTraitee, INCONNU  # noqa: E402


def desc(texte, pays="Non précisé", org="Non précisée"):
    return DescriptionSysteme(nom="Systeme", description=texte, pays_hebergement=pays, organisation=org)


def _flux(dest, pays, hors_ue=False):
    from schemas.audit import Flux
    return Flux(origine="Plateforme", destination=dest, hors_ue=hors_ue, destination_pays=pays,
                statut_transfert="confirme")


TEXTE_ECOLE = ("La plateforme envoie automatiquement une alerte aux parents au-delà d'un seuil. "
               "Les données sont stockées dans une base en France pendant trois ans.")


def test_garde_fou_ue_non_etayee_repasse_a_inconnu():
    """Le pays de stockage (France) ne localise pas les parents : hors_ue=False devient None."""
    carto = Cartographie(finalites=["f"], flux=[_flux("Parents", "France")])
    f = c._garde_fous(carto, desc(TEXTE_ECOLE)).flux[0]
    assert f.hors_ue is None and f.destination_pays == INCONNU
    assert f.statut_transfert == "confirme"          # le statut du flux n'est pas modifié


def test_garde_fou_ue_etayee_dans_la_meme_phrase_est_conservee():
    carto = Cartographie(finalites=["f"], flux=[_flux("Base de données", "France")])
    texte = "Les données sont stockées dans une base de données en France pendant trois ans."
    assert c._garde_fous(carto, desc(texte)).flux[0].hors_ue is False


def test_garde_fou_ue_conservee_pour_un_composant_du_systeme_si_hebergement_declare():
    carto = Cartographie(finalites=["f"], composants_ia=["Assistant"], flux=[_flux("Assistant", "France")])
    res = c._garde_fous(carto, desc("Assistant d'aide au diagnostic validé par les médecins.", pays="France"))
    assert res.flux[0].hors_ue is False


def test_garde_fou_hebergement_declare_ne_localise_pas_les_personnes():
    """Le pays d'hébergement du système ne dit pas où se trouvent les médecins."""
    carto = Cartographie(finalites=["f"], composants_ia=["Assistant"], flux=[_flux("Médecins", "France")])
    res = c._garde_fous(carto, desc("Assistant d'aide au diagnostic validé par les médecins.", pays="France"))
    assert res.flux[0].hors_ue is None and res.flux[0].destination_pays == INCONNU


def test_garde_fou_ne_touche_pas_hors_ue_none():
    """Une localisation inconnue le reste (le cas hors_ue=True relève de agents/preuves.py)."""
    carto = Cartographie(finalites=["f"], flux=[_flux("API", INCONNU, None)])
    assert c._garde_fous(carto, desc(TEXTE_ECOLE)).flux[0].hors_ue is None


def _photo():
    return DonneeTraitee(nom="Photo", categorie="biometrique", personnes_concernees="candidats", source="CV",
                         justification="Photo jointe au CV.", statut_identification="confirmee")


def test_photo_sans_identification_unique_n_est_pas_biometrique():
    carto = Cartographie(finalites=["f"], donnees=[_photo()])
    d = c._garde_fous(carto, desc("Tri des CV. Le CV du candidat contient une photo.")).donnees[0]
    assert d.categorie == "identification" and not d.sensible
    assert "Reclassée" in d.justification and d.justification.startswith("Photo jointe au CV.")


def test_biometrie_etayee_est_conservee():
    carto = Cartographie(finalites=["f"], donnees=[_photo()])
    d = c._garde_fous(carto, desc("Contrôle d'accès par reconnaissance faciale des salariés.")).donnees[0]
    assert d.categorie == "biometrique" and d.sensible