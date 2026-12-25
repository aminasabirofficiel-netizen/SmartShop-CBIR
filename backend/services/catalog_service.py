"""Accès en LECTURE SEULE à la base SQLite existante (produits, catégories, suggestions).

* Connexion ouverte en mode ``ro`` : l'application web ne peut jamais modifier ``smartshop.db``.
* Toutes les requêtes sont paramétrées (``?``) : aucune valeur utilisateur n'est concaténée au SQL.
  Seuls des fragments SQL écrits dans ce fichier (ex. ``ORDER BY``) sont assemblés, à partir de listes blanches.
* Chaque connexion est fermée dans un ``finally`` (``contextlib.closing``).
"""
from __future__ import annotations

import contextlib
import re
import sqlite3
import unicodedata
from pathlib import Path
from typing import Iterator

from flask import current_app

from cbir import config as cbir_config

SORTS = {
    "relevance": "p.id ASC",
    "price_asc": "p.price ASC, p.id ASC",
    "price_desc": "p.price DESC, p.id ASC",
    "name_asc": "fold(p.name) ASC, p.id ASC",
    "name_desc": "fold(p.name) DESC, p.id ASC",
}
PRODUCT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")

_BASE_SELECT = """
SELECT p.id, p.name, p.description, p.brand, p.price, p.currency, p.price_is_synthetic, p.image_path,
       c.slug AS category_slug, c.name AS category, sc.slug AS subcategory_slug, sc.name AS subcategory
FROM products p
JOIN categories c ON c.id = p.category_id
JOIN subcategories sc ON sc.id = p.subcategory_id
"""


def fold(text) -> str:
    """Minuscules sans accents : « Électronique » et « electronique » deviennent identiques."""
    if text is None:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text).casefold())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


@contextlib.contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    path: Path = Path(current_app.config["DB_PATH"])
    if not path.is_file():
        raise sqlite3.OperationalError("base introuvable")
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.create_function("fold", 1, fold, deterministic=True)
    try:
        yield conn
    finally:
        conn.close()


# --------------------------------------------------------------------------- sérialisation
def image_url(image_path: str) -> str:
    """``images/catalog/...`` (relatif à data/) -> URL servie par Flask (``/images/catalog/...``)."""
    return "/" + image_path.lstrip("/")


