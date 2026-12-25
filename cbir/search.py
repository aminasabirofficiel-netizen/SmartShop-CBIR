"""Moteur de recherche CBIR indépendant de Flask.

Fonction principale : ``search_similar_products(image_path, top_k=10, min_similarity=None)``.

Principe : l'image requête est prétraitée comme les images du catalogue, transformée en vecteur
MobileNetV2 normalisé L2 ; les vecteurs du catalogue sont chargés UNE fois en mémoire (matrice
N x 1280) puis réutilisés ; la similarité cosinus est un simple produit matriciel.

Le score retourné est une similarité cosinus entre vecteurs de caractéristiques visuelles. Ce n'est
PAS une probabilité de correspondance ni un pourcentage de confiance : il ne sert qu'à classer les
produits les uns par rapport aux autres.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import config, database as db
from .errors import CatalogNotIndexedError, FeatureExtractionError
from .features import get_extractor, validate_vector
from .preprocessing import load_model_input

SCORE_NOTE = ("Score = similarité cosinus entre vecteurs de caractéristiques visuelles (1 = vecteurs "
              "identiques). Ce n'est pas une probabilité de correspondance.")


@dataclass
class CatalogIndex:
    """Vecteurs du catalogue chargés en mémoire."""
    matrix: np.ndarray                 # (N, D) float32, lignes normalisées L2
    meta: list[dict]                   # une entrée par ligne de ``matrix``
    ids: np.ndarray                    # identifiants produits (départage des égalités)
    fingerprint: tuple[int, int]
    db_path: Path
    n_stale: int = 0                   # produits ignorés car vecteur périmé ou absent
    n_products: int = 0
    loaded_at: float = field(default_factory=time.time)

    def __len__(self) -> int:
        return len(self.meta)


_cache: dict[str, CatalogIndex] = {}
_cache_lock = threading.Lock()

_INDEX_SQL = """
SELECT p.id, p.name, p.brand, p.price, p.currency, p.image_path, p.image_sha256 AS product_sha,
       c.slug AS category_slug, c.name AS category, sc.slug AS subcategory_slug, sc.name AS subcategory,
       f.vector, f.dimension, f.model_signature, f.image_sha256 AS feature_sha
FROM products p
JOIN categories c ON c.id = p.category_id
JOIN subcategories sc ON sc.id = p.subcategory_id
LEFT JOIN product_features f ON f.product_id = p.id
ORDER BY p.id
"""


def load_catalog_index(db_path=None) -> CatalogIndex:
    """Lit les vecteurs en base et construit l'index mémoire (sans aucun appel au modèle)."""
    path = Path(db_path or config.DB_PATH)
    conn = db.connect(path)
    try:
        db.check_schema(conn)
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(product_features)")}
        if "model_signature" not in cols:
            raise CatalogNotIndexedError("Vecteurs absents : exécutez `python -m cbir.index_catalog`.")
        rows = conn.execute(_INDEX_SQL).fetchall()
    finally:
        conn.close()

    signature = config.model_signature()
    vectors, meta, stale = [], [], 0
    for r in rows:
        if (r["vector"] is None or r["model_signature"] != signature or r["dimension"] != config.FEATURE_DIM):
            stale += 1
            continue
        try:
            vec = db.blob_to_vector(r["vector"], r["dimension"])
            validate_vector(vec)
        except (ValueError, FeatureExtractionError):
            stale += 1
            continue
        vectors.append(vec)
        meta.append({
            "product_id": r["id"], "name": r["name"], "brand": r["brand"],
            "category": r["category"], "category_slug": r["category_slug"],
            "subcategory": r["subcategory"], "subcategory_slug": r["subcategory_slug"],
            "price": r["price"], "currency": r["currency"], "image_path": r["image_path"],
        })
    if not vectors:
        raise CatalogNotIndexedError(
            "Aucun vecteur exploitable pour la configuration actuelle. "
            "Exécutez : python -m cbir.index_catalog")
    return CatalogIndex(matrix=np.vstack(vectors).astype(np.float32), meta=meta,
                        ids=np.array([m["product_id"] for m in meta]),
                        fingerprint=db.db_fingerprint(path), db_path=path,
                        n_stale=stale, n_products=len(rows))


def get_catalog_index(db_path=None, force_reload: bool = False) -> CatalogIndex:
    """Index partagé : chargé une fois, rechargé seulement si la base a été modifiée (ex. réindexation)."""
    path = Path(db_path or config.DB_PATH)
    key = str(path)
    with _cache_lock:
        cached = _cache.get(key)
        if (not force_reload and cached is not None and path.is_file()
                and cached.fingerprint == db.db_fingerprint(path)):
            return cached
        _cache[key] = load_catalog_index(path)
        return _cache[key]


