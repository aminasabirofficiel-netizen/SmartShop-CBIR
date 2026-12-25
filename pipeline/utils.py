"""Fonctions utilitaires : nettoyage de texte, traitement d'images, hachage."""
from __future__ import annotations

import hashlib
import html
import io
import json
import re
import unicodedata
from pathlib import Path
from typing import Iterator

from PIL import Image, ImageStat

from . import config

Image.MAX_IMAGE_PIXELS = 60_000_000  # protection contre les "decompression bombs"

_STYLE_RE = re.compile(r"<(style|script)\b.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_CSS_RE = re.compile(r"[\w.#>\-\s,]+\{[^}]*:[^}]*\}")
_BLOCKED_RE = re.compile(
    r"\b(sex\w*|erotic\w*|adult|dildo\w*|vibrator\w*|bdsm|fetish|nsfw|porn\w*|"
    r"lingerie|thong|weapon\w*|firearm\w*|guns?|knife|knives)\b",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------- #
# Texte
# --------------------------------------------------------------------------- #
def clean_text(raw, max_len: int | None = None) -> str:
    """Supprime HTML/CSS/JS, normalise les espaces, tronque proprement."""
    if not raw:
        return ""
    text = html.unescape(str(raw))
    text = _STYLE_RE.sub(" ", text)
    text = _TAG_RE.sub(" ", text)
    text = text.replace("\u200b", "").replace("\ufeff", "")
    text = _WS_RE.sub(" ", text).strip()
    if max_len and len(text) > max_len:
        cut = text[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:-–—")
        text = (cut or text[:max_len]) + "…"
    return text


def looks_like_code(text: str) -> bool:
    """Détecte les descriptions qui sont en réalité du CSS/JS."""
    if text.count("{") >= 2 and text.count("}") >= 2:
        return True
    return bool(_CSS_RE.search(text)) or "function(" in text or "px;" in text


def is_latin_text(text: str, min_ratio: float = 0.95) -> bool:
    """Vrai si au moins ``min_ratio`` des lettres sont de l'alphabet latin."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    latin = sum(1 for c in letters if unicodedata.name(c, "").startswith("LATIN"))
    return latin / len(letters) >= min_ratio


def has_blocked_word(text: str) -> bool:
    return bool(_BLOCKED_RE.search(text))


def title_key(title: str) -> str:
    """Clé de comparaison pour détecter les titres identiques."""
    norm = unicodedata.normalize("NFKD", title.lower())
    return re.sub(r"[^a-z0-9]+", "", norm)


# --------------------------------------------------------------------------- #
# Images
# --------------------------------------------------------------------------- #
def load_rgb_image(raw: bytes) -> Image.Image | None:
    """Décode une image en RGB (fond blanc si transparence). None si invalide."""
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            probe.verify()
        img = Image.open(io.BytesIO(raw))
        img.load()
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.getchannel("A"))
            return bg
        return img.convert("RGB")
    except Exception:
        return None


def image_quality_problem(img: Image.Image) -> str | None:
    """Retourne la raison du rejet, ou None si l'image est acceptable."""
    w, h = img.size
    if min(w, h) < config.MIN_IMAGE_SIDE:
        return "too_small"
    if max(w, h) / min(w, h) > config.MAX_ASPECT_RATIO:
        return "bad_aspect"
    if ImageStat.Stat(img.convert("L")).stddev[0] < config.BLANK_STDDEV_MIN:
        return "blank"
    return None


def resize_for_storage(img: Image.Image) -> Image.Image:
    out = img.copy()
    out.thumbnail((config.MAX_STORED_SIDE, config.MAX_STORED_SIDE), Image.LANCZOS)
    return out


def encode_jpeg(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=config.JPEG_QUALITY, optimize=True)
    return buf.getvalue()


def dhash(img: Image.Image, size: int = 8) -> int:
    """Hachage perceptuel de différence (64 bits)."""
    gray = img.convert("L").resize((size + 1, size), Image.LANCZOS)
    px = gray.tobytes()
    bits = 0
    for row in range(size):
        base = row * (size + 1)
        for col in range(size):
            bits = (bits << 1) | (1 if px[base + col] > px[base + col + 1] else 0)
    return bits


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()  # Python >= 3.10


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


# --------------------------------------------------------------------------- #
# JSONL
# --------------------------------------------------------------------------- #
def read_jsonl(path: Path) -> Iterator[dict]:
    if not Path(path).exists():
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield json.loads(line)


# --------------------------------------------------------------------------- #
# Allocation des quotas
# --------------------------------------------------------------------------- #
def waterfill(available: dict[str, int], total: int) -> dict[str, int]:
    """Répartit ``total`` éléments aussi équitablement que possible entre sous-catégories,
    chacune plafonnée à sa disponibilité (« remplissage par niveau »).

    Les petites sous-catégories sont donc prises en entier, et le reste est partagé
    à parts égales entre les plus grandes. Déterministe.
    """
    alloc = {k: 0 for k in available}
    remaining = max(0, total)
    active = sorted(k for k, v in available.items() if v > 0)
    while remaining > 0 and active:
        share = remaining // len(active)
        if share == 0:
            order = sorted(active, key=lambda k: (-(available[k] - alloc[k]), k))
            for k in order[:remaining]:
                alloc[k] += 1
            break
        for k in list(active):
            give = min(share, available[k] - alloc[k])
            alloc[k] += give
            remaining -= give
            if alloc[k] >= available[k]:
                active.remove(k)
    return alloc


def tiered_allocation(core: dict[str, int], extra: dict[str, int], total: int):
    """Alloue d'abord dans les sous-catégories « cœur » ; les « compléments » ne servent
    qu'à combler le manque. Retourne (allocation, nombre_manquant)."""
    alloc = waterfill(core, total)
    remaining = total - sum(alloc.values())
    alloc.update(waterfill(extra, remaining) if remaining > 0 else {k: 0 for k in extra})
    return alloc, total - sum(alloc.values())


def apportion(total: int, weights: dict[str, int]) -> dict[str, int]:
    """Répartition proportionnelle (méthode du plus fort reste), plafonnée par les poids."""
    wsum = sum(weights.values())
    if wsum <= 0 or total <= 0:
        return {k: 0 for k in weights}
    total = min(total, wsum)
    exact = {k: total * w / wsum for k, w in weights.items()}
    out = {k: int(v) for k, v in exact.items()}
    left = total - sum(out.values())
    for k in sorted(weights, key=lambda k: (-(exact[k] - out[k]), k))[:left]:
        out[k] += 1
    return out