def _preview(text: str, limit: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def row_to_product(row: sqlite3.Row, full: bool = False) -> dict:
    limit = current_app.config["DESCRIPTION_PREVIEW_CHARS"]
    desc = " ".join((row["description"] or "").split())
    return {
        "id": row["id"], "name": row["name"], "brand": row["brand"],
        "category": row["category"], "category_slug": row["category_slug"],
        "subcategory": row["subcategory"], "subcategory_slug": row["subcategory_slug"],
        "price": row["price"], "currency": row["currency"],
        "price_is_synthetic": bool(row["price_is_synthetic"]),
        "image_url": image_url(row["image_path"]),
        "description": desc if full else _preview(desc, limit),
        "url": f"/produit/{row['id']}",
    }


# --------------------------------------------------------------------------- filtres
def _like(text: str) -> str:
    """Motif LIKE « contient » : %, _ et \\ saisis par l'utilisateur sont échappés (ESCAPE '\\')."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _where(q=None, category=None, subcategory=None, brand=None, min_price=None, max_price=None):
    """Construit (clause WHERE, paramètres). Les mots du texte sont combinés par ET."""
    clauses, params = [], []
    for token in fold(q).split():
        like = _like(token)
        clauses.append("(fold(p.name) LIKE ? ESCAPE '\\' OR fold(p.brand) LIKE ? ESCAPE '\\' "
                       "OR fold(c.name) LIKE ? ESCAPE '\\' OR fold(sc.name) LIKE ? ESCAPE '\\' "
                       "OR fold(p.description) LIKE ? ESCAPE '\\')")
        params += [like] * 5
    if category:
        clauses.append("c.slug = ?"); params.append(category)
    if subcategory:
        clauses.append("sc.slug = ?"); params.append(subcategory)
    if brand:
        clauses.append("fold(p.brand) LIKE ? ESCAPE '\\'")
        params.append(_like(fold(brand)))
    if min_price is not None:
        clauses.append("p.price >= ?"); params.append(min_price)
    if max_price is not None:
        clauses.append("p.price <= ?"); params.append(max_price)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def list_products(*, q=None, category=None, subcategory=None, brand=None, min_price=None, max_price=None,
                  sort="relevance", page=1, per_page=12) -> dict:
    where, params = _where(q, category, subcategory, brand, min_price, max_price)
    order = SORTS[sort]                                    # sort a été validé par la route (liste blanche)
    with connection() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM products p JOIN categories c ON c.id = p.category_id "
                             f"JOIN subcategories sc ON sc.id = p.subcategory_id{where}", params).fetchone()[0]
        pages = max(1, -(-total // per_page))
        page = min(max(1, page), pages)
        rows = conn.execute(f"{_BASE_SELECT}{where} ORDER BY {order} LIMIT ? OFFSET ?",
                            params + [per_page, (page - 1) * per_page]).fetchall()
    return {"items": [row_to_product(r) for r in rows],
            "pagination": {"page": page, "per_page": per_page, "total": total, "pages": pages,
                           "has_prev": page > 1, "has_next": page < pages}}


def matching_product_ids(*, q=None, category=None, subcategory=None, brand=None) -> set[str]:
    """Identifiants des produits qui satisfont les critères textuels (filtre de la recherche combinée)."""
    where, params = _where(q, category, subcategory, brand)
    with connection() as conn:
        rows = conn.execute(f"SELECT p.id FROM products p JOIN categories c ON c.id = p.category_id "
                            f"JOIN subcategories sc ON sc.id = p.subcategory_id{where}", params).fetchall()
    return {r["id"] for r in rows}


# --------------------------------------------------------------------------- fiches et suggestions
def get_product(product_id: str) -> dict | None:
    if not PRODUCT_ID_RE.match(product_id or ""):
        return None
    with connection() as conn:
        row = conn.execute(f"{_BASE_SELECT} WHERE p.id = ?", (product_id,)).fetchone()
        if row is None:
            return None
        product = row_to_product(row, full=True)
        product["image_path"] = row["image_path"]          # relatif à data/ (usage interne : requête CBIR)
        return product


def get_product_image_file(product_id: str) -> Path | None:
    """Fichier image d'un produit du catalogue, uniquement s'il est bien sous data/images/."""
    product = get_product(product_id)
    if product is None:
        return None
    images_dir = Path(current_app.config["IMAGES_DIR"]).resolve()
    candidate = (Path(current_app.config["DATA_DIR"]) / product["image_path"]).resolve()
    if not candidate.is_file() or not candidate.is_relative_to(images_dir):
        return None
    return candidate


def related_products(product: dict, limit: int = 8) -> list[dict]:
    """Même sous-catégorie d'abord, puis même catégorie (ordre aléatoire à l'intérieur de chaque groupe)."""
    with connection() as conn:
        rows = conn.execute(
            f"{_BASE_SELECT} WHERE c.slug = ? AND p.id <> ? "
            "ORDER BY (sc.slug = ?) DESC, RANDOM() LIMIT ?",
            (product["category_slug"], product["id"], product["subcategory_slug"], limit)).fetchall()
    return [row_to_product(r) for r in rows]


def random_products(count: int = 8) -> list[dict]:
    """Sélection aléatoire répartie sur toutes les catégories (au moins ⌈count/5⌉ par catégorie)."""
    with connection() as conn:
        cat_ids = [r[0] for r in conn.execute("SELECT id FROM categories ORDER BY id")]
        if not cat_ids:
            return []
        per_cat = -(-count // len(cat_ids))
        picked: list[sqlite3.Row] = []
        for cid in cat_ids:
            picked += conn.execute(f"{_BASE_SELECT} WHERE p.category_id = ? ORDER BY RANDOM() LIMIT ?",
                                   (cid, per_cat)).fetchall()
    import random
    random.shuffle(picked)
    return [row_to_product(r) for r in picked[:count]]


# --------------------------------------------------------------------------- catégories / marques
def list_categories() -> dict:
    with connection() as conn:
        cats = conn.execute("SELECT c.id, c.slug, c.name, COUNT(p.id) AS n FROM categories c "
                            "LEFT JOIN products p ON p.category_id = c.id GROUP BY c.id ORDER BY c.id").fetchall()
        subs = conn.execute("SELECT sc.category_id, sc.slug, sc.name, COUNT(p.id) AS n FROM subcategories sc "
                            "LEFT JOIN products p ON p.subcategory_id = sc.id GROUP BY sc.id "
                            "HAVING n > 0 ORDER BY sc.name").fetchall()
        lo, hi, total = conn.execute("SELECT MIN(price), MAX(price), COUNT(*) FROM products").fetchone()
        # image représentative : premier produit de la catégorie (pour l'illustration de la page d'accueil)
        covers = {r["category_id"]: r["image_path"] for r in conn.execute(
            "SELECT category_id, image_path FROM products WHERE id IN "
            "(SELECT MIN(id) FROM products GROUP BY category_id)")}
    by_cat: dict[int, list] = {}
    for s in subs:
        by_cat.setdefault(s["category_id"], []).append({"slug": s["slug"], "name": s["name"], "count": s["n"]})
    return {"categories": [{"slug": c["slug"], "name": c["name"], "count": c["n"],
                            "image_url": image_url(covers[c["id"]]) if c["id"] in covers else None,
                            "subcategories": by_cat.get(c["id"], [])} for c in cats],
            "price_range": {"min": lo, "max": hi, "currency": "MAD"}, "total_products": total}


def list_brands(category: str | None = None, limit: int = 40) -> list[dict]:
    sql = ("SELECT p.brand AS brand, COUNT(*) AS n FROM products p JOIN categories c ON c.id = p.category_id "
           "WHERE p.brand <> ''")
    params: list = []
    if category:
        sql += " AND c.slug = ?"; params.append(category)
    sql += " GROUP BY p.brand ORDER BY n DESC, p.brand ASC LIMIT ?"
    with connection() as conn:
        return [{"name": r["brand"], "count": r["n"]} for r in conn.execute(sql, params + [limit])]


# --------------------------------------------------------------------------- état (health)
def health_counts() -> dict:
    signature = cbir_config.model_signature()
    with connection() as conn:
        products = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        categories = conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0]
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(product_features)")}
        vectors = 0
        if "model_signature" in cols:
            vectors = conn.execute("SELECT COUNT(*) FROM product_features WHERE model_signature = ? "
                                   "AND dimension = ?", (signature, cbir_config.FEATURE_DIM)).fetchone()[0]
    return {"products": products, "categories": categories, "vectors": vectors}
