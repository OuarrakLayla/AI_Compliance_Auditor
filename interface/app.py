"""Interface Flask.

    /                      accueil : présentation, compteurs, derniers audits
    /assistant             assistant : exemples, saisie, résultat et trace des agents sur une seule page
    /nouveau               formulaire de description du système d'IA
    /audits                historique avec filtre par statut et recherche
    POST /auditer          lance le graphe LangGraph, met l'audit en file de revue
    /audit/<id>            résultats de chaque agent + décision humaine
    POST /audit/<id>/decision   valider (=> PDF) ou rejeter
    /audit/<id>/pdf        téléchargement du rapport (403 si l'audit n'est pas validé)

Lancement :  python -m interface.app   puis http://127.0.0.1:5000
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flask import Flask, abort, flash, redirect, render_template, request, send_file, url_for  # noqa: E402
from pydantic import ValidationError  # noqa: E402

import config  # noqa: E402
from schemas.audit import DescriptionSysteme  # noqa: E402
from core.tracing import lire_traces  # noqa: E402
from orchestration.graph import auditer  # noqa: E402
from reports import file_revue  # noqa: E402
from reports.pdf_report import generer_pdf  # noqa: E402

app = Flask(__name__)
app.secret_key = "projet50-dev"   # à changer en production

STATUTS = ("en_attente", "valide", "rejete")

# Précisions facultatives du formulaire : elles sont ajoutées au texte de la description
# (le schéma DescriptionSysteme ne change pas).
CHAMPS_COMPLEMENTAIRES = (
    ("donnees", "Données traitées"),
    ("conservation", "Durée de conservation"),
    ("supervision", "Supervision humaine"),
    ("transferts", "Partage et transferts de données"),
)


def _cas_reference() -> list[dict]:
    """Cas de référence de l'évaluation, proposés comme exemples dans le formulaire."""
    chemin = config.RACINE / "evaluation" / "cas_test.json"
    try:
        return json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _description_complete(form) -> str:
    """Description saisie + précisions facultatives (seulement celles qui sont renseignées)."""
    base = form.get("description", "").strip()
    precisions = [f"{libelle} : {form.get(cle, '').strip()}"
                  for cle, libelle in CHAMPS_COMPLEMENTAIRES if form.get(cle, "").strip()]
    if precisions:
        base += "\n\nInformations complémentaires fournies par l'utilisateur : " + " ; ".join(precisions) + "."
    return base


def _construire_entree(form) -> DescriptionSysteme:
    """Valide le formulaire ; lève ValueError (message prêt à afficher) si les champs sont invalides."""
    msg = "Champs invalides : le nom est obligatoire et la description doit faire au moins 20 caractères."
    # La description saisie doit suffire à elle seule : les précisions facultatives ne comptent pas.
    if len(form.get("description", "").strip()) < 20:
        raise ValueError(msg)
    try:
        return DescriptionSysteme(nom=form.get("nom", "").strip(),
                                  organisation=form.get("organisation", "").strip() or "Non précisée",
                                  pays_hebergement=form.get("pays", "").strip() or "Non précisé",
                                  description=_description_complete(form))
    except ValidationError:
        raise ValueError(msg)


NOMS_ETAPES = {
    "agent1": "Agent 1 — Cartographe-Flux",
    "agent2": "Agent 2 — Vérificateur-Base-Légale",
    "agent3": "Agent 3 — Évaluateur-Risque",
    "agent4": "Agent 4 — Rédacteur-AIPD",
    "critique": "Critique déterministe",
}


def _titre_etape(etape: str) -> str:
    base = etape.split("_")[0]
    titre = NOMS_ETAPES.get(base, etape)
    if etape[-2:-1] == "v" and etape[-1].isdigit():
        titre += f" (version {etape[-1]})"
    return titre


def _resume_etape(etape: str, t: dict, etat) -> str:
    """Résumé d'une étape, tiré des données réellement produites (jamais inventé)."""
    sortie = t.get("sortie") if isinstance(t.get("sortie"), dict) else {}
    if t.get("statut") != "ok":
        return f"erreur : {str(t.get('sortie'))[:120]}"
    if etape.startswith("agent2"):
        return f"{len(sortie.get('analyses', []))} finalité(s) analysée(s), {len(sortie.get('sources', []))} source(s) citée(s)"
    if etape.startswith("agent3") and etat.evaluation:
        return f"niveau AI Act : {etat.evaluation.niveau_ai_act.replace('_', ' ')}"
    if etape.startswith("agent4"):
        return f"{len(sortie.get('sections', []))} section(s) rédigée(s)"
    if etape.startswith("critique"):
        n = len(sortie.get("erreurs_deterministes", []))
        return "aucune erreur détectée" if n == 0 else f"{n} erreur(s) détectée(s)"
    return "terminé"


