"""Réception sécurisée d'une image téléversée.

Principes (le navigateur n'est jamais cru sur parole) :
* le nom d'origine n'est JAMAIS utilisé pour écrire sur le disque (nom aléatoire uuid4) ;
* l'extension est vérifiée, puis le format RÉEL est lu par Pillow (un .txt renommé en .jpg est rejeté) ;
* la taille est limitée pendant l'écriture (413) ; fichier vide et image corrompue rejetés (400) ;
* le fichier temporaire est supprimé dans tous les cas (``finally``).
"""
from __future__ import annotations

import contextlib
import uuid
from pathlib import Path
from typing import Iterator

from flask import current_app
from PIL import Image, UnidentifiedImageError
from werkzeug.datastructures import FileStorage

from ..errors import ApiError

_CHUNK = 64 * 1024


def _allowed_extensions_text() -> str:
    return ", ".join(e.lstrip(".").upper() for e in current_app.config["ALLOWED_EXTENSIONS"])


def check_image_file(path: Path) -> None:
    """Contrôle léger du fichier enregistré : format réel, intégrité, dimensions."""
    cfg = current_app.config
    try:
        with Image.open(path) as img:
            fmt, (w, h) = img.format, img.size
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ApiError(400, "invalid_image",
                       "Ce fichier n'est pas une image valide ou il est corrompu.") from None
    if fmt not in cfg["ALLOWED_FORMATS"]:
        raise ApiError(415, "unsupported_type",
                       f"Le contenu du fichier n'est pas une image acceptée. Formats acceptés : {_allowed_extensions_text()}.")
    if min(w, h) < cfg["MIN_IMAGE_SIDE"]:
        raise ApiError(400, "image_too_small",
                       f"Image trop petite ({w}×{h} px). Minimum : {cfg['MIN_IMAGE_SIDE']} px de côté.")
    if w * h > cfg["MAX_IMAGE_PIXELS"]:
        raise ApiError(400, "image_too_large_dimensions", "Les dimensions de l'image sont trop grandes.")


def save_upload(file: FileStorage | None) -> Path:
    """Valide et enregistre l'image dans un fichier temporaire unique. Retourne son chemin."""
    cfg = current_app.config
    if file is None or not file.filename:
        raise ApiError(400, "no_image", "Aucune image n'a été envoyée. Sélectionnez un fichier JPEG, PNG ou WEBP.")
    ext = Path(file.filename).suffix.lower()
    if ext not in cfg["ALLOWED_EXTENSIONS"]:
        raise ApiError(415, "unsupported_type",
                       f"Format non pris en charge. Formats acceptés : {_allowed_extensions_text()}.")
    tmp_dir: Path = cfg["UPLOAD_TMP_DIR"]
    tmp_dir.mkdir(parents=True, exist_ok=True)
    target = tmp_dir / f"{uuid.uuid4().hex}{ext}"
    max_bytes, written = cfg["MAX_FILE_BYTES"], 0
    try:
        with open(target, "wb") as out:
            while True:
                chunk = file.stream.read(_CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise ApiError(413, "file_too_large",
                                   f"Fichier trop volumineux (maximum {max_bytes // 1_048_576} Mo).")
                out.write(chunk)
        if written == 0:
            raise ApiError(400, "empty_file", "Le fichier envoyé est vide.")
        check_image_file(target)
    except BaseException:
        remove_quietly(target)
        raise
    return target


def remove_quietly(path: Path | None) -> None:
    if path is not None:
        with contextlib.suppress(OSError):
            Path(path).unlink()


@contextlib.contextmanager
def temporary_upload(file: FileStorage | None) -> Iterator[Path]:
    """``with temporary_upload(f) as path:`` – le fichier est supprimé à la sortie, même en cas d'exception."""
    path = save_upload(file)
    try:
        yield path
    finally:
        remove_quietly(path)
