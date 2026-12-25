"""Configuration centralisée du back-end.

Les chemins et limites liés au moteur CBIR sont REPRIS de ``cbir/config.py`` (source de vérité unique :
formats acceptés, taille maximale, dimensions, base SQLite…). Rien n'est dupliqué.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from cbir import config as cbir_config

PROJECT_ROOT: Path = cbir_config.PROJECT_ROOT
FRONTEND_DIR: Path = PROJECT_ROOT / "frontend"

# --- Données (mêmes variables d'environnement que le moteur CBIR) -------------------------------
DATA_DIR: Path = cbir_config.DATA_DIR
DB_PATH: Path = cbir_config.DB_PATH
IMAGES_DIR: Path = DATA_DIR / "images"

# --- Validation des images téléversées (reprise de cbir.config) ----------------------------------
ALLOWED_EXTENSIONS: tuple = cbir_config.ALLOWED_EXTENSIONS
ALLOWED_FORMATS: tuple = cbir_config.ALLOWED_FORMATS
MAX_FILE_BYTES: int = cbir_config.MAX_FILE_BYTES
MIN_IMAGE_SIDE: int = cbir_config.MIN_IMAGE_SIDE
MAX_IMAGE_PIXELS: int = cbir_config.MAX_IMAGE_PIXELS
# Flask refuse (413) toute requête plus grosse que ceci ; marge pour l'enveloppe multipart.
MAX_CONTENT_LENGTH: int = MAX_FILE_BYTES + 512 * 1024

# --- Fichiers temporaires des requêtes -----------------------------------------------------------
UPLOAD_TMP_DIR: Path = Path(os.environ.get("SMARTSHOP_TMP_DIR", Path(tempfile.gettempdir()) / "smartshop_uploads"))

# --- Recherche -----------------------------------------------------------------------------------
DEFAULT_TOP_K: int = cbir_config.DEFAULT_TOP_K       # 10
MAX_TOP_K_API: int = 50                              # plafond côté API (le moteur accepte jusqu'à 100)

# --- Catalogue -----------------------------------------------------------------------------------
DEFAULT_PER_PAGE: int = 12
MAX_PER_PAGE: int = 48
RANDOM_DEFAULT: int = 8
RANDOM_MAX: int = 24
DESCRIPTION_PREVIEW_CHARS: int = 160

# --- Divers --------------------------------------------------------------------------------------
LOG_DIR: Path | None = PROJECT_ROOT / "logs"
JSON_AS_ASCII = False
WARMUP_ON_START: bool = os.environ.get("SMARTSHOP_WARMUP", "1") == "1"   # lu par run.py
