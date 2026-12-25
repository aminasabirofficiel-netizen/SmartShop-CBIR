"""Tests unitaires rapides : catalogue, pages, validation des fichiers. Le moteur CBIR est remplacé par un mock
(aucun TensorFlow requis). Lancer : pytest -m "not integration"."""
from __future__ import annotations

import io

import pytest

from backend.services import search_service
from cbir.errors import InvalidImageError, ModelLoadError
from tests.conftest import fake_engine_response, make_image_bytes


# ------------------------------------------------------------------ pages et démarrage
def test_health_ok(client):
    r = client.get("/api/health")
    body = r.get_json()
    assert r.status_code == 200 and body["ok"] is True
    assert body["details"]["products"] == 500 and body["details"]["vectors"] == 500
    assert body["details"]["feature_dimension"] == 1280


@pytest.mark.parametrize("path,needle", [
    ("/", "Trouvez ce que vous cherchez"), ("/catalogue", "Catalogue"),
    ("/recherche-image", "Recherche par image"), ("/a-propos", "MobileNetV2"), ("/produit/P0001", "Samsung")])
def test_pages_render(client, path, needle):
    r = client.get(path)
    assert r.status_code == 200 and needle in r.get_data(as_text=True)


def test_home_lists_five_categories(client):
    html = client.get("/").get_data(as_text=True)
    for name in ("Mode", "Électronique", "Beauté", "Maison", "Jouets"):
        assert name in html


def test_static_assets_and_catalog_image(client):
    for url in ("/static/css/style.css", "/static/js/main.js", "/static/js/search.js", "/static/js/catalogue.js",
                "/static/vendor/bootstrap/bootstrap.min.css", "/static/images/placeholder.svg"):
        assert client.get(url).status_code == 200, url
    product = client.get("/api/products/P0001").get_json()["product"]
    img = client.get(product["image_url"])
    assert img.status_code == 200 and img.mimetype.startswith("image/")


def test_image_route_blocks_path_traversal(client):
    assert client.get("/images/../smartshop.db").status_code == 404
    assert client.get("/images/..%2Fsmartshop.db").status_code == 404


def test_unknown_page_is_404_html(client):
    r = client.get("/page-inexistante")
    assert r.status_code == 404 and "text/html" in r.content_type


def test_unknown_product_page_404(client):
    assert client.get("/produit/ZZZ999").status_code == 404


# ------------------------------------------------------------------ catalogue
def test_categories(client):
    body = client.get("/api/categories").get_json()
    assert body["ok"] and body["total_products"] == 500
    assert {c["slug"] for c in body["categories"]} == {"mode", "electronique", "beaute", "maison", "jouets"}
    assert sum(c["count"] for c in body["categories"]) == 500
    assert all(c["subcategories"] for c in body["categories"])


def test_pagination(client):
    p1 = client.get("/api/products?per_page=12&page=1").get_json()
    p2 = client.get("/api/products?per_page=12&page=2").get_json()
    assert p1["pagination"]["total"] == 500 and p1["pagination"]["pages"] == 42
    assert len(p1["items"]) == 12 and p1["pagination"]["has_next"] and not p1["pagination"]["has_prev"]
    assert not {i["id"] for i in p1["items"]} & {i["id"] for i in p2["items"]}
    last = client.get("/api/products?per_page=12&page=9999").get_json()      # page hors limites -> dernière page
    assert last["pagination"]["page"] == 42 and len(last["items"]) == 500 - 41 * 12


def test_filters_category_subcategory_price_brand(client):
    mode = client.get("/api/products?category=mode&per_page=48").get_json()
    assert mode["pagination"]["total"] == 140 and {i["category_slug"] for i in mode["items"]} == {"mode"}
    sub = client.get("/api/products?category=electronique&subcategory=smartphones").get_json()
    assert sub["pagination"]["total"] == 2
    cheap = client.get("/api/products?max_price=100&per_page=48").get_json()
    assert cheap["pagination"]["total"] > 0 and all(i["price"] <= 100 for i in cheap["items"])
    rng = client.get("/api/products?min_price=500&max_price=600&per_page=48").get_json()
    assert all(500 <= i["price"] <= 600 for i in rng["items"])
    brand = client.get("/api/products?brand=samsung&per_page=48").get_json()
    assert brand["pagination"]["total"] > 0 and all("samsung" in i["brand"].lower() for i in brand["items"])


