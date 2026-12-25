"""Configuration du moteur CBIR.

Toute modification d'un paramètre qui influence les vecteurs (modèle, poids, taille,
mode de redimensionnement, version du pipeline…) change ``model_signature()`` : les vecteurs
déjà stockés deviennent alors « périmés » et ``index_catalog`` les recalcule.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

# --------------------------------------------------------------------------- #
# Chemins (même variable d'environnement que la phase 1, utile pour les tests)
# --------------------------------------------------------------------------- #
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("SMARTSHOP_DATA_DIR", PROJECT_ROOT / "data")).resolve()
DB_PATH = DATA_DIR / "smartshop.db"

REPORTS_DIR = DATA_DIR / "reports"
INDEXING_REPORT = REPORTS_DIR / "cbir_indexing_report.json"
VALIDATION_REPORT = REPORTS_DIR / "cbir_validation_report.json"
SEARCH_OUT_DIR = REPORTS_DIR / "cbir_search"
EVAL_DIR = REPORTS_DIR / "cbir_evaluation"

# --------------------------------------------------------------------------- #
# Modèle d'extraction de caractéristiques (aucun entraînement ni fine-tuning)
# --------------------------------------------------------------------------- #
MODEL_NAME = "MobileNetV2"
WEIGHTS = "imagenet"          # poids pré-entraînés ; None n'est utilisé que pour des tests techniques
INPUT_SIZE = 224
POOLING = "avg"
FEATURE_DIM = 1280
ALPHA = 1.0
BATCH_SIZE = 32
PIPELINE_VERSION = 1          # à incrémenter si le prétraitement change dans le code

# Redimensionnement : "pad" = ajout de bandes blanches pour obtenir un carré (le rapport
# d'aspect n'est pas déformé) puis réduction à 224x224 ; "stretch" = redimensionnement direct.
RESIZE_MODE = "pad"
PAD_COLOR = (255, 255, 255)
INTERPOLATION = "bilinear"

# --------------------------------------------------------------------------- #
# Validation des images (requêtes ET catalogue : mêmes règles)
# --------------------------------------------------------------------------- #
ALLOWED_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")
ALLOWED_FORMATS = ("JPEG", "PNG", "WEBP")     # format réel détecté par Pillow (pas seulement l'extension)
MAX_FILE_BYTES = 10 * 1024 * 1024
MIN_IMAGE_SIDE = 32
MAX_IMAGE_PIXELS = 50_000_000

# --------------------------------------------------------------------------- #
# Recherche
# --------------------------------------------------------------------------- #
DEFAULT_TOP_K = 10
MAX_TOP_K = 100
DEFAULT_MIN_SIMILARITY = None  # None = aucun seuil ; sinon un nombre dans [-1, 1]


def model_signature_dict() -> dict:
    """Paramètres qui déterminent la valeur des vecteurs."""
    return {
        "model": MODEL_NAME,
        "weights": WEIGHTS,
        "alpha": ALPHA,
        "input_size": INPUT_SIZE,
        "pooling": POOLING,
        "feature_dim": FEATURE_DIM,
        "preprocess": "keras.applications.mobilenet_v2.preprocess_input",
        "resize_mode": RESIZE_MODE,
        "pad_color": list(PAD_COLOR),
        "interpolation": INTERPOLATION,
        "normalization": "l2",
        "dtype": "float32",
        "pipeline_version": PIPELINE_VERSION,
    }


def model_signature() -> str:
    """Empreinte courte de la configuration (stockée avec chaque vecteur)."""
    raw = json.dumps(model_signature_dict(), sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]
