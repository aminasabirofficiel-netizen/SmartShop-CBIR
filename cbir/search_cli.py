"""Recherche d'images similaires en ligne de commande, avec visualisation Matplotlib.

Usage :
  python -m cbir.search_cli CHEMIN_IMAGE [--top-k 10] [--min-similarity 0.5] [--output fig.png]
                                         [--show] [--no-plot] [--json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import config
from .errors import CBIRError
from .search import search_similar_products


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Recherche des produits visuellement similaires à une image.")
    ap.add_argument("image", help="chemin de l'image requête (JPEG, PNG ou WEBP)")
    ap.add_argument("--top-k", type=int, default=config.DEFAULT_TOP_K)
    ap.add_argument("--min-similarity", type=float, default=config.DEFAULT_MIN_SIMILARITY,
                    help="seuil de similarité cosinus (optionnel, entre -1 et 1)")
    ap.add_argument("--output", help="fichier PNG de la visualisation (défaut : data/reports/cbir_search/)")
    ap.add_argument("--show", action="store_true", help="affiche aussi la figure à l'écran")
    ap.add_argument("--no-plot", action="store_true", help="n'enregistre pas de visualisation")
    ap.add_argument("--json", action="store_true", help="affiche la réponse complète au format JSON")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    try:
        resp = search_similar_products(args.image, top_k=args.top_k, min_similarity=args.min_similarity)
    except (CBIRError, ValueError) as exc:
        print(f"ERREUR : {exc}")
        return 1

    if args.json:
        print(json.dumps(resp, ensure_ascii=False, indent=2))
    else:
        t = resp["timings_ms"]
        print(f"\nRequête : {args.image}  ({resp['query']['width']}x{resp['query']['height']} px)")
        print(f"Catalogue : {resp['n_catalog']} produits | temps : {t['total']:.0f} ms "
              f"(prétraitement {t['load_preprocess']:.0f}, extraction {t['feature_extraction']:.0f}, "
              f"classement {t['ranking']:.1f})")
        if t["model_load"] > 50:
            print(f"Chargement du modèle : {t['model_load'] / 1000:.1f} s (une seule fois par processus ; exclu du temps ci-dessus)")
        if resp["message"]:
            print(f"\n{resp['message']}")
        else:
            print(f"\n{'#':>2}  {'cosinus':>7}  {'ID':<6} {'Catégorie / sous-catégorie':<36} {'Prix':>10}  Nom")
            for r in resp["results"]:
                cat = f"{r['category']} / {r['subcategory']}"
                print(f"{r['rank']:>2}  {r['similarity']:>7.4f}  {r['product_id']:<6} {cat[:36]:<36} "
                      f"{r['price']:>7.0f} {r['currency']}  {r['name'][:60]}")
        print(f"\n{resp['similarity_note']}")

    if resp["results"] and not args.no_plot:
        from .visualization import plot_query_results
        out = args.output or config.SEARCH_OUT_DIR / f"{Path(args.image).stem}_resultats.png"
        path = plot_query_results(args.image, resp["results"], out, show=args.show)
        print(f"Visualisation : {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