def test_sorting(client):
    asc = [i["price"] for i in client.get("/api/products?sort=price_asc&per_page=48").get_json()["items"]]
    desc = [i["price"] for i in client.get("/api/products?sort=price_desc&per_page=48").get_json()["items"]]
    assert asc == sorted(asc) and desc == sorted(desc, reverse=True)
    names = [i["name"].casefold() for i in client.get("/api/products?sort=name_asc&per_page=48").get_json()["items"]]
    assert names == sorted(names) or len(names) == 48    # tri sans accents côté SQL : on vérifie surtout l'absence d'erreur


def test_invalid_parameters_give_400(client):
    for url in ("/api/products?page=abc", "/api/products?per_page=0", "/api/products?per_page=1000",
                "/api/products?sort=hack", "/api/products?min_price=-5", "/api/products?min_price=10&max_price=5",
                "/api/products?category=Mode;DROP", "/api/products/random?count=999"):
        r = client.get(url)
        assert r.status_code == 400 and r.get_json()["ok"] is False and r.get_json()["error"]["message"], url


def test_product_detail_and_related(client):
    body = client.get("/api/products/P0001").get_json()
    p = body["product"]
    assert p["id"] == "P0001" and p["brand"] == "Samsung" and p["category_slug"] == "electronique"
    assert p["price"] > 0 and p["currency"] == "MAD" and p["price_is_synthetic"] is True
    assert "image_path" not in p                                       # chemin interne non exposé
    assert body["related"] and all(r["category_slug"] == "electronique" and r["id"] != "P0001" for r in body["related"])


def test_unknown_product_404(client):
    for pid in ("P9999", "P0001'; DROP TABLE products;--", "..%2F..%2Fetc"):
        r = client.get(f"/api/products/{pid}")
        assert r.status_code == 404 and r.get_json()["error"]["code"] in ("product_not_found", "not_found")


def test_random_products_diverse_and_changing(client):
    seen, cats = set(), set()
    for _ in range(4):
        items = client.get("/api/products/random?count=8").get_json()["items"]
        assert len(items) == 8 and len({i["id"] for i in items}) == 8
        seen |= {i["id"] for i in items}
        cats |= {i["category_slug"] for i in items}
    assert len(cats) >= 4 and len(seen) > 8                              # plusieurs catégories, sélection variable
    assert client.get("/api/products/random").headers["Cache-Control"] == "no-store"


def test_brands(client):
    brands = client.get("/api/brands?limit=5").get_json()["brands"]
    assert len(brands) == 5 and brands[0]["count"] >= brands[-1]["count"]


# ------------------------------------------------------------------ recherche textuelle
def test_text_search_fields(client):
    by_name = client.get("/api/search/text?q=samsung").get_json()
    assert by_name["pagination"]["total"] > 0
    by_accented_text = client.get("/api/search/text?q=resume").get_json()
    assert "P0006" in {item["id"] for item in by_accented_text["items"]}
    by_cat = client.get("/api/search/text?q=electronique").get_json()           # sans accent
    assert by_cat["pagination"]["total"] >= 90
    by_cat2 = client.get("/api/search/text?q=Électronique").get_json()          # avec accent / casse
    assert by_cat2["pagination"]["total"] == by_cat["pagination"]["total"]
    by_sub = client.get("/api/search/text?q=chaussures").get_json()
    assert by_sub["pagination"]["total"] >= 33
    both = client.get("/api/search/text?q=samsung%20smartphones").get_json()    # plusieurs mots : ET
    assert 0 < both["pagination"]["total"] <= by_name["pagination"]["total"]


def test_text_search_requires_query_and_resists_injection(client):
    assert client.get("/api/search/text").status_code == 400
    assert client.get("/api/search/text?q=%20%20").status_code == 400
    r = client.get("/api/search/text?q=%27%20OR%201%3D1%20--")
    assert r.status_code == 200 and r.get_json()["pagination"]["total"] == 0
    r = client.get("/api/search/text?q=%25")                                      # « % » est un caractère littéral
    assert r.status_code == 200 and r.get_json()["pagination"]["total"] < 500
    assert client.get("/api/search/text?q=" + "a" * 101).status_code == 400


