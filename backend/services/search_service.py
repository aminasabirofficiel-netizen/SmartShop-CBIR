"""Recherche visuelle : adaptateur entre l'API Flask et le moteur CBIR existant (``cbir/``).

Le moteur n'est PAS modifié. Deux chemins :

1. **Recherche visuelle simple** -> appel direct de ``cbir.search.search_similar_products`` (classement de
   TOUT le catalogue par similarité cosinus).
2. **Recherche combinée texte + image** -> les critères textuels sélectionnent d'abord les produits
   candidats dans SQLite ; la similarité visuelle classe ensuite UNIQUEMENT ces candidats. On réutilise
   les briques publiques du moteur (``load_model_input``, ``get_extractor``, ``get_catalog_index``,
   ``rank_by_similarity``) sur une copie réduite de l'index : le catalogue n'est donc pas pré-tronqué
   à 10 résultats avant le filtrage.

Dans les deux cas : modèle chargé une seule fois, matrice des 500 vecteurs en cache, aucun vecteur recalculé.
"""
from __future__ import annotations

import dataclasses
import time
from pathlib import Path

import numpy as np

from cbir import search as cbir_search
from cbir.features import get_extractor, validate_vector
from cbir.preprocessing import load_model_input

from . import catalog_service


def _enrich(result: dict) -> dict:
    """Ajoute à un résultat du moteur les champs utiles au front-end (sans toucher aux champs d'origine)."""
    item = dict(result)
    item["id"] = item["product_id"]
    item["image_url"] = catalog_service.image_url(item["image_path"])
    item["url"] = f"/produit/{item['product_id']}"
    return item


def _finalize(response: dict, *, mode: str, extra: dict | None = None) -> dict:
    out = {k: v for k, v in response.items() if k != "query"}   # « query » contient un chemin local : retiré
    out["results"] = [_enrich(r) for r in response["results"]]
    out["mode"] = mode
    out["query"] = {"width": response["query"]["width"], "height": response["query"]["height"]}
    if extra:
        out.update(extra)
    return out


def visual_search(image_path: Path, *, top_k: int, min_similarity: float | None = None) -> dict:
    """Recherche visuelle sur tout le catalogue (appel direct du moteur CBIR)."""
    response = cbir_search.search_similar_products(str(image_path), top_k=top_k, min_similarity=min_similarity)
    return _finalize(response, mode="image")


def combined_search(image_path: Path, *, candidate_ids: set[str], top_k: int,
                    min_similarity: float | None = None) -> dict:
    """Texte -> filtre des candidats ; image -> classement de ces candidats par similarité cosinus."""
    if not candidate_ids:
        return {"results": [], "count": 0, "top_k": top_k, "min_similarity": min_similarity, "mode": "combined",
                "n_candidates": 0, "message": "Aucun produit ne correspond aux critères textuels indiqués.",
                "similarity_metric": "cosine", "similarity_note": cbir_search.SCORE_NOTE,
                "timings_ms": {"total": 0.0}, "query": {}}
    t0 = time.perf_counter()
    array, (width, height) = load_model_input(str(image_path))          # validation + prétraitement du moteur
    index = cbir_search.get_catalog_index()                              # index en cache
    extractor = get_extractor()                                          # modèle en cache
    t1 = time.perf_counter()
    vec = extractor.extract_arrays(array[None, ...])[0]
    validate_vector(vec)
    t2 = time.perf_counter()

    mask = np.fromiter((m["product_id"] in candidate_ids for m in index.meta), dtype=bool, count=len(index))
    keep = np.flatnonzero(mask)
    if keep.size == 0:
        sub = None
    else:
        sub = dataclasses.replace(index, matrix=index.matrix[keep], ids=index.ids[keep],
                                  meta=[index.meta[int(i)] for i in keep])
    results, message, best = [], None, None
    if sub is not None:
        order, scores, _, best = cbir_search.rank_by_similarity(vec, sub, top_k, min_similarity)
        for rank, (pos, score) in enumerate(zip(order, scores), start=1):
            item = dict(sub.meta[int(pos)])
            item.update(rank=rank, similarity=round(float(min(1.0, max(-1.0, score))), 6))
            results.append(item)
    t3 = time.perf_counter()
    if not results:
        message = ("Aucun produit suffisamment similaire parmi les candidats sélectionnés par le texte."
                   if sub is not None else "Aucun produit indexé ne correspond aux critères textuels indiqués.")
    response = {
        "query": {"width": width, "height": height}, "results": results, "count": len(results),
        "top_k": top_k, "min_similarity": min_similarity, "n_catalog": len(index),
        "message": message, "similarity_metric": "cosine", "similarity_note": cbir_search.SCORE_NOTE,
        "timings_ms": {"load_preprocess": round((t1 - t0) * 1e3, 2),
                       "feature_extraction": round((t2 - t1) * 1e3, 2),
                       "ranking": round((t3 - t2) * 1e3, 3),
                       "total": round((t3 - t0) * 1e3, 2)},
    }
    return _finalize(response, mode="combined", extra={"n_candidates": int(keep.size)})


def similar_to_catalog_product(product_id: str, *, top_k: int, min_similarity: float | None = None) -> dict | None:
    """Produits visuellement proches d'un produit du catalogue (le produit lui-même est exclu)."""
    image_file = catalog_service.get_product_image_file(product_id)
    if image_file is None:
        return None
    response = cbir_search.search_similar_products(str(image_file), top_k=top_k + 1,
                                                   min_similarity=min_similarity)
    response["results"] = [r for r in response["results"] if r["product_id"] != product_id][:top_k]
    for rank, r in enumerate(response["results"], start=1):
        r["rank"] = rank
    response["count"] = len(response["results"])
    response["top_k"] = top_k
    return _finalize(response, mode="product", extra={"source_product_id": product_id})
