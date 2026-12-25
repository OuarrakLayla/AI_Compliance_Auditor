"""Garde-fous de l'Agent 1 : le code n'accepte une affirmation forte du LLM
que si la description contient un indice. Sinon la valeur redevient inconnue.
"""
import re

from agents import heuristiques as h

# « fournisseur américain » dit qui est le fournisseur, pas où vont les données
_NATIONALITES = re.compile(r"\b(americain|chinois|britannique|indien|canadien)(e?s?)\b")
_HORS_UE = re.compile(r"hors (?:de )?(?:l'|l )?(?:ue\b|union)")

_ROLE = (r"(?:recruteur|medecin|operateur|humain|responsable|agent|conseiller|enseignant|"
         r"juriste|dpo|expert|analyste|moderateur|employe|gestionnaire|banquier|charge)(?:e|s|es)?")
_ACTE = r"(?:valid|verifi|examin|control|approuv|supervis|relis|relit|corrig|confirm)\w*"
_SUPERVISION = (
    re.compile(rf"\b{_ROLE}\b[^.;\n]{{0,40}}?\b{_ACTE}"),
    re.compile(rf"\b{_ACTE} par (?:un|une|le|la|les|des|l')\s*{_ROLE}\b"),
)

_ABSENCE_SUPERVISION = re.compile(
    r"\b(?:sans|aucune?|pas de|pas d')\s*(?:dispositif de )?"
    r"(?:supervision|controle|intervention|validation|verification|revue)"
    r"|\bsans (?:qu'un |qu'aucun |aucun )humain"
    r"|\b(?:supervision|controle|validation|intervention)(?: humain\w*)? (?:est |reste )?(?:absente?|inexistante?)"
    r"|\babsence de (?:supervision|controle|validation|intervention)"
    r"|\baucune? \w+ ne (?:valid|verifi|control|supervis|relis)\w*"
    r"|\bne (?:valid|verifi|control|supervis|relis)\w* (?:pas|jamais|aucun)")

_PAS_DES_ACTEURS = ("chatbot", "application", "systeme", "logiciel")

# Ordre de grandeur relevé sans mention explicite de grande échelle (partagé avec l'Agent 3)
INFO_INDICE_ECHELLE = (
    "Grande échelle : indice relevé ; critère G29 (nombre de personnes, volume, durée, "
    "étendue géographique) à qualifier"
)


def _preuve_hors_ue(texte: str) -> bool:
    t = _NATIONALITES.sub("", h.norm(texte).replace("’", "'"))
    return bool(h.pays_hors_ue(t)) or bool(_HORS_UE.search(t))


def _preuve_supervision(texte: str) -> bool:
    t = h.norm(texte).replace("’", "'")
    return any(motif.search(t) for motif in _SUPERVISION)


def exiger_preuves(cartographie, description, *, decisions, echelle, vulnerables,
                   supervision_citee, vulnerables_explicites=False):
    """decisions, echelle, vulnerables : résultats des détecteurs (True/False/None)."""
    texte = "\n".join(str(e) for e in (description.pays_hebergement, description.description) if e)
    manquantes = list(cartographie.informations_manquantes)
    maj = {}

    # 1. Transfert hors UE : il faut une localisation, pas seulement un fournisseur
    if not _preuve_hors_ue(texte):
        flux = []
        for f in cartographie.flux:
            if f.hors_ue is True:
                f = f.model_copy(update={"hors_ue": None, "destination_pays": "Non précisée",
                                         "statut_transfert": "a_verifier"})
                manquantes.append(f"Localisation du destinataire « {f.destination} »")
            flux.append(f)
        maj["flux"] = flux

    # 2. Supervision « oui » : il faut une action humaine décrite
    sup = cartographie.supervision_humaine
    if sup.presente == "oui" and not (supervision_citee or _preuve_supervision(texte)):
        maj["supervision_humaine"] = sup.model_copy(
            update={"presente": "inconnu", "description": "Non précisée"})
        manquantes.append("Modalités de supervision humaine")

    # « non » : l'absence de contrôle humain doit être écrite
    if sup.presente == "non" and not _ABSENCE_SUPERVISION.search(h.norm(texte).replace("’", "'")):
        maj["supervision_humaine"] = sup.model_copy(
            update={"presente": "inconnu", "description": "Non précisée"})
        manquantes.append("Modalités de supervision humaine")

    # 3. « True » ou « False » : seulement si la description l'étaye (indice écrit)
    for champ, detecte in (("decisions_automatisees", decisions),
                           ("grande_echelle", echelle),
                           ("personnes_vulnerables", vulnerables)):
        valeur = getattr(cartographie, champ)
        if (valeur is False and detecte is not False) or (valeur is True and detecte is not True):
            maj[champ] = None
        # Preuve explicite écrite mais non reprise par le LLM : le code la rétablit.
        # La grande échelle n'est jamais complétée ainsi.
        elif valeur is None and detecte is True and (
                champ == "decisions_automatisees"
                or (champ == "personnes_vulnerables" and vulnerables_explicites)):
            maj[champ] = True

    # 4. Un logiciel n'est pas un acteur
    maj["acteurs"] = [a for a in cartographie.acteurs
                      if not h.norm(a.nom).startswith(_PAS_DES_ACTEURS)]
    maj["informations_manquantes"] = list(dict.fromkeys(manquantes))
    return cartographie.model_copy(update=maj)