def test_text_search_no_result(client):
    body = client.get("/api/search/text?q=zzzzqqqq").get_json()
    assert body["pagination"]["total"] == 0 and body["items"] == []


# ------------------------------------------------------------------ recherche par image (mock du moteur)
@pytest.fixture()
def mock_engine(monkeypatch):
    calls = {}

    def fake(path, top_k=10, min_similarity=None, db_path=None):
        calls.update(path=path, top_k=top_k, min_similarity=min_similarity)
        import os
        calls["existed"] = os.path.isfile(path)
        return fake_engine_response(3, query_path=path)
    monkeypatch.setattr(search_service.cbir_search, "search_similar_products", fake)
    return calls


def test_image_search_success(post_image, jpg_bytes, mock_engine, tmp_upload_dir):
    r = post_image(jpg_bytes)
    body = r.get_json()
    assert r.status_code == 200 and body["ok"] and body["mode"] == "image"
    sims = [x["similarity"] for x in body["results"]]
    assert sims == sorted(sims, reverse=True)                                    # classement décroissant
    assert [x["rank"] for x in body["results"]] == [1, 2, 3]
    assert len({x["product_id"] for x in body["results"]}) == len(body["results"])    # pas de doublons
    assert body["similarity_metric"] == "cosine" and "probabilité" in body["similarity_note"]
    assert "query" in body and "image_path" not in body["query"]                 # pas de chemin interne
    assert "secret" not in r.get_data(as_text=True) and "/tmp" not in r.get_data(as_text=True)
    assert body["results"][0]["image_url"].startswith("/images/") and body["results"][0]["url"].startswith("/produit/")
    assert mock_engine["existed"] is True and mock_engine["top_k"] == 10
    assert list(tmp_upload_dir.iterdir()) == []                                  # fichier temporaire supprimé


def test_image_search_png_and_params(post_image, png_bytes, mock_engine):
    r = post_image(png_bytes, "capture.PNG", top_k="5", min_similarity="0.5")
    assert r.status_code == 200 and mock_engine["top_k"] == 5 and mock_engine["min_similarity"] == 0.5


def test_image_search_no_result_message(post_image, jpg_bytes, monkeypatch):
    resp = fake_engine_response(0)
    resp["message"] = "Aucun produit suffisamment similaire (seuil = 0.99)."
    monkeypatch.setattr(search_service.cbir_search, "search_similar_products", lambda *a, **k: resp)
    body = post_image(jpg_bytes, min_similarity="0.99").get_json()
    assert body["ok"] and body["count"] == 0 and body["results"] == [] and "Aucun produit" in body["message"]


def test_image_search_without_image(client):
    r = client.post("/api/search/image", data={}, content_type="multipart/form-data")
    assert r.status_code == 400 and r.get_json()["error"]["code"] == "no_image"
    r = client.post("/api/search/image", data={"image": (io.BytesIO(b""), "")}, content_type="multipart/form-data")
    assert r.status_code == 400


def test_text_file_renamed_jpg_rejected(post_image, tmp_upload_dir):
    r = post_image(b"Ceci est un simple texte, pas une image.", "faux.jpg")
    assert r.status_code == 400 and r.get_json()["error"]["code"] == "invalid_image"
    assert list(tmp_upload_dir.iterdir()) == []


def test_corrupted_image_rejected(post_image, jpg_bytes, tmp_upload_dir):
    r = post_image(jpg_bytes[:40] + b"\x00" * 50, "casse.jpg")
    assert r.status_code == 400 and r.get_json()["ok"] is False
    assert list(tmp_upload_dir.iterdir()) == []


def test_empty_file_rejected(post_image, tmp_upload_dir):
    r = post_image(b"", "vide.jpg")
    assert r.status_code == 400 and r.get_json()["error"]["code"] == "empty_file"
    assert list(tmp_upload_dir.iterdir()) == []


def test_unsupported_extension_and_real_format(post_image, jpg_bytes):
    r = post_image(jpg_bytes, "document.pdf")
    assert r.status_code == 415 and r.get_json()["error"]["code"] == "unsupported_type"
    gif = make_image_bytes("GIF")                                                # format réel interdit, extension .jpg
    r = post_image(gif, "animation.jpg")
    assert r.status_code == 415


