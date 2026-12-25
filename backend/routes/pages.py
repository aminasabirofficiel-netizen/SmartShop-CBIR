"""Pages HTML (Jinja2) et service des images du catalogue."""
from __future__ import annotations

import json

from flask import Blueprint, abort, current_app, render_template, request, send_from_directory

from ..services import catalog_service as catalog

pages_bp = Blueprint("pages", __name__)


def _load_evaluation() -> dict | None:
    """Résultats RÉELS de l'évaluation de la partie 1 (data/reports/cbir_evaluation), s'ils existent."""
    path = current_app.config["DATA_DIR"] / "reports" / "cbir_evaluation" / "evaluation_report.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("overall")
    except (OSError, ValueError):
        return None


@pages_bp.get("/")
def index():
    return render_template("index.html", data=catalog.list_categories())


@pages_bp.get("/catalogue")
def catalogue():
    return render_template("catalogue.html", data=catalog.list_categories())


@pages_bp.get("/produit/<product_id>")
def product(product_id: str):
    item = catalog.get_product(product_id)
    if item is None:
        abort(404)
    return render_template("product.html", product=item)


@pages_bp.get("/recherche-image")
def image_search():
    source = catalog.get_product(request.args.get("product", "")) if request.args.get("product") else None
    return render_template("search.html", data=catalog.list_categories(), source=source)


@pages_bp.get("/a-propos")
def about():
    return render_template("about.html", data=catalog.list_categories(), evaluation=_load_evaluation())


@pages_bp.get("/images/<path:filename>")
def catalog_image(filename: str):
    """Images du dataset (data/images/…). ``send_from_directory`` interdit toute sortie du dossier."""
    return send_from_directory(current_app.config["IMAGES_DIR"], filename, max_age=3600)
