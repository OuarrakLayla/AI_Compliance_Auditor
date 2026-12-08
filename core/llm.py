"""Appel LLM avec sortie structurée validée par Pydantic.

- Mode "groq"  : appel réel à l'API Groq, JSON forcé, validation Pydantic,
                 réessai borné avec l'erreur de validation réinjectée.
- Mode "mock"  : une fonction déterministe fournie par l'agent produit la
                 sortie (tests et démo sans clé API).
"""
from __future__ import annotations

import json
from typing import Callable, TypeVar

from pydantic import BaseModel, ValidationError

import config
from core.tracing import Chrono, tracer

T = TypeVar("T", bound=BaseModel)

_client = None


def _groq():
    global _client
    if _client is None:
        if config.LLM_PROVIDER != "groq":
            raise ValueError(f"Fournisseur LLM non pris en charge : {config.LLM_PROVIDER!r} (seul « groq » est implémenté)")
        from groq import Groq
        _client = Groq(api_key=config.LLM_API_KEY)
    return _client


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
    """Renvoie une instance VALIDÉE de `schema`, ou lève RuntimeError."""
    if config.LLM_MODE == "mock":
        with Chrono() as c:
            resultat = mock()
        tracer(id_execution, etape, "mock", {"utilisateur": utilisateur[:500]}, resultat, 0, c.duree)
        return resultat

    consigne_schema = (
        "\n\nRéponds UNIQUEMENT par un objet JSON conforme à ce JSON Schema :\n"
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
            tracer(id_execution, etape, modele, {"utilisateur": utilisateur[:2000]}, objet, tokens, c.duree)
            return objet
        except ValidationError as e:
            derniere_erreur = str(e)
            tracer(id_execution, etape, modele, {"tentative": tentative}, brut, tokens, c.duree, "json_invalide")
            # Rétroaction externe : l'erreur exacte est renvoyée au modèle
            messages += [
                {"role": "assistant", "content": brut},
                {"role": "user", "content": f"Ton JSON est invalide :\n{derniere_erreur}\nCorrige-le."},
            ]
    raise RuntimeError(f"[{etape}] sortie LLM invalide après réessais : {derniere_erreur[:300]}")


def appeler_texte(*, systeme: str, utilisateur: str, modele: str, mock: Callable[[], str],
                  etape: str, id_execution: str = "") -> str:
    if config.LLM_MODE == "mock":
        sortie = mock()
        tracer(id_execution, etape, "mock", utilisateur[:500], sortie)
        return sortie
    with Chrono() as c:
        rep = _groq().chat.completions.create(
            model=modele, temperature=0.0,
            messages=[{"role": "system", "content": systeme}, {"role": "user", "content": utilisateur}],
        )
    sortie = rep.choices[0].message.content or ""
    tracer(id_execution, etape, modele, utilisateur[:2000], sortie,
           getattr(rep.usage, "total_tokens", 0) or 0, c.duree)
    return sortie
