"""Accès SQLite pour les vecteurs de caractéristiques (table ``product_features``).

La base de la phase 1 n'est JAMAIS supprimée ni recréée. Une migration additive et idempotente
ajoute deux colonnes NULLables à ``product_features`` :
  * ``image_sha256``    : empreinte du fichier image au moment du calcul (détecte un changement d'image) ;
  * ``model_signature`` : empreinte de la configuration du modèle (détecte un changement de configuration).
Colonnes d'origine utilisées : product_id, model_name, dimension, vector (BLOB float32 little-endian), updated_at.
"""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import numpy as np

from . import config
from .errors import DatabaseSchemaError

REQUIRED_TABLES = ("categories", "subcategories", "products", "product_features")
BASE_FEATURE_COLUMNS = ("product_id", "model_name", "dimension", "vector", "updated_at")


def connect(db_path=None) -> sqlite3.Connection:
    path = Path(db_path or config.DB_PATH)
    if not path.is_file():
        raise DatabaseSchemaError(f"Base de données introuvable : {path}. Exécutez la phase 1 (create_database).")
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def check_schema(conn: sqlite3.Connection) -> None:
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    missing = [t for t in REQUIRED_TABLES if t not in tables]
    if missing:
        raise DatabaseSchemaError(f"Tables manquantes : {missing}")
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(product_features)")}
    absent = [c for c in BASE_FEATURE_COLUMNS if c not in cols]
    if absent:
        raise DatabaseSchemaError(f"Colonnes manquantes dans product_features : {absent}")


def ensure_feature_columns(conn: sqlite3.Connection) -> list[str]:
    """Ajoute (si absentes) les colonnes image_sha256 et model_signature. Retourne celles ajoutées."""
    check_schema(conn)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(product_features)")}
    added = []
    for col in ("image_sha256", "model_signature"):
        if col not in cols:
            conn.execute(f"ALTER TABLE product_features ADD COLUMN {col} TEXT")
            added.append(col)
    conn.commit()
    return added


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def vector_to_blob(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype="<f4").tobytes()


def blob_to_vector(blob: bytes, dim: int) -> np.ndarray:
    if blob is None or len(blob) != 4 * dim:
        raise ValueError(f"BLOB de {0 if blob is None else len(blob)} octets, attendu {4 * dim}.")
    return np.frombuffer(blob, dtype="<f4").astype(np.float32)


def fetch_products(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT id, name, image_path, image_sha256 FROM products ORDER BY id").fetchall()


def fetch_feature_state(conn: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    rows = conn.execute("SELECT product_id, model_name, dimension, image_sha256, model_signature "
                        "FROM product_features").fetchall()
    return {r["product_id"]: r for r in rows}


def upsert_feature(conn: sqlite3.Connection, product_id: str, vec: np.ndarray,
                   image_sha256: str, signature: str) -> None:
    conn.execute(
        """INSERT INTO product_features (product_id, model_name, dimension, vector, image_sha256,
                                         model_signature, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
           ON CONFLICT(product_id) DO UPDATE SET
               model_name = excluded.model_name, dimension = excluded.dimension,
               vector = excluded.vector, image_sha256 = excluded.image_sha256,
               model_signature = excluded.model_signature, updated_at = CURRENT_TIMESTAMP""",
        (product_id, config.MODEL_NAME, int(vec.shape[0]), vector_to_blob(vec), image_sha256, signature))


def db_fingerprint(db_path=None) -> tuple[int, int]:
    """(date de modification, taille) du fichier SQLite : détecte une réindexation sans relire les vecteurs."""
    st = Path(db_path or config.DB_PATH).stat()
    return st.st_mtime_ns, st.st_size
