"""Agent 2 — Vérificateur-Base-Légale (partie du binôme).

Version fonctionnelle fournie pour que le pipeline soit complet ; le binôme
peut la remplacer en gardant la même signature : executer(etat) -> {"base_legale": ...}.
Outil utilisé : rechercher() du RAG (art. 6, 9, 44-49 RGPD + fiches CNIL).
"""
import config
from agents import heuristiques as h
from core.llm import appeler_json
from schemas.audit import AnalyseFinalite, EtatAudit, Extrait, VerificationBaseLegale
from schemas.legal_analysis import LegalAnalysis, LegalObligation
from rag.search import formater_extraits, rechercher

SYSTEME = """Tu es le Vérificateur-Base-Légale, juriste spécialisé RGPD.
Pour CHAQUE finalité de la cartographie, choisis la base légale la plus adaptée (art. 6 RGPD),
justifie-la en t'appuyant UNIQUEMENT sur les extraits fournis, cite les articles,
indique si le traitement est conforme et liste les points d'attention.
Si des données sensibles sont traitées, indique l'exception de l'art. 9 applicable (ou null).
Si des flux sont hors UE, indique si les transferts sont encadrés (art. 44 à 49) ou null si inconnu.
Renseigne aussi "analyse_juridique.obligations" : pour chaque obligation, copie EXACTEMENT
le nom du document ("source") et la page d'un extrait fourni ; statut = applicable, à vérifier ou non déterminé.
N'invente jamais d'obligation absente des extraits. Laisse le champ "sources" vide : il est rempli par le code."""


def _mock(etat: EtatAudit) -> VerificationBaseLegale:
    c, d = etat.cartographie, etat.entree.description
    if h.contient(d, "contrat", "client", "abonne"):
        base, art = "contrat", "Art. 6.1.b RGPD"
    elif h.contient(d, "obligation legale", "loi impose"):
        base, art = "obligation_legale", "Art. 6.1.c RGPD"
    elif h.contient(d, "consentement"):
        base, art = "consentement", "Art. 6.1.a et art. 7 RGPD"
    else:
        base, art = "interets_legitimes", "Art. 6.1.f RGPD"
    pts = []
    if c.a_donnees_sensibles:
        pts.append("Données sensibles (art. 9) : une exception doit être justifiée.")
    if c.a_transferts_hors_ue:
        pts.append("Transfert hors UE : vérifier décision d'adéquation ou clauses contractuelles types (art. 44 à 49).")
    if c.decisions_automatisees:
        pts.append("Décision automatisée : garantir une intervention humaine (art. 22).")
    if base == "interets_legitimes":
        pts.append("Réaliser et documenter le test de mise en balance des intérêts.")
    analyses = [AnalyseFinalite(finalite=f, base_legale=base,
                                justification=f"Base retenue au regard de la nature du traitement ({art}).",
                                articles=[art], conforme=not c.a_donnees_sensibles, points_attention=pts)
                for f in c.finalites]
    return VerificationBaseLegale(
        analyses=analyses,
        exception_art9="Consentement explicite (art. 9.2.a) à confirmer" if c.a_donnees_sensibles else None,
        transferts_encadres=None if c.a_transferts_hors_ue else True,
    )


def _obligations_mock(extraits: list[Extrait]) -> LegalAnalysis:
    vus, obl = set(), []
    for e in extraits:
        cle = (e.document, e.page, e.article)
        if cle in vus:
            continue
        vus.add(cle)
        obl.append(LegalObligation(regulation=e.source, reference=e.article, obligation=e.titre or e.article,
                                   justification="Passage récupéré pour cette description ; à confirmer par un juriste.",
                                   source=e.document or e.source, page=e.page or 0, status="à vérifier"))
    return LegalAnalysis(obligations=obl[:8],
                         general_observations=["Analyse automatique (mode simulé) : à valider."])


def ancrer(analyse: LegalAnalysis | None, extraits: list[Extrait]) -> LegalAnalysis:
    """Contrôle CODE : chaque obligation doit citer un document+page réellement récupérés,
    sinon elle est rétrogradée en « non déterminé » (pas de source inventée)."""
    analyse = analyse or LegalAnalysis(obligations=[])
    permis = {(e.document or e.source, e.page or 0) for e in extraits}
    for o in analyse.obligations:
        if (o.source, o.page) not in permis:
            o.status = "non déterminé"
            analyse.general_observations.append(
                f"Source non vérifiable pour « {o.reference} » ({o.source}, p. {o.page}) : obligation à confirmer.")
    return analyse


REQUETES = ["base légale licéité traitement consentement contrat intérêt légitime",
            "information des personnes droits d'accès effacement opposition",
            "sécurité du traitement sous-traitant registre des activités"]


def executer(etat: EtatAudit) -> dict:
    c = etat.cartographie
    extraits = [x for q in REQUETES for x in rechercher(q, k=2)]
    if c.a_donnees_sensibles:
        extraits += rechercher("catégories particulières données sensibles exceptions", k=1)
    if c.a_transferts_hors_ue:
        extraits += rechercher("transfert hors union européenne adéquation clauses contractuelles", k=1)
    utilisateur = (f"Description : {etat.entree.description}\n\nCartographie :\n{c.model_dump_json(indent=1)}"
                   f"\n\nExtraits réglementaires :\n{formater_extraits(extraits)}")
    res = appeler_json(systeme=SYSTEME, utilisateur=utilisateur, schema=VerificationBaseLegale,
                       modele=config.MODELE_GRAND, mock=lambda: _mock(etat),
                       etape="agent2_base_legale", id_execution=etat.id_execution)
    if res.analyse_juridique is None or not res.analyse_juridique.obligations:
        res.analyse_juridique = _obligations_mock(extraits)
    res.analyse_juridique = ancrer(res.analyse_juridique, extraits)
    res.sources = extraits   # traçabilité des sources : remplie par le code
    return {"base_legale": res}
