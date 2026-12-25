"""Safely repair replacement glyphs in the P0075 description.

Run with ``python -m pipeline.repair_text_encoding``. A byte-for-byte backup of
the current CSV and a consistent SQLite backup are created before either file
is changed.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import config

REPLACEMENT = "\ufffd"
TARGET_PRODUCT_ID = "P0075"
REQUIRED_DESCRIPTION_TEXT = {
    "fr": (
        "Délais de livraison :",
        "Caractéristiques :",
        "prend en charge plusieurs formats musicaux, dont MP3 et APE",
        "commandes à touches faciles à utiliser",
        "Entrée : 5V 2A",
        "Sortie : 5V/2A",
        "1000mAh",
        "Écran haute résolution de 300 x 480 pixels",
    ),
    "en": (
        "Delivery Timeline:",
        "Features:",
        "Supports multiple music formats, including MP3 and APE",
        "Easy to operate with key controls",
        "Input: 5V 2A",
        "Output: 5V/2A",
        "1000m",
        "High-resolution display with 300 x 480 pixels",
    ),
}


def readable_description(description: str) -> str:
    """Remove replacement glyphs only when known French or English text survives."""
    candidate = " ".join(description.replace(REPLACEMENT, " ").split())
    missing_by_language = {
        language: [fragment for fragment in fragments if fragment not in candidate]
        for language, fragments in REQUIRED_DESCRIPTION_TEXT.items()
    }
    if all(missing for missing in missing_by_language.values()) or REPLACEMENT in candidate:
        raise ValueError(
            f"La description de {TARGET_PRODUCT_ID} ne passe pas le contrôle de lisibilité : "
            f"fragments manquants par langue {missing_by_language}")
    return candidate


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _database_content_snapshot(conn: sqlite3.Connection) -> tuple:
    schema = conn.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name"
    ).fetchall()
    tables = []
    for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"):
        quoted_name = '"' + name.replace('"', '""') + '"'
        columns = [row[1] for row in conn.execute(f"PRAGMA table_info({quoted_name})")]
        order_by = ", ".join('"' + column.replace('"', '""') + '"' for column in columns)
        rows = conn.execute(
            f"SELECT * FROM {quoted_name} ORDER BY {order_by}").fetchall()
        tables.append((name, tuple(rows)))
    return tuple(schema), tuple(tables)


def _backup_current_state(data_path: Path, csv_path: Path, db_path: Path) -> Path:
    for suffix in ("-wal", "-shm"):
        if Path(str(db_path) + suffix).exists():
            raise RuntimeError(
                f"Base SQLite active ({db_path}{suffix}); fermez l'application puis relancez.")

    backup_root = data_path / "backups"
    backup_root.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    backup_dir = backup_root / f"before_encoding_repair_{timestamp}"
    backup_dir.mkdir()
    backup_csv = backup_dir / csv_path.name
    backup_db = backup_dir / db_path.name
    shutil.copy2(csv_path, backup_csv)
    with sqlite3.connect(db_path) as source, sqlite3.connect(backup_db) as destination:
        source.backup(destination)
        if source.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("La base SQLite source est invalide.")
        if destination.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("La sauvegarde SQLite est invalide.")
        if _database_content_snapshot(source) != _database_content_snapshot(destination):
            raise OSError("La sauvegarde SQLite ne correspond pas à la base source.")
    if csv_path.read_bytes() != backup_csv.read_bytes():
        raise OSError("La sauvegarde n'est pas identique aux fichiers source.")
    return backup_dir


def _read_products(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames:
            raise ValueError(f"En-tête CSV absent : {path}")
        return list(reader.fieldnames), list(reader)


def _write_products(path: Path, fields: list[str], rows: list[dict[str, str]]) -> Path:
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f"{path.stem}.encoding-repair-", suffix=".csv", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as target:
            writer = csv.DictWriter(target, fieldnames=fields, lineterminator="\r\n")
            writer.writeheader()
            writer.writerows(rows)
            target.flush()
            os.fsync(target.fileno())
    except BaseException:
        if temporary_path.exists():
            temporary_path.unlink()
        raise
    return temporary_path


def _database_snapshot(conn: sqlite3.Connection) -> tuple[list[tuple], list[tuple]]:
    product_rows = conn.execute("SELECT * FROM products ORDER BY id").fetchall()
    feature_rows = conn.execute(
        "SELECT * FROM product_features ORDER BY product_id").fetchall()
    return product_rows, feature_rows


def _restore_backup(backup_dir: Path, csv_path: Path, db_path: Path) -> None:
    shutil.copy2(backup_dir / csv_path.name, csv_path)
    with sqlite3.connect(backup_dir / db_path.name) as source, sqlite3.connect(db_path) as destination:
        source.backup(destination)


def main() -> int:
    csv_path = config.PRODUCTS_CSV
    db_path = config.DB_PATH
    data_path = config.DATA_DIR
    if not csv_path.is_file() or not db_path.is_file():
        raise FileNotFoundError("products.csv ou smartshop.db est introuvable.")

    initial_csv_backup = data_path / "backups" / "before_text_encoding_20261127" / csv_path.name
    initial_csv_matches = (
        initial_csv_backup.is_file()
        and csv_path.read_bytes() == initial_csv_backup.read_bytes())
    backup_dir = _backup_current_state(data_path, csv_path, db_path)
    backup_csv = backup_dir / csv_path.name
    backup_db = backup_dir / db_path.name
    original_csv_bytes = backup_csv.read_bytes()

    fields, products = _read_products(csv_path)
    if len(products) != config.TOTAL_PRODUCTS:
        raise ValueError(f"Attendu {config.TOTAL_PRODUCTS} produits, obtenu {len(products)}.")
    target_rows = [row for row in products if row.get("product_id") == TARGET_PRODUCT_ID]
    if len(target_rows) != 1:
        raise ValueError(f"Produit {TARGET_PRODUCT_ID} absent ou dupliqué dans le CSV.")
    target = target_rows[0]
    original_rows = [dict(row) for row in products]
    original_description = target["description"]
    replacement_count = original_description.count(REPLACEMENT)
    if replacement_count == 0:
        unexpected = [row["product_id"] for row in products
                      if any(REPLACEMENT in (value or "") for value in row.values())]
        if unexpected:
            raise ValueError(f"Caractères U+FFFD hors description cible : {unexpected[:10]}")
        conn = sqlite3.connect(db_path)
        try:
            db_description = conn.execute(
                "SELECT description FROM products WHERE id = ?", (TARGET_PRODUCT_ID,)).fetchone()
            if db_description is None or db_description[0] != original_description:
                raise ValueError("La description SQLite ne correspond pas au CSV.")
            if conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] != 500:
                raise ValueError("Le nombre de produits SQLite n'est plus 500.")
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("PRAGMA integrity_check a échoué.")
            vectors = conn.execute("SELECT COUNT(*) FROM product_features").fetchone()[0]
        finally:
            conn.close()
        print(json.dumps({
            "initial_csv_matches_backup": initial_csv_matches,
            "new_backup": str(backup_dir),
            "status": "already_clean",
            "products": len(products),
            "vectors_preserved": vectors,
        }, ensure_ascii=True, indent=2))
        return 0
    if replacement_count != 7:
        raise ValueError(
            f"Attendu 7 caractères U+FFFD dans {TARGET_PRODUCT_ID}, trouvé {replacement_count}.")
    if any(REPLACEMENT in value for row in products if row is not target
           for value in row.values() if value is not None):
        raise ValueError("Des caractères U+FFFD inattendus existent dans d'autres lignes.")

    cleaned_description = readable_description(original_description)
    target["description"] = cleaned_description
    temporary_csv = _write_products(csv_path, fields, products)
    conn = None
    csv_replaced = False
    db_committed = False
    try:
        conn = sqlite3.connect(db_path)
        conn.execute("PRAGMA foreign_keys = ON")
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("PRAGMA integrity_check a échoué avant migration.")
        if conn.execute("PRAGMA encoding").fetchone()[0].upper() != "UTF-8":
            raise sqlite3.DatabaseError("L'encodage SQLite n'est pas UTF-8.")

        product_rows_before, feature_rows_before = _database_snapshot(conn)
        if len(product_rows_before) != config.TOTAL_PRODUCTS:
            raise ValueError(f"SQLite contient {len(product_rows_before)} produits, attendu 500.")
        if len(feature_rows_before) != config.TOTAL_PRODUCTS:
            raise ValueError(f"SQLite contient {len(feature_rows_before)} vecteurs CBIR, attendu 500.")
        db_description = conn.execute(
            "SELECT description FROM products WHERE id = ?", (TARGET_PRODUCT_ID,)).fetchone()
        if db_description is None or db_description[0] != original_description:
            raise ValueError("La description SQLite ne correspond pas au CSV.")

        conn.execute("BEGIN IMMEDIATE")
        updated = conn.execute(
            "UPDATE products SET description = ? WHERE id = ? AND description = ?",
            (cleaned_description, TARGET_PRODUCT_ID, original_description)).rowcount
        if updated != 1:
            raise sqlite3.DatabaseError("La mise à jour SQLite n'a pas modifié exactement un produit.")

        os.replace(temporary_csv, csv_path)
        csv_replaced = True
        conn.commit()
        db_committed = True
        conn.close()
        conn = None

        final_fields, final_products = _read_products(csv_path)
        if final_fields != fields or len(final_products) != config.TOTAL_PRODUCTS:
            raise ValueError("Le CSV final n'a pas conservé son schéma ou ses 500 lignes.")
        expected_rows = []
        for row in original_rows:
            expected = dict(row)
            if expected["product_id"] == TARGET_PRODUCT_ID:
                expected["description"] = cleaned_description
            expected_rows.append(expected)
        if final_products != expected_rows:
            raise ValueError("Des champs CSV hors de la description cible ont changé.")

        verify = sqlite3.connect(db_path)
        try:
            product_rows_after, feature_rows_after = _database_snapshot(verify)
            product_columns = [info[1] for info in verify.execute("PRAGMA table_info(products)")]
            description_index = product_columns.index("description")
            expected_product_rows = []
            for row in product_rows_before:
                expected = list(row)
                if row[0] == TARGET_PRODUCT_ID:
                    expected[description_index] = cleaned_description
                expected_product_rows.append(tuple(expected))
            if product_rows_after != expected_product_rows:
                raise ValueError("Des données produit autres que la description cible ont changé.")
            if feature_rows_after != feature_rows_before:
                raise ValueError("Les vecteurs CBIR ont changé.")
            if verify.execute("SELECT COUNT(*) FROM products").fetchone()[0] != 500:
                raise ValueError("Le nombre de produits SQLite n'est plus 500.")
            if verify.execute("SELECT COUNT(*) FROM product_features").fetchone()[0] != 500:
                raise ValueError("Le nombre de vecteurs CBIR n'est plus 500.")
            if verify.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("PRAGMA integrity_check a échoué après migration.")
        finally:
            verify.close()
    except BaseException:
        if conn is not None:
            conn.rollback()
            conn.close()
        if db_committed or csv_replaced:
            _restore_backup(backup_dir, csv_path, db_path)
        raise
    finally:
        if temporary_csv.exists():
            temporary_csv.unlink()

    print(json.dumps({
        "initial_csv_matches_backup": initial_csv_matches,
        "new_backup": str(backup_dir),
        "products": len(products),
        "replacement_characters_removed": replacement_count,
        "vectors_preserved": len(feature_rows_before),
        "cleaned_description": cleaned_description,
        "csv_sha256_before": hashlib.sha256(original_csv_bytes).hexdigest(),
        "csv_sha256_after": _sha256(csv_path),
        "database_integrity": "ok",
    }, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
