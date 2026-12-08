"""Interface Flask.

    /                      formulaire + historique des audits
    POST /auditer          lance le graphe LangGraph, met l'audit en file de revue
    /audit/<id>            résultats de chaque agent + décision humaine
    POST /audit/<id>/decision   valider (=> PDF) ou rejeter
    /audit/<id>/pdf        téléchargement du rapport

Lancement :  python -m interface.app   puis http://127.0.0.1:5000
"""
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


@app.get("/")
def index():
    exemple = (config.RACINE / "cas" / "auto_evaluation.json").read_text(encoding="utf-8")
    return render_template("index.html", audits=file_revue.lister(), mode=config.LLM_MODE, exemple=exemple)


@app.post("/auditer")
def lancer_audit():
    try:
        entree = DescriptionSysteme(nom=request.form.get("nom", "").strip(),
                                    organisation=request.form.get("organisation", "").strip() or "Non précisée",
                                    pays_hebergement=request.form.get("pays", "").strip() or "Non précisé",
                                    description=request.form.get("description", "").strip())
    except ValidationError:
        flash("Champs invalides : le nom est obligatoire et la description doit faire au moins 20 caractères.")
        return redirect(url_for("index"))
    etat = auditer(entree)
    if etat.erreur:
        flash(f"L'audit s'est arrêté : {etat.erreur}")
        return redirect(url_for("index"))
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
