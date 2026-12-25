"""Configuration centrale du pipeline de données (phase 1)."""
from __future__ import annotations

import os
from pathlib import Path

# --------------------------------------------------------------------------- #
# Chemins (tous relatifs à la racine du projet ; surchargeable pour les tests)
# --------------------------------------------------------------------------- #
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("SMARTSHOP_DATA_DIR", PROJECT_ROOT / "data")).resolve()

IMAGES_DIR = DATA_DIR / "images"
CATALOG_IMAGES_DIR = IMAGES_DIR / "catalog"
TEST_IMAGES_DIR = IMAGES_DIR / "test"

WORK_DIR = DATA_DIR / "_work"            # cache intermédiaire (ignoré par git)
POOL_DIR = WORK_DIR / "pool"             # images candidates déjà validées
POOL_INDEX = WORK_DIR / "pool.jsonl"     # métadonnées des candidats
POOL_STATE = WORK_DIR / "pool_state.json"  # état du dernier parcours du flux

REPORTS_DIR = DATA_DIR / "reports"
SELECTION_REPORT = REPORTS_DIR / "selection_report.json"
AUDIT_REPORT = REPORTS_DIR / "audit_taxonomy.txt"
VALIDATION_REPORT = REPORTS_DIR / "validation_report.json"

PRODUCTS_CSV = DATA_DIR / "products.csv"
TEST_CSV = DATA_DIR / "test_images.csv"
DB_PATH = DATA_DIR / "smartshop.db"
SCHEMA_SQL = PROJECT_ROOT / "database" / "schema.sql"

# --------------------------------------------------------------------------- #
# Dataset source
# --------------------------------------------------------------------------- #
HF_DATASET_ID = "Shopify/product-catalogue"
HF_SPLIT = "train"

# --------------------------------------------------------------------------- #
# Quotas (répartition adaptée aux disponibilités réelles révélées par l'audit)
# --------------------------------------------------------------------------- #
SEED = 42
CATEGORY_TARGETS = {          # produits du CATALOGUE par catégorie
    "electronique": 90,
    "mode": 140,
    "beaute": 80,
    "maison": 150,
    "jouets": 40,
}
TOTAL_PRODUCTS = sum(CATEGORY_TARGETS.values())   # 500
TEST_PER_CATEGORY = 10                            # 5 x 10 = 50 images de test
TOTAL_TEST = 50
MAX_SUB_SHARE = 0.40          # une sous-catégorie ne dépasse pas 40 % des (catalogue + test) de sa catégorie
POOL_CAP_PER_SUB = 70         # nb max de candidats conservés par sous-catégorie

# --------------------------------------------------------------------------- #
# Qualité des images / textes
# --------------------------------------------------------------------------- #
MIN_IMAGE_SIDE = 200          # px, plus petit côté
MAX_ASPECT_RATIO = 2.5
BLANK_STDDEV_MIN = 8.0        # écart-type de luminance minimal (rejette les images quasi vides)
MAX_STORED_SIDE = 800         # px, redimensionnement avant stockage
JPEG_QUALITY = 90
PHASH_MAX_DISTANCE = 4        # distance de Hamming (dHash 64 bits) <= 4 => quasi-doublon
MAX_NAME_LEN = 120
MAX_DESC_LEN = 500

# --------------------------------------------------------------------------- #
# Prix fictifs
# --------------------------------------------------------------------------- #
CURRENCY = "MAD"
