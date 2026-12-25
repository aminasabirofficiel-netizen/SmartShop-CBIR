from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from pipeline import config as pipeline_config
from pipeline import create_database


def _query_rows(path: Path, query: str) -> list[tuple]:
    conn = sqlite3.connect(path)
    try:
        return conn.execute(query).fetchall()
    finally:
        conn.close()


def test_import_backs_up_database_and_preserves_feature_vectors(tmp_path, monkeypatch):
    source_db = pipeline_config.DB_PATH
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    db_path = data_dir / "smartshop.db"
    shutil.copy2(source_db, db_path)
    monkeypatch.setattr(pipeline_config, "DB_PATH", db_path)
    monkeypatch.setattr(pipeline_config, "PRODUCTS_CSV",
                        data_dir / "products.csv")
    monkeypatch.setattr(pipeline_config, "TEST_CSV",
                        data_dir / "test_images.csv")
    shutil.copy2(source_db.parent / "products.csv", pipeline_config.PRODUCTS_CSV)
    shutil.copy2(source_db.parent / "test_images.csv", pipeline_config.TEST_CSV)

    original_features = _query_rows(
        db_path,
        "SELECT product_id, model_name, dimension, vector, updated_at, "
        "image_sha256, model_signature FROM product_features ORDER BY product_id")

    assert create_database.main() == 0

    backups = list((data_dir / "backups").glob("smartshop-before-import-*.db"))
    assert len(backups) == 1
    assert _query_rows(
        backups[0],
        "SELECT product_id, model_name, dimension, vector, updated_at, "
        "image_sha256, model_signature FROM product_features ORDER BY product_id"
    ) == original_features
    assert _query_rows(
        db_path,
        "SELECT product_id, model_name, dimension, vector, updated_at, "
        "image_sha256, model_signature FROM product_features ORDER BY product_id"
    ) == original_features
    assert _query_rows(db_path, "PRAGMA integrity_check") == [("ok",)]
    assert _query_rows(db_path, "SELECT COUNT(*) FROM products") == [(500,)]
    assert _query_rows(db_path, "SELECT COUNT(*) FROM test_images") == [(50,)]
