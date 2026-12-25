"""API REST (JSON). Toutes les réponses : ``{"ok": true, ...}`` ou ``{"ok": false, "error": {...}}``."""
from __future__ import annotations

import importlib.util
import sqlite3

from flask import Blueprint, current_app, jsonify, request

from cbir import config as cbir_config

from ..errors import ApiError
from ..services import catalog_service as catalog
from ..services import search_service as search
from ..utils import params
from ..utils.uploads import temporary_upload

api_bp = Blueprint("api", __name__)


def _json(payload: dict, status: int = 200, no_store: bool = False):
    response = jsonify({"ok": True, **payload})
    response.status_code = status
    if no_store:
        response.headers["Cache-Control"] = "no-store"
    return response


def _catalog_filters(args) -> dict:
    min_price = params.get_float(args, "min_price", 0, 10_000_000)
    max_price = params.get_float(args, "max_price", 0, 10_000_000)
    if min_price is not None and max_price is not None and min_price > max_price:
        raise ApiError(400, "invalid_parameter", "Le prix minimum doit être inférieur ou égal au prix maximum.")
    return dict(q=params.get_text(args, "q"), category=params.get_slug(args, "category"),
                subcategory=params.get_slug(args, "subcategory"), brand=params.get_text(args, "brand"),
                min_price=min_price, max_price=max_price)


def _listing(args, *, require_query: bool = False) -> dict:
    filters = _catalog_filters(args)
    if require_query and not filters["q"]:
        raise ApiError(400, "missing_query", "Saisissez un texte de recherche (paramètre « q »).")
    cfg = current_app.config
    sort = params.get_choice(args, "sort", tuple(catalog.SORTS), "relevance")
    data = catalog.list_products(
        **filters, sort=sort, page=params.get_int(args, "page", 1, 1, 100_000),
        per_page=params.get_int(args, "per_page", cfg["DEFAULT_PER_PAGE"], 1, cfg["MAX_PER_PAGE"]))
    data["filters"] = {k: v for k, v in filters.items() if v is not None} | {"sort": sort}
    return data


# ------------------------------------------------------------------------------------ état
@api_bp.get("/health")
def health():
    """État du serveur et des ressources essentielles (base, vecteurs, images, TensorFlow)."""
    checks = {"database": False, "vectors_indexed": False, "images_dir": current_app.config["IMAGES_DIR"].is_dir(),
              "tensorflow_installed": importlib.util.find_spec("tensorflow") is not None}
    details: dict = {}
    try:
        counts = catalog.health_counts()
        details.update(counts)
        checks["database"] = counts["products"] > 0
        checks["vectors_indexed"] = counts["vectors"] > 0 and counts["vectors"] == counts["products"]
    except (sqlite3.Error, OSError):
        current_app.logger.exception("Health: base inaccessible")
    from cbir import features, search as cbir_search
    details["model_loaded"] = getattr(features, "_extractor", None) is not None
    details["index_loaded"] = bool(getattr(cbir_search, "_cache", {}))
    details["model"] = f"{cbir_config.MODEL_NAME} ({cbir_config.WEIGHTS})"
    details["feature_dimension"] = cbir_config.FEATURE_DIM
    essential = checks["database"] and checks["vectors_indexed"] and checks["images_dir"]
    status = 200 if essential else 503
    return jsonify({"ok": essential, "status": "ok" if essential else "degraded",
                    "checks": checks, "details": details}), status


# ------------------------------------------------------------------------------------ catalogue
@api_bp.get("/products")
def products():
    """Liste paginée : q, category, subcategory, brand, min_price, max_price, sort, page, per_page."""
    return _json(_listing(request.args))


@api_bp.get("/products/random")
def products_random():
    """Produits suggérés, tirés au hasard et répartis sur plusieurs catégories (jamais mis en cache)."""
    count = params.get_int(request.args, "count", current_app.config["RANDOM_DEFAULT"], 1,
                           current_app.config["RANDOM_MAX"])
    return _json({"items": catalog.random_products(count)}, no_store=True)


@api_bp.get("/products/<product_id>")
def product_detail(product_id: str):
    product = catalog.get_product(product_id)
    if product is None:
        raise ApiError(404, "product_not_found", "Ce produit n'existe pas.")
    product.pop("image_path", None)
    return _json({"product": product, "related": catalog.related_products(
        catalog.get_product(product_id), limit=params.get_int(request.args, "related", 8, 0, 24))})


@api_bp.get("/products/<product_id>/similar")
def product_similar(product_id: str):
    """Recherche CBIR à partir de l'image d'un produit du catalogue (le produit lui-même est exclu)."""
    top_k = params.get_int(request.args, "top_k", current_app.config["DEFAULT_TOP_K"], 1,
                           current_app.config["MAX_TOP_K_API"])
    min_sim = params.get_float(request.args, "min_similarity", -1.0, 1.0)
    result = search.similar_to_catalog_product(product_id, top_k=top_k, min_similarity=min_sim)
    if result is None:
        raise ApiError(404, "product_not_found", "Ce produit ou son image est introuvable.")
    return _json(result)


@api_bp.get("/categories")
def categories():
    return _json(catalog.list_categories())


@api_bp.get("/brands")
def brands():
    limit = params.get_int(request.args, "limit", 40, 1, 200)
    return _json({"brands": catalog.list_brands(params.get_slug(request.args, "category"), limit)})


# ------------------------------------------------------------------------------------ recherches
@api_bp.get("/search/text")
def search_text():
    """Recherche textuelle (nom, marque, catégorie, sous-catégorie, description) ; paramètre q obligatoire."""
    return _json(_listing(request.args, require_query=True))


@api_bp.post("/search/image")
def search_image():
    """Recherche visuelle CBIR. multipart/form-data : image (fichier) ; optionnels : top_k, min_similarity,
    q / category / subcategory (recherche combinée : le texte filtre, l'image classe)."""
    form = request.form
    top_k = params.get_int(form, "top_k", current_app.config["DEFAULT_TOP_K"], 1, current_app.config["MAX_TOP_K_API"])
    min_sim = params.get_float(form, "min_similarity", -1.0, 1.0)
    text = {"q": params.get_text(form, "q"), "category": params.get_slug(form, "category"),
            "subcategory": params.get_slug(form, "subcategory")}
    with temporary_upload(request.files.get("image")) as path:     # fichier supprimé quoi qu'il arrive
        if any(text.values()):
            ids = catalog.matching_product_ids(**text)
            result = search.combined_search(path, candidate_ids=ids, top_k=top_k, min_similarity=min_sim)
            result["text_filters"] = {k: v for k, v in text.items() if v}
        else:
            result = search.visual_search(path, top_k=top_k, min_similarity=min_sim)
    return _json(result, no_store=True)


@api_bp.errorhandler(404)
def _api_404(_exc):
    raise ApiError(404, "not_found", "Cette ressource n'existe pas.")