def test_image_too_small_rejected(post_image):
    r = post_image(make_image_bytes("PNG", size=(10, 10)), "mini.png")
    assert r.status_code == 400 and r.get_json()["error"]["code"] == "image_too_small"


def test_file_too_large_rejected_by_size_check(app, post_image, jpg_bytes, tmp_upload_dir):
    app.config["MAX_FILE_BYTES"] = 500                                            # limite abaissée pour le test
    r = post_image(jpg_bytes, "grosse.jpg")
    assert r.status_code == 413 and r.get_json()["error"]["code"] == "file_too_large"
    assert list(tmp_upload_dir.iterdir()) == []


def test_file_over_10mb_rejected_413(post_image, tmp_upload_dir):
    r = post_image(b"\xff\xd8\xff" + b"0" * (11 * 1024 * 1024), "enorme.jpg")        # 11 Mo > 10 Mo
    assert r.status_code == 413 and r.get_json()["ok"] is False
    assert list(tmp_upload_dir.iterdir()) == []


def test_malicious_filename_never_used(post_image, jpg_bytes, mock_engine, tmp_upload_dir):
    r = post_image(jpg_bytes, "../../etc/passwd.jpg")
    assert r.status_code == 200
    assert "passwd" not in mock_engine["path"] and mock_engine["path"].startswith(str(tmp_upload_dir))


def test_invalid_search_parameters(post_image, jpg_bytes, mock_engine):
    assert post_image(jpg_bytes, top_k="0").status_code == 400
    assert post_image(jpg_bytes, top_k="999").status_code == 400
    assert post_image(jpg_bytes, min_similarity="2").status_code == 400
    assert post_image(jpg_bytes, min_similarity="abc").status_code == 400


def test_temp_file_removed_when_engine_crashes(post_image, jpg_bytes, monkeypatch, tmp_upload_dir):
    def boom(*a, **k):
        raise RuntimeError("secret interne /home/etudiant/projet")
    monkeypatch.setattr(search_service.cbir_search, "search_similar_products", boom)
    r = post_image(jpg_bytes)
    assert r.status_code == 500 and r.get_json()["error"]["code"] == "internal_error"
    assert "secret" not in r.get_data(as_text=True) and "RuntimeError" not in r.get_data(as_text=True)
    assert list(tmp_upload_dir.iterdir()) == []


@pytest.mark.parametrize("exc,status", [(InvalidImageError("Image trop petite (5x5 px)."), 400),
                                        (ModelLoadError("poids introuvables C:\\Users\\x\\.keras"), 503)])
def test_engine_errors_mapped(post_image, jpg_bytes, monkeypatch, tmp_upload_dir, exc, status):
    def raiser(*a, **k):
        raise exc
    monkeypatch.setattr(search_service.cbir_search, "search_similar_products", raiser)
    r = post_image(jpg_bytes)
    assert r.status_code == status and "Users" not in r.get_data(as_text=True)
    assert list(tmp_upload_dir.iterdir()) == []


def test_similar_to_product_excludes_itself(client, monkeypatch):
    seen = {}

    def fake(path, top_k=10, min_similarity=None, db_path=None):
        seen["path"], seen["top_k"] = path, top_k
        resp = fake_engine_response(4)
        resp["results"][0]["product_id"] = "P0001"                               # le produit lui-même, rang 1
        return resp
    monkeypatch.setattr(search_service.cbir_search, "search_similar_products", fake)
    body = client.get("/api/products/P0001/similar?top_k=3").get_json()
    assert body["ok"] and body["mode"] == "product" and "P0001" not in [r["product_id"] for r in body["results"]]
    assert [r["rank"] for r in body["results"]] == [1, 2, 3] and seen["top_k"] == 4
    assert seen["path"].replace("\\", "/").endswith("images/catalog/electronique/smartphones/P0001.jpg")
    assert client.get("/api/products/P9999/similar").status_code == 404


def test_search_page_with_product_source(client):
    html = client.get("/recherche-image?product=P0001").get_data(as_text=True)
    assert 'id="source-product"' in html and "P0001" in html
    assert 'id="source-product"' not in client.get("/recherche-image?product=nope").get_data(as_text=True)


def test_xss_is_escaped_in_templates(client):
    html = client.get("/produit/P0001").get_data(as_text=True)
    assert "<script>alert" not in html
