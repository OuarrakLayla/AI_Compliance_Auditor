"""Appels LLM avec sortie structurée validée par Pydantic.

Fournisseurs pris en charge :
- Gemini : SDK google-genai
- Groq : SDK groq
- Mock : fonctionnement simulé pour les tests hors ligne

Erreurs temporaires (429, 500, 502, 503, 504, réseau) : 3 essais par modèle
(attentes de 3 puis 8 s), puis passage au modèle suivant de
config.MODELE_SECOURS (liste séparée par des virgules).
Quota JOURNALIER épuisé (429 « per day ») : inutile de réessayer, passage
immédiat au modèle suivant.
"""
from __future__ import annotations

import json
import time
from typing import Callable, TypeVar

from pydantic import BaseModel, ValidationError

import config
from core.tracing import Chrono, tracer

T = TypeVar("T", bound=BaseModel)

ATTENTES = (3, 8)
CODES_TEMPORAIRES = {429, 500, 502, 503, 504}
ERREURS_RESEAU = {
    "ConnectError", "ConnectTimeout", "ReadError", "ReadTimeout",
    "WriteTimeout", "PoolTimeout", "RemoteProtocolError",
    "APIConnectionError", "APITimeoutError",
}

_groq_client = None
_gemini_client = None


def _groq():
    global _groq_client

    if _groq_client is None:
        if config.LLM_PROVIDER != "groq":
            raise ValueError("Le fournisseur configuré n'est pas Groq.")

        from groq import Groq
        _groq_client = Groq(api_key=config.LLM_API_KEY)

    return _groq_client


def _gemini():
    global _gemini_client

    if _gemini_client is None:
        if config.LLM_PROVIDER != "gemini":
            raise ValueError("Le fournisseur configuré n'est pas Gemini.")

        from google import genai
        _gemini_client = genai.Client(api_key=config.LLM_API_KEY)

    return _gemini_client


def _tokens_gemini(response):
    usage = getattr(response, "usage_metadata", None)
    return getattr(usage, "total_token_count", 0) or 0


def _est_temporaire(erreur: Exception) -> bool:
    # google-genai expose .code, groq expose .status_code
    code = getattr(erreur, "code", None) or getattr(erreur, "status_code", None)
    if code in CODES_TEMPORAIRES:
        return True
    if isinstance(erreur, (ConnectionError, TimeoutError)):
        return True
    return type(erreur).__name__ in ERREURS_RESEAU


def _quota_journalier_epuise(erreur: Exception) -> bool:
    """True si le message indique une limite PAR JOUR (réessayer ne sert à rien)."""
    texte = str(erreur).lower().replace(" ", "")
    return "perday" in texte


def _compatible_response_schema(noeud) -> bool:
    """False si le schéma contient une construction refusée par response_schema
    (enum non textuel comme Literal[0, 1], ou dictionnaire libre)."""
    if isinstance(noeud, dict):
        valeurs = noeud.get("enum", [])
        if "const" in noeud:
            valeurs = [*valeurs, noeud["const"]]
        if any(not isinstance(v, str) for v in valeurs if v is not None):
            return False
        if noeud.get("additionalProperties") not in (None, False):
            return False
        return all(_compatible_response_schema(v) for v in noeud.values())
    if isinstance(noeud, list):
        return all(_compatible_response_schema(v) for v in noeud)
    return True


def _avec_reessais(requete: Callable, modele: str, etape: str, id_execution: str):
    """Exécute requete(modele). Renvoie (réponse, modèle réellement utilisé)."""
    modeles = [modele]
    for nom in config.MODELE_SECOURS.split(","):
        if nom.strip() and nom.strip() not in modeles:
            modeles.append(nom.strip())

    essais = len(ATTENTES) + 1
    erreurs = {}

    for rang, m in enumerate(modeles):
        if rang:
            print(f"[{etape}] bascule sur le modèle de secours {m}", flush=True)

        for essai in range(essais):
            try:
                return requete(m), m
            except Exception as e:
                tracer(
                    id_execution, etape, m,
                    {"essai": essai + 1},
                    str(e)[:500], 0, 0, "erreur_api"
                )
                erreurs[m] = str(e)[:150]

                if not _est_temporaire(e):
                    # Erreur sur le modèle principal : à corriger, on arrête.
                    if rang == 0:
                        raise
                    # Secours inconnu ou refusé : on passe au suivant.
                    print(f"[{etape}] {m} inutilisable : {erreurs[m]}", flush=True)
                    break

                if _quota_journalier_epuise(e):
                    # Quota du jour atteint : inutile de réessayer ce modèle.
                    print(f"[{etape}] {m} : quota journalier épuisé, "
                          f"passage direct au modèle suivant", flush=True)
                    break

                if essai < len(ATTENTES):
                    print(
                        f"[{etape}] {m} indisponible, nouvel essai "
                        f"dans {ATTENTES[essai]} s ({essai + 2}/{essais})",
                        flush=True,
                    )
                    time.sleep(ATTENTES[essai])

    raise RuntimeError(
        f"[{etape}] aucun modèle disponible : {erreurs}"
    )