def rank_by_similarity(query_vec: np.ndarray, index: CatalogIndex, top_k: int,
                       min_similarity: float | None = None):
    """Classe le catalogue par similarité cosinus décroissante.

    Retourne (positions, scores, n_au_dessus_du_seuil, score_max). Égalités départagées par
    identifiant produit (résultat déterministe).
    """
    if query_vec.shape != (index.matrix.shape[1],):
        raise FeatureExtractionError(f"Dimension requête {query_vec.shape} ≠ index {index.matrix.shape[1]}.")
    scores = index.matrix @ query_vec.astype(np.float32)
    cand = np.arange(len(scores)) if min_similarity is None else np.flatnonzero(scores >= min_similarity)
    order = cand[np.lexsort((index.ids[cand], -scores[cand]))][:top_k]
    return order, scores[order], int(len(cand)), float(scores.max())


def _check_params(top_k, min_similarity) -> None:
    if not isinstance(top_k, (int, np.integer)) or isinstance(top_k, bool) or not 1 <= top_k <= config.MAX_TOP_K:
        raise ValueError(f"top_k doit être un entier entre 1 et {config.MAX_TOP_K}.")
    if min_similarity is not None and not (isinstance(min_similarity, (int, float, np.floating))
                                           and -1.0 <= float(min_similarity) <= 1.0):
        raise ValueError("min_similarity doit être None ou un nombre dans [-1, 1].")


def search_similar_products(image_path, top_k: int = config.DEFAULT_TOP_K,
                            min_similarity: float | None = config.DEFAULT_MIN_SIMILARITY,
                            db_path=None) -> dict:
    """Recherche les produits du catalogue visuellement les plus proches d'une image.

    Paramètres
    ----------
    image_path     : chemin d'une image JPEG/PNG/WEBP (validée : existence, format réel, taille).
    top_k          : nombre maximal de résultats (1 à ``config.MAX_TOP_K``).
    min_similarity : seuil optionnel de similarité cosinus ; les produits en dessous sont écartés.
    db_path        : base SQLite (défaut : data/smartshop.db).

    Retourne un dictionnaire sérialisable en JSON :
      ``results``  : liste triée du plus au moins similaire, chaque élément contenant rank,
                     product_id, name, brand, category(_slug), subcategory(_slug), price, currency,
                     image_path (relatif à data/) et similarity (cosinus) ;
      ``message``  : texte explicite si aucun résultat n'atteint le seuil, sinon None ;
      ``timings_ms`` : durées en ms (chargement/prétraitement, extraction, classement, total ; le
                     chargement du modèle, effectué une seule fois, est indiqué à part dans ``model_load``) ;
      ainsi que les paramètres utilisés et ``similarity_note``.

    Lève ``InvalidImageError`` (image invalide), ``CatalogNotIndexedError`` (vecteurs absents),
    ``ModelLoadError`` (modèle indisponible) ou ``ValueError`` (paramètres invalides).
    Les vecteurs du catalogue ne sont jamais recalculés ici.
    """
    _check_params(top_k, min_similarity)
    t0 = time.perf_counter()
    array, (width, height) = load_model_input(image_path)    # validation + prétraitement
    index = get_catalog_index(db_path)                       # lecture BDD seulement si la base a changé
    t1 = time.perf_counter()
    extractor = get_extractor()                              # coûteux seulement au tout premier appel
    tm = time.perf_counter()
    vec = extractor.extract_arrays(array[None, ...])[0]
    validate_vector(vec)
    t2 = time.perf_counter()
    order, scores, n_above, best = rank_by_similarity(vec, index, int(top_k), min_similarity)
    t3 = time.perf_counter()

    results = []
    for rank, (pos, score) in enumerate(zip(order, scores), start=1):
        item = dict(index.meta[int(pos)])
        item.update(rank=rank, similarity=round(float(min(1.0, max(-1.0, score))), 6))
        results.append(item)

    message = None
    if not results:
        message = (f"Aucun produit suffisamment similaire (seuil = {min_similarity}). "
                   f"Meilleure similarité dans le catalogue : {best:.3f}. "
                   "Essayez une autre image ou abaissez le seuil.")
    return {
        "query": {"image_path": str(image_path), "width": width, "height": height},
        "results": results, "count": len(results), "top_k": int(top_k),
        "min_similarity": None if min_similarity is None else float(min_similarity),
        "n_catalog": len(index), "n_above_threshold": n_above,
        "max_similarity_in_catalog": round(best, 6), "message": message,
        "similarity_metric": "cosine", "similarity_note": SCORE_NOTE,
        "timings_ms": {"load_preprocess": round((t1 - t0) * 1e3, 2),
                       "feature_extraction": round((t2 - tm) * 1e3, 2),
                       "ranking": round((t3 - t2) * 1e3, 3),
                       "total": round(((t1 - t0) + (t2 - tm) + (t3 - t2)) * 1e3, 2),
                       "model_load": round((tm - t1) * 1e3, 1)},   # exclu de « total » (1re requête seulement)
    }
