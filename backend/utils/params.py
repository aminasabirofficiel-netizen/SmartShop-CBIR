"""Lecture et validation des paramètres de requête (erreur 400 en français si invalide)."""
from __future__ import annotations

import math
import re

from ..errors import ApiError

_SLUG_RE = re.compile(r"^[a-z0-9-]{1,60}$")
MAX_TEXT = 100


def get_int(args, name: str, default: int, minimum: int, maximum: int) -> int:
    raw = args.get(name)
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ApiError(400, "invalid_parameter", f"Le paramètre « {name} » doit être un entier.") from None
    if not minimum <= value <= maximum:
        raise ApiError(400, "invalid_parameter", f"Le paramètre « {name} » doit être compris entre {minimum} et {maximum}.")
    return value


def get_float(args, name: str, minimum: float, maximum: float, default: float | None = None) -> float | None:
    raw = args.get(name)
    if raw in (None, ""):
        return default
    try:
        value = float(str(raw).replace(",", "."))
    except (TypeError, ValueError):
        raise ApiError(400, "invalid_parameter", f"Le paramètre « {name} » doit être un nombre.") from None
    if not math.isfinite(value) or not minimum <= value <= maximum:
        raise ApiError(400, "invalid_parameter", f"Le paramètre « {name} » doit être compris entre {minimum} et {maximum}.")
    return value


def get_text(args, name: str) -> str | None:
    raw = (args.get(name) or "").strip()
    if not raw:
        return None
    if len(raw) > MAX_TEXT:
        raise ApiError(400, "invalid_parameter", f"Le texte de recherche est limité à {MAX_TEXT} caractères.")
    return raw


def get_slug(args, name: str) -> str | None:
    raw = (args.get(name) or "").strip().lower()
    if not raw:
        return None
    if not _SLUG_RE.match(raw):
        raise ApiError(400, "invalid_parameter", f"Le paramètre « {name} » est invalide.")
    return raw


def get_choice(args, name: str, allowed, default: str) -> str:
    raw = (args.get(name) or default).strip()
    if raw not in allowed:
        raise ApiError(400, "invalid_parameter",
                       f"Valeur invalide pour « {name} ». Valeurs possibles : {', '.join(allowed)}.")
    return raw
