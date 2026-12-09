
"""Appels LLM avec sortie structurée validée par Pydantic.

Fournisseurs pris en charge :
- Gemini : SDK google-genai
- Groq : SDK groq
- Mock : fonctionnement simulé pour les tests hors ligne
"""
from __future__ import annotations

import json
from typing import Callable, TypeVar

from pydantic import BaseModel, ValidationError

import config
from core.tracing import Chrono, tracer

T = TypeVar("T", bound=BaseModel)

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
                rep = _groq().chat.completions.create(
                    model=modele,
                    messages=messages,
                    temperature=temperature,
                    response_format={"type": "json_object"},
                )

            brut = rep.choices[0].message.content or ""
            tokens = getattr(rep.usage, "total_tokens", 0) or 0

            try:
                objet = schema.model_validate_json(brut)

                tracer(
                    id_execution, etape, modele,
                    {"utilisateur": utilisateur[:2000]},
                    objet, tokens, c.duree
                )
                return objet

            except ValidationError as e:
                derniere_erreur = str(e)

                tracer(
                    id_execution, etape, modele,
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
                rep = _gemini().models.generate_content(
                    model=modele,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=temperature,
                        response_mime_type="application/json",
                        response_schema=schema,
                    ),
                )

            brut = rep.text or ""
            tokens = _tokens_gemini(rep)

            try:
                if not brut.strip():
                    raise ValueError("Gemini a retourné une réponse vide.")

                objet = schema.model_validate_json(brut)

                tracer(
                    id_execution, etape, modele,
                    {"utilisateur": utilisateur[:2000]},
                    objet, tokens, c.duree
                )
                return objet

            except ValidationError as e:
                derniere_erreur = str(e)

                tracer(
                    id_execution, etape, modele,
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
            rep = _groq().chat.completions.create(
                model=modele,
                temperature=0.0,
                messages=[
                    {"role": "system", "content": systeme},
                    {"role": "user", "content": utilisateur},
                ],
            )

        sortie = rep.choices[0].message.content or ""
        tokens = getattr(rep.usage, "total_tokens", 0) or 0

    elif config.LLM_PROVIDER == "gemini":
        from google.genai import types

        with Chrono() as c:
            rep = _gemini().models.generate_content(
                model=modele,
                contents=systeme + "\n\n" + utilisateur,
                config=types.GenerateContentConfig(
                    temperature=0.0
                ),
            )

        sortie = rep.text or ""
        tokens = _tokens_gemini(rep)

    else:
        raise ValueError(
            f"Fournisseur LLM non pris en charge : {config.LLM_PROVIDER!r}"
        )

    tracer(
        id_execution, etape, modele,
        utilisateur[:2000], sortie, tokens, c.duree
    )

    return sortie