def _etapes(etat, traces: list[dict]) -> list[dict]:
    """Étapes de l'audit pour le panneau de trace, à partir des traces réellement enregistrées."""
    etapes = []
    if etat.cartographie and not any(t["etape"].startswith("agent1") for t in traces):
        etapes.append({"titre": NOMS_ETAPES["agent1"], "resume": f"{len(etat.cartographie.donnees)} donnée(s), "
                       f"{len(etat.cartographie.flux)} flux identifié(s)", "duree": None, "tokens": None,
                       "statut": "ok", "detail": ""})
    for t in traces:
        detail = json.dumps(t.get("sortie"), ensure_ascii=False, indent=2, default=str)
        etapes.append({"titre": _titre_etape(t["etape"]), "resume": _resume_etape(t["etape"], t, etat),
                       "duree": t.get("duree_s"), "tokens": t.get("tokens", 0), "statut": t.get("statut", "ok"),
                       "detail": detail[:1800] + ("\n…" if len(detail) > 1800 else "")})
    for i, e in enumerate(etapes, 1):
        e["n"] = i
    return etapes


@app.get("/assistant")
def assistant():
    exemples = [{"nom": c["entree"]["nom"], "description": c["entree"]["description"],
                 "organisation": c["entree"].get("organisation", ""), "pays": c["entree"].get("pays_hebergement", "")}
                for c in _cas_reference()]
    return render_template("assistant.html", mode=config.LLM_MODE, exemples=exemples,
                           nb_audits=len(file_revue.lister()))


@app.post("/assistant/auditer")
def assistant_auditer():
    """Lance l'audit (synchrone) et renvoie les deux panneaux de résultat en HTML. Aucune progression simulée."""
    try:
        entree = _construire_entree(request.form)
    except ValueError as e:
        return {"erreur": str(e)}, 400
    etat = auditer(entree)
    if etat.erreur:
        return {"erreur": f"L'audit s'est arrêté : {etat.erreur}"}, 500
    id_exec = file_revue.soumettre(etat)
    traces = lire_traces(id_exec)
    contexte = dict(etat=etat, ev=etat.evaluation, id_exec=id_exec,
                    etapes=_etapes(etat, traces), duree_totale=round(sum(t.get("duree_s", 0) for t in traces), 2),
                    tokens=sum(t.get("tokens", 0) for t in traces))
    return {"id": id_exec, "centre": render_template("assistant_centre.html", **contexte),
            "droite": render_template("assistant_trace.html", **contexte)}


@app.get("/")
def index():
    audits = file_revue.lister()
    stats = {"total": len(audits)}
    for s in STATUTS:
        stats[s] = sum(1 for _, a in audits if a["statut"] == s)
    return render_template("index.html", derniers=audits[:5], stats=stats, mode=config.LLM_MODE)


@app.get("/nouveau")
def nouveau():
    return render_template("nouveau.html", mode=config.LLM_MODE, cas=_cas_reference())


@app.get("/audits")
def historique():
    statut = request.args.get("statut", "").strip()
    q = request.args.get("q", "").strip().lower()
    tous = file_revue.lister()
    liste = [(i, a) for i, a in tous
             if (not statut or a["statut"] == statut)
             and (not q or q in a["etat"]["entree"]["nom"].lower() or q in i.lower())]
    return render_template("historique.html", liste=liste, total=len(tous),
                           statut=statut if statut in STATUTS else "", q=request.args.get("q", "").strip())


@app.post("/auditer")
def lancer_audit():
    try:
        entree = _construire_entree(request.form)
    except ValueError as e:
        flash(str(e))
        return redirect(url_for("nouveau"))
    etat = auditer(entree)
    if etat.erreur:
        flash(f"L'audit s'est arrêté : {etat.erreur}")
        return redirect(url_for("nouveau"))
    return redirect(url_for("voir_audit", id_exec=file_revue.soumettre(etat)))


@app.get("/audit/<id_exec>")
def voir_audit(id_exec):
    item = file_revue.obtenir(id_exec) or abort(404)
    etat = file_revue.etat_de(id_exec)
    traces = lire_traces(id_exec)
    return render_template("audit.html", item=item, etat=etat, id_exec=id_exec,
                           nb_traces=len(traces), tokens=sum(t.get("tokens", 0) for t in traces))


@app.post("/audit/<id_exec>/decision")
def decision(id_exec):
    etat = file_revue.etat_de(id_exec) or abort(404)
    validateur = request.form.get("validateur", "").strip()
    if not validateur:
        flash("Indiquez le nom du validateur.")
        return redirect(url_for("voir_audit", id_exec=id_exec))
    commentaire = request.form.get("commentaire", "").strip()
    try:
        if request.form.get("action") == "valider":
            pdf = generer_pdf(etat, validateur, commentaire)
            file_revue.decider(id_exec, "valide", validateur, commentaire, pdf.name)
            flash("Audit validé : le rapport PDF est disponible.")
        else:
            file_revue.decider(id_exec, "rejete", validateur, commentaire)
            flash("Audit rejeté.")
    except ValueError as e:
        flash(str(e))
    return redirect(url_for("voir_audit", id_exec=id_exec))


@app.get("/audit/<id_exec>/pdf")
def telecharger_pdf(id_exec):
    item = file_revue.obtenir(id_exec) or abort(404)
    if item["statut"] != "valide" or not item["pdf"]:
        abort(403)   # pas de PDF sans validation humaine
    return send_file(config.DOSSIER_RAPPORTS / item["pdf"], as_attachment=True)


if __name__ == "__main__":
    app.run(debug=True)