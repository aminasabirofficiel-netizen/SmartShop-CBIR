"""Tests d'intégration RÉELS : vrai moteur CBIR, vrai MobileNetV2, vrais vecteurs de la base.
Ignorés automatiquement si TensorFlow ou les poids ImageNet ne sont pas disponibles (1er lancement hors ligne).
Lancer : pytest -m integration -v"""
from __future__ import annotations

import io
import sqlite3

import pytest

from backend import config as web_config

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def engine_ready():
    pytest.importorskip("tensorflow")
    from cbir.errors import ModelLoadError
    from cbir.features import get_extractor
    try:
        get_extractor()
    except ModelLoadError as exc:
        pytest.skip(f"MobileNetV2 indisponible (poids non téléchargeables ?) : {exc}")


def _test_images():
    conn = sqlite3.connect(f"{web_config.DB_PATH.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return conn.execute("SELECT t.id, t.image_path, c.slug FROM test_images t "
                            "JOIN categories c ON c.id = t.category_id ORDER BY t.id").fetchall()
    finally:
        conn.close()


def _post_file(client, path):
    data = path.read_bytes()
    return client.post("/api/search/image", data={"image": (io.BytesIO(data), path.name)},
                       content_type="multipart/form-data")


def _check_ranking(body):
    sims = [r["similarity"] for r in body["results"]]
    assert sims == sorted(sims, reverse=True)
    assert len({r["product_id"] for r in body["results"]}) == len(body["results"])
    assert [r["rank"] for r in body["results"]] == list(range(1, len(sims) + 1))


def test_catalog_image_is_its_own_top1(engine_ready, client):
    path = web_config.DATA_DIR / "images/catalog/electronique/smartphones/P0001.jpg"
    body = _post_file(client, path).get_json()
    assert body["ok"] and body["count"] == 10
    assert body["results"][0]["product_id"] == "P0001" and body["results"][0]["similarity"] > 0.99
    _check_ranking(body)


@pytest.mark.parametrize("category", ["electronique", "mode", "beaute", "maison", "jouets"])
def test_all_test_images_of_a_category(engine_ready, client, category):
    rows = [r for r in _test_images() if r[2] == category]
    assert len(rows) == 10
    hits = 0
    for _tid, image_path, _slug in rows:
        body = _post_file(client, web_config.DATA_DIR / image_path).get_json()
        assert body["ok"] and body["count"] == 10
        _check_ranking(body)
        hits += body["results"][0]["category_slug"] == category
    print(f"{category}: top-1 de la bonne catégorie pour {hits}/10 requêtes")   # indicatif, pas un seuil de réussite


def test_threshold_without_relevant_result(engine_ready, client):
    _tid, image_path, _ = _test_images()[0]
    body = client.post("/api/search/image", data={"image": (io.BytesIO((web_config.DATA_DIR / image_path).read_bytes()), "t.jpg"),
                                                  "min_similarity": "0.99999"}, content_type="multipart/form-data").get_json()
    assert body["ok"] and body["count"] == 0 and body["message"]


def test_combined_real_model(engine_ready, client):
    _tid, image_path, _ = [r for r in _test_images() if r[2] == "electronique"][0]
    data = (web_config.DATA_DIR / image_path).read_bytes()
    body = client.post("/api/search/image", data={"image": (io.BytesIO(data), "t.jpg"), "category": "electronique"},
                       content_type="multipart/form-data").get_json()
    assert body["ok"] and body["mode"] == "combined" and {r["category_slug"] for r in body["results"]} == {"electronique"}
    _check_ranking(body)


def test_similar_to_product_real(engine_ready, client):
    body = client.get("/api/products/P0001/similar").get_json()
    assert body["ok"] and body["count"] == 10 and "P0001" not in [r["product_id"] for r in body["results"]]
    _check_ranking(body)