def appeler_json(
    *,
    systeme: str,
    utilisateur: str,
    schema: type[T],
    modele: str,
    mock: Callable[[], T],
    etape: str,
    id_execution: str = "",
    temperature: float = 0.0,
) -> T:
    """Renvoie une instance validée de schema, ou lève une erreur."""

    if config.LLM_MODE == "mock":
        with Chrono() as c:
            resultat = mock()

        tracer(
            id_execution, etape, "mock",
            {"utilisateur": utilisateur[:500]},
            resultat, 0, c.duree
        )
        return resultat

    # Mode Groq
    if config.LLM_PROVIDER == "groq":
        consigne_schema = (
            "\n\nRéponds UNIQUEMENT par un objet JSON conforme "
            "à ce JSON Schema :\n"
            + json.dumps(schema.model_json_schema(), ensure_ascii=False)
        )

        messages = [
            {"role": "system", "content": systeme + consigne_schema},
            {"role": "user", "content": utilisateur},
        ]

        derniere_erreur = ""

        for tentative in range(config.MAX_REESSAIS_JSON + 1):
            with Chrono() as c:
                rep, utilise = _avec_reessais(
                    lambda m: _groq().chat.completions.create(
                        model=m,
                        messages=messages,
                        temperature=temperature,
                        response_format={"type": "json_object"},
                    ),
                    modele, etape, id_execution,
                )

            brut = rep.choices[0].message.content or ""
            tokens = getattr(rep.usage, "total_tokens", 0) or 0

            try:
                objet = schema.model_validate_json(brut)

                tracer(
                    id_execution, etape, utilise,
                    {"utilisateur": utilisateur[:2000]},
                    objet, tokens, c.duree
                )
                return objet

            except ValidationError as e:
                derniere_erreur = str(e)

                tracer(
                    id_execution, etape, utilise,
                    {"tentative": tentative},
                    brut, tokens, c.duree, "json_invalide"
                )

                messages += [
                    {"role": "assistant", "content": brut},
                    {
                        "role": "user",
                        "content": (
                            f"Ton JSON est invalide :\n{derniere_erreur}\n"
                            "Corrige-le et retourne uniquement le JSON."
                        ),
                    },
                ]

        raise RuntimeError(
            f"[{etape}] sortie Groq invalide après réessais : "
            f"{derniere_erreur[:300]}"
        )

    # Mode Gemini
    if config.LLM_PROVIDER == "gemini":
        from google.genai import types

        derniere_erreur = ""
        historique = ""

        # Le schéma est toujours donné dans le prompt et validé par Pydantic.
        options = {
            "temperature": temperature,
            "response_mime_type": "application/json",
        }
        if _compatible_response_schema(schema.model_json_schema()):
            options["response_schema"] = schema

        for tentative in range(config.MAX_REESSAIS_JSON + 1):
            prompt = (
                systeme
                + "\n\nRéponds uniquement avec un objet JSON valide "
                "conforme à ce schéma :\n"
                + json.dumps(schema.model_json_schema(), ensure_ascii=False)
                + "\n\nDemande :\n"
                + utilisateur
                + historique
            )

            with Chrono() as c:
                rep, utilise = _avec_reessais(
                    lambda m: _gemini().models.generate_content(
                        model=m,
                        contents=prompt,
                        config=types.GenerateContentConfig(**options),
                    ),
                    modele, etape, id_execution,
                )

            brut = rep.text or ""
            tokens = _tokens_gemini(rep)

            try:
                if not brut.strip():
                    raise ValueError("Gemini a retourné une réponse vide.")

                objet = schema.model_validate_json(brut)

                tracer(
                    id_execution, etape, utilise,
                    {"utilisateur": utilisateur[:2000]},
                    objet, tokens, c.duree
                )
                return objet

            # ValueError couvre ValidationError et la réponse vide
            except ValueError as e:
                derniere_erreur = str(e)

                tracer(
                    id_execution, etape, utilise,
                    {"tentative": tentative},
                    brut, tokens, c.duree, "json_invalide"
                )

                historique = (
                    "\n\nTa réponse précédente était invalide :\n"
                    + derniere_erreur
                    + "\nCorrige le JSON et retourne uniquement l'objet JSON."
                )

        raise RuntimeError(
            f"[{etape}] sortie Gemini invalide après réessais : "
            f"{derniere_erreur[:300]}"
        )

    raise ValueError(
        f"Fournisseur LLM non pris en charge : {config.LLM_PROVIDER!r}"
    )


def appeler_texte(
    *,
    systeme: str,
    utilisateur: str,
    modele: str,
    mock: Callable[[], str],
    etape: str,
    id_execution: str = "",
) -> str:

    if config.LLM_MODE == "mock":
        sortie = mock()
        tracer(id_execution, etape, "mock", utilisateur[:500], sortie)
        return sortie

    if config.LLM_PROVIDER == "groq":
        with Chrono() as c:
            rep, utilise = _avec_reessais(
                lambda m: _groq().chat.completions.create(
                    model=m,
                    temperature=0.0,
                    messages=[
                        {"role": "system", "content": systeme},
                        {"role": "user", "content": utilisateur},
                    ],
                ),
                modele, etape, id_execution,
            )

        sortie = rep.choices[0].message.content or ""
        tokens = getattr(rep.usage, "total_tokens", 0) or 0

    elif config.LLM_PROVIDER == "gemini":
        from google.genai import types

        with Chrono() as c:
            rep, utilise = _avec_reessais(
                lambda m: _gemini().models.generate_content(
                    model=m,
                    contents=systeme + "\n\n" + utilisateur,
                    config=types.GenerateContentConfig(temperature=0.0),
                ),
                modele, etape, id_execution,
            )

        sortie = rep.text or ""
        tokens = _tokens_gemini(rep)

    else:
        raise ValueError(
            f"Fournisseur LLM non pris en charge : {config.LLM_PROVIDER!r}"
        )

    tracer(
        id_execution, etape, utilise,
        utilisateur[:2000], sortie, tokens, c.duree
    )

    return sortie