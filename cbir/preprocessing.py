"""Validation et prétraitement des images (identiques pour le catalogue et les requêtes).

Chaîne unique :  fichier -> validation -> RGB -> carré (pad) -> 224x224 -> float32 [0, 255].
La mise à l'échelle propre à MobileNetV2 (``preprocess_input``, plage [-1, 1]) est appliquée
ensuite par ``features.FeatureExtractor``.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, UnidentifiedImageError

from . import config
from .errors import InvalidImageError

Image.MAX_IMAGE_PIXELS = config.MAX_IMAGE_PIXELS  # protection contre les « decompression bombs »


def validate_image_file(path) -> Path:
    """Contrôles préalables sur le fichier : existence, extension, taille.

    Ne fait pas confiance à l'extension seule : le format réel est vérifié dans
    ``load_rgb_image``. Lève ``InvalidImageError`` avec un message lisible.
    """
    p = Path(path)
    if not p.is_file():
        raise InvalidImageError(f"Fichier introuvable : {p}")
    if p.suffix.lower() not in config.ALLOWED_EXTENSIONS:
        raise InvalidImageError(
            f"Format non pris en charge ({p.suffix or 'sans extension'}). "
            f"Formats acceptés : {', '.join(config.ALLOWED_EXTENSIONS)}.")
    size = p.stat().st_size
    if size == 0:
        raise InvalidImageError("Le fichier est vide.")
    if size > config.MAX_FILE_BYTES:
        raise InvalidImageError(
            f"Fichier trop volumineux ({size / 1_048_576:.1f} Mo ; maximum "
            f"{config.MAX_FILE_BYTES // 1_048_576} Mo).")
    return p


def _to_rgb(img: Image.Image) -> Image.Image:
    """Convertit en RGB ; les transparences sont composées sur fond blanc."""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, config.PAD_COLOR)
        bg.paste(rgba, mask=rgba.getchannel("A"))
        return bg
    return img.convert("RGB")


def load_rgb_image(path) -> Image.Image:
    """Charge et valide une image, puis la retourne en mode RGB.

    Vérifie le format réel (JPEG/PNG/WEBP), l'intégrité du fichier et la taille minimale.
    """
    p = validate_image_file(path)
    try:
        with Image.open(p) as probe:
            fmt = probe.format
            probe.verify()
        if fmt not in config.ALLOWED_FORMATS:
            raise InvalidImageError(f"Le contenu du fichier est de type {fmt}, non accepté.")
        img = Image.open(p)
        img.load()
    except InvalidImageError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise InvalidImageError(f"Ce fichier n'est pas une image valide (ou est corrompu) : {p.name}") from exc
    if min(img.size) < config.MIN_IMAGE_SIDE:
        raise InvalidImageError(
            f"Image trop petite ({img.width}x{img.height} px ; minimum {config.MIN_IMAGE_SIDE} px de côté).")
    return _to_rgb(img)


def to_model_array(img: Image.Image) -> np.ndarray:
    """Image RGB -> tableau float32 (224, 224, 3), valeurs dans [0, 255]."""
    size = config.INPUT_SIZE
    if config.RESIZE_MODE == "pad":
        w, h = img.size
        side = max(w, h)
        canvas = Image.new("RGB", (side, side), config.PAD_COLOR)
        canvas.paste(img, ((side - w) // 2, (side - h) // 2))
        img = canvas
    elif config.RESIZE_MODE != "stretch":
        raise ValueError(f"RESIZE_MODE inconnu : {config.RESIZE_MODE!r}")
    img = img.resize((size, size), Image.Resampling.BILINEAR)
    return np.asarray(img, dtype=np.float32)


def load_model_input(path) -> tuple[np.ndarray, tuple[int, int]]:
    """Fichier -> (tableau (224,224,3) float32, taille d'origine (largeur, hauteur))."""
    img = load_rgb_image(path)
    return to_model_array(img), img.size
