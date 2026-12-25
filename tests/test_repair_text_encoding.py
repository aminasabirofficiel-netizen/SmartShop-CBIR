from __future__ import annotations

import csv
import shutil
import sqlite3
from pathlib import Path

import pytest

from pipeline import config as pipeline_config
from pipeline import repair_text_encoding


def _insert_replacement_glyphs(description: str) -> str:
    substitutions = (
        ("Caractéristiques :", "Caractéristiques : \ufffd"),
        ("APE; commandes", "APE; \ufffd commandes"),
        ("utiliser. Entrée", "utiliser. \ufffd Entrée"),
        ("2A. Sortie", "2A. \ufffd Sortie"),
        ("5V/2A. Batterie", "5V/2A. \ufffd Batterie"),
        ("1000mAh. Écran", "1000mAh. \ufffd Écran"),
        ("pixels…", "pixels\ufffd…"),
    )
    corrupted = description
    for before, after in substitutions:
        assert before in corrupted
        corrupted = corrupted.replace(before, after, 1)
    assert corrupted.count("\ufffd") == 7
    return corrupted


def _copy_project_data(tmp_path: Path, monkeypatch) -> tuple[Path, Path]:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    csv_path = data_dir / "products.csv"
    db_path = data_dir / "smartshop.db"
    shutil.copy2(pipeline_config.PRODUCTS_CSV, csv_path)
    shutil.copy2(pipeline_config.DB_PATH, db_path)
    with csv_path.open(encoding="utf-8-sig", newline="") as source:
        fields = next(csv.reader(source))
        source.seek(0)
        rows = list(csv.DictReader(source))
    target = next(row for row in rows if row["product_id"] == "P0075")
    target["description"] = _insert_replacement_glyphs(target["description"])
    with csv_path.open("w", encoding="utf-8", newline="") as target_file:
        writer = csv.DictWriter(target_file, fieldnames=fields, lineterminator="\r\n")
        writer.writeheader()
        writer.writerows(rows)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "UPDATE products SET description = ? WHERE id = 'P0075'",
            (target["description"],))
        conn.commit()
    monkeypatch.setattr(pipeline_config, "DATA_DIR", data_dir)
    monkeypatch.setattr(pipeline_config, "PRODUCTS_CSV", csv_path)
    monkeypatch.setattr(pipeline_config, "DB_PATH", db_path)
    return csv_path, db_path


def _feature_rows(db_path: Path) -> list[tuple]:
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT * FROM product_features ORDER BY product_id").fetchall()


def _database_state(db_path: Path) -> tuple:
    with sqlite3.connect(db_path) as conn:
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


def test_readable_description_removes_only_replacement_glyphs():
    with pipeline_config.PRODUCTS_CSV.open(
            encoding="utf-8-sig", newline="") as source:
        description = next(
            row["description"] for row in csv.DictReader(source)
            if row["product_id"] == "P0075")
    description = _insert_replacement_glyphs(description)

    cleaned = repair_text_encoding.readable_description(description)
    assert "\ufffd" not in cleaned
    assert cleaned == " ".join(description.replace("\ufffd", " ").split())
    assert "Caractéristiques : prend en charge plusieurs formats musicaux, dont MP3 et APE" in cleaned
    assert "commandes à touches faciles à utiliser" in cleaned
    assert "Entrée : 5V 2A" in cleaned and "Sortie : 5V/2A" in cleaned
    assert "1000mAh" in cleaned and "Écran haute résolution de 300 x 480 pixels" in cleaned

    legacy_description = (
        "Delivery Timeline: ships from outside Australia. Features: Supports multiple "
        "music formats, including MP3 and APE. Easy to operate with key controls. "
        "Input: 5V 2A. Output: 5V/2A. Long-lasting battery capacity 1000mAh. "
        "High-resolution display with 300 x 480 pixels…")
    legacy_cleaned = repair_text_encoding.readable_description(
        legacy_description.replace("Long-lasting battery", "Long-lasting\ufffd battery", 1))
    assert "\ufffd" not in legacy_cleaned
    assert "Long-lasting battery capacity 1000mAh" in legacy_cleaned


def test_repair_is_idempotent_when_catalogue_is_already_clean(tmp_path, monkeypatch):
    csv_path, db_path = _copy_project_data(tmp_path, monkeypatch)
    with csv_path.open(encoding="utf-8-sig", newline="") as source:
        fields = next(csv.reader(source))
        source.seek(0)
        rows = list(csv.DictReader(source))
    target = next(row for row in rows if row["product_id"] == "P0075")
    target["description"] = " ".join(
        target["description"].replace("\ufffd", " ").split())
    with csv_path.open("w", encoding="utf-8", newline="") as target_file:
        writer = csv.DictWriter(target_file, fieldnames=fields, lineterminator="\r\n")
        writer.writeheader()
        writer.writerows(rows)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "UPDATE products SET description = ? WHERE id = 'P0075'",
            (target["description"],))
        conn.commit()
    before_csv, before_db = csv_path.read_bytes(), db_path.read_bytes()

    assert repair_text_encoding.main() == 0

    assert csv_path.read_bytes() == before_csv
    assert db_path.read_bytes() == before_db


def test_repair_keeps_catalogue_vectors_and_creates_exact_backup(tmp_path, monkeypatch):
    csv_path, db_path = _copy_project_data(tmp_path, monkeypatch)
    original_csv = csv_path.read_bytes()
    original_db = _database_state(db_path)
    features_before = _feature_rows(db_path)

    assert repair_text_encoding.main() == 0

    backup_dirs = list((csv_path.parent / "backups").glob("before_encoding_repair_*"))
    assert len(backup_dirs) == 1
    assert (backup_dirs[0] / csv_path.name).read_bytes() == original_csv
    assert _database_state(backup_dirs[0] / db_path.name) == original_db
    features_after = _feature_rows(db_path)
    assert features_after == features_before
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 500
        assert conn.execute("SELECT COUNT(*) FROM product_features").fetchone()[0] == 500
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute(
            "SELECT description FROM products WHERE id = 'P0075'").fetchone()[0].count("\ufffd") == 0

    with csv_path.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    assert len(rows) == 500
    assert sum(value.count("\ufffd") for row in rows for value in row.values()) == 0


def test_repair_restores_csv_and_database_exactly_on_post_write_failure(tmp_path, monkeypatch):
    csv_path, db_path = _copy_project_data(tmp_path, monkeypatch)
    original_csv = csv_path.read_bytes()
    original_db = _database_state(db_path)
    original_features = _feature_rows(db_path)
    snapshot = repair_text_encoding._database_snapshot
    calls = 0

    def fail_during_verification(conn):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("forced post-write verification failure")
        return snapshot(conn)

    monkeypatch.setattr(repair_text_encoding, "_database_snapshot", fail_during_verification)
    with pytest.raises(RuntimeError, match="forced post-write"):
        repair_text_encoding.main()

    assert csv_path.read_bytes() == original_csv
    assert _database_state(db_path) == original_db
    assert _feature_rows(db_path) == original_features
