"""Crée la base SQLite et importe products.csv et test_images.csv.

Usage :  python -m pipeline.create_database
La base est entièrement recréée à chaque exécution (elle est dérivée des CSV).
"""
from __future__ import annotations

import csv
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .taxonomy import CATEGORIES, SUBCATEGORIES


def read_csv(path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def backup_database(path: Path) -> Path | None:
    """Crée une sauvegarde cohérente de la base avant son remplacement."""
    if not path.is_file():
        return None
    backup_dir = path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    backup_path = backup_dir / f"{path.stem}-before-import-{stamp}{path.suffix}"
    try:
        with closing(sqlite3.connect(path)) as source, \
                closing(sqlite3.connect(backup_path)) as backup:
            source.backup(backup)
    except (sqlite3.Error, OSError):
        backup_path.unlink(missing_ok=True)
        raise
    return backup_path


def preserve_features(conn: sqlite3.Connection, backup_path: Path | None,
                      product_images: dict[str, str]) -> int:
    """Recopie les vecteurs existants dont l'image catalogue n'a pas changé."""
    if backup_path is None:
        return 0

    source = sqlite3.connect(backup_path)
    try:
        tables = {row[0] for row in source.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "product_features" not in tables:
            return 0
        source_columns = {row[1] for row in source.execute(
            "PRAGMA table_info(product_features)")}
        target_columns = {row[1] for row in conn.execute(
            "PRAGMA table_info(product_features)")}
        required = {"product_id", "model_name", "dimension", "vector", "updated_at"}
        if not required <= source_columns:
            raise sqlite3.OperationalError(
                f"Colonnes manquantes dans product_features : {required - source_columns}")

        columns = [column for column in
                   ("product_id", "model_name", "dimension", "vector", "updated_at",
                    "image_sha256", "model_signature")
                   if column in source_columns and column in target_columns]
        rows = source.execute(
            f"SELECT {', '.join(columns)} FROM product_features").fetchall()
    finally:
        source.close()

    image_hash_index = columns.index("image_sha256") if "image_sha256" in columns else None
    retained = []
    for row in rows:
        product_id = row[columns.index("product_id")]
        if product_id not in product_images:
            continue
        if image_hash_index is not None and row[image_hash_index] and \
                row[image_hash_index] != product_images[product_id]:
            continue
        retained.append(row)

    placeholders = ", ".join("?" for _ in columns)
    conn.executemany(
        f"INSERT INTO product_features ({', '.join(columns)}) VALUES ({placeholders})",
        retained)
    return len(retained)


def main() -> int:
    for path in (config.PRODUCTS_CSV, config.TEST_CSV, config.SCHEMA_SQL):
        if not path.exists():
            print(f"ERREUR : fichier introuvable : {path}\n"
                  f"Exécutez d'abord : python -m pipeline.prepare_dataset")
            return 1

    products = read_csv(config.PRODUCTS_CSV)
    tests = read_csv(config.TEST_CSV)

    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    backup_path = backup_database(config.DB_PATH)
    file_descriptor, temporary_name = tempfile.mkstemp(
        prefix=f"{config.DB_PATH.stem}.importing-", suffix=".db",
        dir=config.DB_PATH.parent)
    os.close(file_descriptor)
    temporary_path = Path(temporary_name)
    conn = sqlite3.connect(temporary_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(config.SCHEMA_SQL.read_text(encoding="utf-8"))

        conn.executemany("INSERT INTO categories (slug, name) VALUES (?, ?)",
                         [(c.slug, c.name) for c in CATEGORIES])
        cat_id = {slug: i for i, slug in conn.execute("SELECT id, slug FROM categories")}

        # sous-catégories cœur + compléments réellement utilisés
        used = {(r["category_slug"], r["subcategory_slug"]) for r in products + tests}
        subs = [s for s in SUBCATEGORIES if not s.extra or (s.category, s.slug) in used]
        conn.executemany(
            "INSERT INTO subcategories (category_id, slug, name) VALUES (?, ?, ?)",
            [(cat_id[s.category], s.slug, s.name) for s in subs],
        )
        sub_id = {(c, s): i for i, c, s in conn.execute(
            "SELECT sc.id, c.slug, sc.slug FROM subcategories sc JOIN categories c ON c.id = sc.category_id")}

        conn.executemany(
            """INSERT INTO products (id, name, description, brand, category_id, subcategory_id,
                                     price, currency, price_is_synthetic, image_path, image_sha256,
                                     source_taxonomy_path, source_row)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [(r["product_id"], r["name"], r["description"], r["brand"],
              cat_id[r["category_slug"]], sub_id[(r["category_slug"], r["subcategory_slug"])],
              float(r["price"]), r["currency"], int(r["price_is_synthetic"]),
              r["image_path"], r["image_sha256"], r["source_taxonomy_path"], r["source_row"])
             for r in products],
        )
        conn.executemany(
            """INSERT INTO test_images (id, title, category_id, subcategory_id, image_path,
                                        image_sha256, source_taxonomy_path, source_row)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [(r["test_id"], r["title"], cat_id[r["category_slug"]],
              sub_id[(r["category_slug"], r["subcategory_slug"])], r["image_path"],
              r["image_sha256"], r["source_taxonomy_path"], r["source_row"])
             for r in tests],
        )
        feature_count = preserve_features(
            conn, backup_path, {r["product_id"]: r["image_sha256"] for r in products})
        conn.commit()
        conn.close()
        os.replace(temporary_path, config.DB_PATH)

        if backup_path:
            print(f"✔ Sauvegarde pré-import : {backup_path}")
        print(f"✔ Base créée : {config.DB_PATH}")
        for table in ("categories", "subcategories", "products", "test_images", "product_features"):
            count_conn = sqlite3.connect(config.DB_PATH)
            try:
                n = count_conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            finally:
                count_conn.close()
            print(f"   {table:<18} {n:>5} lignes")
        print(f"   vecteurs conservés  {feature_count:>5}")
    finally:
        if conn:
            conn.close()
        if temporary_path.exists():
            temporary_path.unlink()
    return 0


if __name__ == "__main__":
    sys.exit(main())
