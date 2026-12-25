"""Fixtures communes. La base ORIGINALE n'est jamais modifiée : l'application de test travaille sur une
COPIE temporaire, et un test final vérifie l'empreinte SHA-256 de data/smartshop.db."""
from __future__ import annotations

import hashlib
import io
import shutil
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cbir.search import SCORE_NOTE                  # noqa: E402
from backend import create_app                     # noqa: E402
from backend import config as web_config           # noqa: E402

ORIGINAL_DB = web_config.DB_PATH


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="session", autouse=True)
def original_db_untouched():
    before = _sha(ORIGINAL_DB)
    yield
    assert _sha(ORIGINAL_DB) == before, "data/smartshop.db a été modifiée par les tests !"


@pytest.fixture()
def tmp_upload_dir(tmp_path):
    d = tmp_path / "uploads"
    d.mkdir()
    return d


@pytest.fixture()
def app(tmp_path, tmp_upload_dir):
    db_copy = tmp_path / "smartshop.db"
    shutil.copy2(ORIGINAL_DB, db_copy)
    return create_app({"TESTING": True, "DB_PATH": db_copy, "UPLOAD_TMP_DIR": tmp_upload_dir, "LOG_DIR": None})


@pytest.fixture()
def client(app):
    return app.test_client()


def make_image_bytes(fmt="JPEG", size=(240, 200), color=(200, 40, 40)) -> bytes:
    img = Image.new("RGB", size, color)
    for x in range(0, size[0], 8):                  # un peu de contenu pour avoir une vraie image
        for y in range(0, size[1], 8):
            img.putpixel((x, y), (x % 256, y % 256, 128))
    buf = io.BytesIO()
    img.save(buf, fmt)
    return buf.getvalue()


@pytest.fixture()
def jpg_bytes():
    return make_image_bytes("JPEG")


@pytest.fixture()
def png_bytes():
    return make_image_bytes("PNG")


def upload(client, data: bytes, filename="photo.jpg", **fields):
    payload = {"image": (io.BytesIO(data), filename), **fields}
    return client.post("/api/search/image", data=payload, content_type="multipart/form-data")


@pytest.fixture()
def post_image(client):
    return lambda data, filename="photo.jpg", **fields: upload(client, data, filename, **fields)


def fake_engine_response(n=3, query_path="/tmp/secret/x.jpg"):
    """Réponse factice au format exact de cbir.search.search_similar_products."""
    results = [{"product_id": f"P{i:04d}", "name": f"Produit {i}", "brand": "Marque", "category": "Mode",
                "category_slug": "mode", "subcategory": "Sacs", "subcategory_slug": "sacs", "price": 100.0 + i,
                "currency": "MAD", "image_path": f"images/catalog/mode/sacs/P{i:04d}.jpg", "rank": i,
                "similarity": round(0.9 - 0.1 * (i - 1), 6)} for i in range(1, n + 1)]
    return {"query": {"image_path": query_path, "width": 240, "height": 200}, "results": results, "count": n,
            "top_k": 10, "min_similarity": None, "n_catalog": 500, "n_above_threshold": 500,
            "max_similarity_in_catalog": 0.9, "message": None, "similarity_metric": "cosine",
            "similarity_note": SCORE_NOTE,
            "timings_ms": {"load_preprocess": 1.0, "feature_extraction": 2.0, "ranking": 0.1, "total": 3.1,
                           "model_load": 0.0}}
