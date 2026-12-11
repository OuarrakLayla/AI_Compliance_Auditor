"""Branche agents/preuves.py dans agents/cartographe.py (sauvegarde en .bak)."""
from pathlib import Path

fichier = Path("agents/cartographe.py")
source = fichier.read_text(encoding="utf-8")

if "exiger_preuves" in source:
    raise SystemExit("Déjà appliqué : rien à faire.")

IMPORT = "from core.llm import appeler_json\n"
FIN = "    return Cartographie.model_validate(\n        cartographie.model_dump()\n    )"

if source.count(IMPORT) != 1 or source.count(FIN) != 1:
    raise SystemExit("cartographe.py est différent de la version attendue : rien n'a été modifié.")

APPEL = """    if description is not None:
        cartographie = exiger_preuves(
            cartographie, description,
            decisions=_detecter_decisions(texte),
            echelle=_detecter_grande_echelle(texte),
            vulnerables=_detecter_personnes_vulnerables(texte),
            supervision_citee=_detecter_supervision(texte).presente == "oui",
        )

"""

fichier.with_name("cartographe.py.bak").write_text(source, encoding="utf-8")
source = source.replace(IMPORT, IMPORT + "from agents.preuves import exiger_preuves\n")
fichier.write_text(source.replace(FIN, APPEL + FIN), encoding="utf-8")
print("OK : agents/cartographe.py mis à jour.")