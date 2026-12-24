"""Applique les modifications de l'Agent 1 aux 3 fichiers partagés (schemas/audit.py,
agents/redacteur_aipd.py, reports/pdf_report.py) SANS les remplacer en entier.

Usage (depuis la racine du projet) :  python patch_fichiers_partages.py
Chaque remplacement est vérifié : si un texte attendu est introuvable, le script s'arrête
sans rien écrire. Relancer le script est sans danger (déjà appliqué = ignoré).
"""
import sys
from pathlib import Path

PATCHS = {
"schemas/audit.py": [
('''    Le statut du flux et sa localisation géographique
    sont deux informations indépendantes.
''','''    Le statut du flux et sa localisation géographique
    sont deux informations indépendantes.

    Statuts (aucun ne qualifie juridiquement un transfert international) :
    - statut_transfert = "confirme"      : l'existence du flux est établie ou découle de la
                                           description (ex. « interroge l'API X »).
    - statut_transfert = "a_verifier"    : l'existence ou la localisation du flux est à vérifier.
    - statut_transfert = "non_identifie" : aucun flux établi.
    - hors_ue = True  : destination hors UE établie PAR LA DESCRIPTION pour CE flux.
    - hors_ue = False : destination dans l'UE établie par la description pour CE flux.
    - hors_ue = None  : localisation inconnue (un fournisseur identifié ne la prouve pas ;
                        le pays d'hébergement du système ne localise ni personnes ni prestataires).

    Qualifier un transfert au sens des art. 44 et suivants du RGPD (exportateur soumis au RGPD,
    importateur en pays tiers, communication des données) relève de l'analyse juridique,
    pas de la cartographie.
'''),
('''    @property
    def a_transferts_hors_ue(self) -> bool:
        """Indique si un transfert hors UE est explicitement confirmé."""

        return any(
            f.hors_ue is True and f.statut_transfert == "confirme"
            for f in self.flux
        )''','''    @property
    def a_transferts_hors_ue(self) -> bool:
        """Vrai si au moins un flux confirmé a une destination hors UE établie
        ET que le traitement porte sur des données personnelles (ou n'est pas déclaré
        sans donnée personnelle).

        Indicateur de vigilance : c'est une LOCALISATION établie, pas la qualification
        juridique d'un transfert (art. 44 et suivants), qui reste à faire. Un flux
        sans donnée personnelle ne relève pas du chapitre V du RGPD.
        """

        if self.statut_donnees_personnelles == "non_identifiees":
            return False

        return any(
            f.hors_ue is True and f.statut_transfert == "confirme"
            for f in self.flux
        )'''),
('''    decisions_automatisees: Optional[bool] = None

    grande_echelle: Optional[bool] = None

    personnes_vulnerables: Optional[bool] = None
''','''    # True  : une décision OU une action automatisée est mentionnée (ex. alerte envoyée
    #         automatiquement au-delà d'un seuil). Ce n'est pas une qualification au titre
    #         de l'art. 22 RGPD (effets juridiques ou significatifs, intervention humaine
    #         effective), signalée dans informations_manquantes.
    # False : absence explicitement écrite. None : inconnu ou description contradictoire.
    decisions_automatisees: Optional[bool] = None

    # True : un INDICE de grande échelle est écrit (ex. « plusieurs milliers d'élèves ») ;
    #        le critère G29 (nombre, volume, durée, étendue) reste à qualifier.
    grande_echelle: Optional[bool] = None

    # True : des personnes vulnérables sont citées (mineurs, enfants, personnes âgées…).
    #        Un statut (patient, candidat, salarié) ne suffit pas : None, à qualifier au G29.
    personnes_vulnerables: Optional[bool] = None
'''),
('''    statut_donnees_personnelles: Literal[''','''    # « identifiees » = toutes les données recensées sont confirmées par la description ;
    # ce n'est PAS la confirmation que ces données sont personnelles (voir
    # informations_manquantes). « non_identifiees » = aucune donnée recensée et l'absence
    # de donnée personnelle est déclarée. « a_confirmer » = tout le reste.
    statut_donnees_personnelles: Literal['''),
],
"agents/redacteur_aipd.py": [
('''    transfert = (" Des transferts hors de l'Union européenne ont lieu : ils doivent être encadrés "
                 "(art. 44 RGPD et suivants, clauses contractuelles types ou décision d'adéquation)."''','''    transfert = (" Au moins un flux est localisé hors de l'Union européenne : la qualification du transfert "
                 "et son encadrement doivent être analysés (art. 44 RGPD et suivants, clauses contractuelles "
                 "types ou décision d'adéquation)."'''),
],
"reports/pdf_report.py": [
('''["Transferts hors UE", "Oui" if c.a_transferts_hors_ue else "Non"]''','''["Flux hors UE (transfert à qualifier)", "Oui" if c.a_transferts_hors_ue else "Non"]'''),
],
}

# Fichiers dont le patch est purement cosmétique (libellé) : un échec n'empêche pas le reste.
FACULTATIFS = {"reports/pdf_report.py", "agents/redacteur_aipd.py"}

a_ecrire = {}
for chemin, remplacements in PATCHS.items():
    f = Path(chemin)
    if not f.exists():
        sys.exit(f"Fichier introuvable : {chemin} (lance le script depuis la racine du projet)")
    brut = f.read_bytes().decode("utf-8")
    crlf = "\r\n" in brut
    texte = brut.replace("\r\n", "\n")
    for ancien, nouveau in remplacements:
        if nouveau in texte:
            continue
        if texte.count(ancien) != 1:
            if chemin in FACULTATIFS:
                print(f"IGNORÉ (libellé seulement) : {chemin} : texte attendu introuvable :\n  {ancien[:90]}...")
                break
            sys.exit(f"{chemin} : texte attendu introuvable ({texte.count(ancien)} occurrence) :\n{ancien[:90]}...\n"
                     "Rien n'a été modifié. Envoie-moi ce fichier.")
        texte = texte.replace(ancien, nouveau)
    else:
        a_ecrire[f] = texte.replace("\n", "\r\n") if crlf else texte

for f, texte in a_ecrire.items():
    f.write_bytes(texte.encode("utf-8"))
    print("OK :", f)