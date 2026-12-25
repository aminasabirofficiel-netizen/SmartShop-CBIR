"""Évaluation expérimentale du moteur CBIR sur les images de test (table ``test_images``).

IMPORTANT – interprétation. Il n'existe pas d'annotation de pertinence visuelle produit par produit.
La pertinence est donc APPROXIMÉE à partir des annotations disponibles : un résultat est jugé
« pertinent » s'il appartient à la même catégorie (ou à la même sous-catégorie) que l'image de test.
Deux produits visuellement proches mais de catégories différentes sont comptés comme non pertinents,
et inversement : ces métriques sont des indicateurs, pas une mesure absolue de la qualité perçue.

Precision@k = (nombre de résultats pertinents parmi les k premiers) / k.
Comme certaines sous-catégories contiennent moins de k produits dans le catalogue, la valeur
maximale atteignable est min(k, n_catalogue_sous_catégorie) / k ; elle est rapportée à côté.

Usage :  python -m cbir.evaluate [--no-examples]
"""
from __future__ import annotations

import argparse
import csv
import json
import platform
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

import numpy as np

from . import config, database as db
from .errors import CBIRError
from .features import get_extractor
from .search import get_catalog_index, search_similar_products

KS = (1, 5, 10)


def load_test_set(conn) -> list[dict]:
    rows = conn.execute("""SELECT t.id, t.title, t.image_path, c.slug AS category_slug, c.name AS category,
                                  sc.slug AS subcategory_slug, sc.name AS subcategory
                           FROM test_images t JOIN categories c ON c.id = t.category_id
                           JOIN subcategories sc ON sc.id = t.subcategory_id ORDER BY t.id""").fetchall()
    return [dict(r) for r in rows]


def precision_at_k(hits: list[bool], k: int) -> float:
    return sum(hits[:k]) / k


def summarize(values) -> dict:
    a = np.asarray(values, dtype=float)
    if a.size == 0:
        return {"n": 0}
    return {"n": int(a.size), "mean": float(a.mean()), "std": float(a.std(ddof=0)), "median": float(np.median(a)),
            "p95": float(np.percentile(a, 95)), "min": float(a.min()), "max": float(a.max())}


# --------------------------------------------------------------------------- graphiques
def make_charts(rows, cats, report, out_dir) -> list[str]:
    import matplotlib
    matplotlib.use("Agg", force=True)
    import matplotlib.pyplot as plt

    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    ks = [f"P@{k}" for k in KS]
    x = np.arange(len(KS))

    # 1) Precision@k globale
    ov = report["overall"]
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    b1 = ax.bar(x - 0.2, [ov["category_level"][f"p@{k}"] for k in KS], 0.4, label="par catégorie principale", color="#1565c0")
    b2 = ax.bar(x + 0.2, [ov["subcategory_level"][f"p@{k}"] for k in KS], 0.4, label="par sous-catégorie", color="#ef6c00")
    ax.scatter(x + 0.2, [ov["subcategory_level"][f"max_attainable_p@{k}"] for k in KS], marker="_", s=900,
               color="black", zorder=3, label="maximum atteignable (sous-catégorie)")
    for b in list(b1) + list(b2):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.01, f"{b.get_height():.2f}", ha="center", fontsize=9)
    ax.set_xticks(x, ks); ax.set_ylim(0, 1.1); ax.set_ylabel("Precision moyenne")
    ax.set_title(f"Precision@k sur {report['n_queries']} images de test\n(pertinence approchée par les annotations)")
    ax.legend(fontsize=8, loc="lower left"); fig.tight_layout()
    p = out_dir / "precision_overall.png"; fig.savefig(p, dpi=120); plt.close(fig); files.append(p.name)

    # 2) Par catégorie
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8), sharey=True)
    names = [c["name"] for c in cats]
    for ax, level, title in ((axes[0], "category_level", "Pertinence = même catégorie principale"),
                             (axes[1], "subcategory_level", "Pertinence = même sous-catégorie")):
        for j, k in enumerate(KS):
            vals = [report["by_category"][c["slug"]][level][f"p@{k}"] for c in cats]
            ax.bar(np.arange(len(cats)) + (j - 1) * 0.27, vals, 0.27, label=f"P@{k}")
        ax.set_xticks(np.arange(len(cats)), names, rotation=15); ax.set_ylim(0, 1.05); ax.set_title(title, fontsize=10)
        ax.legend(fontsize=8)
    axes[0].set_ylabel("Precision moyenne"); fig.tight_layout()
    p = out_dir / "precision_by_category.png"; fig.savefig(p, dpi=120); plt.close(fig); files.append(p.name)

    # 3) Matrice de confusion du top-1
    slugs = [c["slug"] for c in cats]
    mat = np.zeros((len(slugs), len(slugs)), dtype=int)
    for r in rows:
        mat[slugs.index(r["category_slug"]), slugs.index(r["top1_category_slug"])] += 1
    fig, ax = plt.subplots(figsize=(6.3, 5.4))
    im = ax.imshow(mat, cmap="Blues")
    ax.set_xticks(range(len(slugs)), names, rotation=30, ha="right"); ax.set_yticks(range(len(slugs)), names)
    for i in range(len(slugs)):
        for j in range(len(slugs)):
            ax.text(j, i, mat[i, j], ha="center", va="center", color="white" if mat[i, j] > mat.max() / 2 else "black")
    ax.set_xlabel("Catégorie du résultat n°1"); ax.set_ylabel("Catégorie de l'image de test")
    ax.set_title("Résultat n°1 : catégories obtenues"); fig.colorbar(im, fraction=0.046); fig.tight_layout()
    p = out_dir / "confusion_top1_category.png"; fig.savefig(p, dpi=120); plt.close(fig); files.append(p.name)

    # 4) Distribution des scores du résultat n°1
    ok = [r["top1_score"] for r in rows if r["top1_category_slug"] == r["category_slug"]]
    ko = [r["top1_score"] for r in rows if r["top1_category_slug"] != r["category_slug"]]
    fig, ax = plt.subplots(figsize=(7.5, 4.4))
    bins = np.linspace(min(r["top1_score"] for r in rows) - 0.01, max(r["top1_score"] for r in rows) + 0.01, 16)
    ax.hist([ok, ko], bins=bins, stacked=True, color=["#2e7d32", "#c62828"],
            label=[f"top-1 de la bonne catégorie ({len(ok)})", f"top-1 d'une autre catégorie ({len(ko)})"])
    ax.set_xlabel("Similarité cosinus du résultat n°1"); ax.set_ylabel("Nombre de requêtes")
    ax.set_title("Scores du résultat n°1 (le score n'est pas une probabilité)"); ax.legend(fontsize=8); fig.tight_layout()
    p = out_dir / "top1_score_distribution.png"; fig.savefig(p, dpi=120); plt.close(fig); files.append(p.name)

    # 5) Temps de recherche
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.hist([r["search_ms"] for r in rows], bins=15, color="#6a1b9a")
    ax.axvline(report["timing_ms"]["total"]["mean"], color="black", ls="--", label=f"moyenne = {report['timing_ms']['total']['mean']:.0f} ms")
    ax.set_xlabel("Temps de recherche de bout en bout (ms)"); ax.set_ylabel("Requêtes"); ax.legend()
    ax.set_title("Temps de recherche (hors chargement du modèle)"); fig.tight_layout()
    p = out_dir / "search_time_distribution.png"; fig.savefig(p, dpi=120); plt.close(fig); files.append(p.name)
    return files


# --------------------------------------------------------------------------- principal
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Évaluation du moteur CBIR sur les images de test.")
    ap.add_argument("--no-examples", action="store_true", help="ne génère pas les figures d'exemples")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    try:
        conn = db.connect()
        tests = load_test_set(conn)
        conn.close()
        index = get_catalog_index()
        t0 = time.perf_counter()
        extractor = get_extractor()
        extractor.warmup()
        model_load_s = time.perf_counter() - t0
        search_similar_products(config.DATA_DIR / tests[0]["image_path"], top_k=10)   # amorçage, non mesuré
    except CBIRError as exc:
        print(f"ERREUR : {exc}")
        return 2
    if not tests:
        print("ERREUR : aucune image de test en base.")
        return 2

    n_catalog_sub = Counter(f"{m['category_slug']}/{m['subcategory_slug']}" for m in index.meta)
    n_catalog_cat = Counter(m["category_slug"] for m in index.meta)
    print(f"Évaluation de {len(tests)} images de test contre {len(index)} produits (modèle prêt en {model_load_s:.1f}s)…")

    rows, errors, responses = [], [], {}
    for q in tests:
        try:
            resp = search_similar_products(config.DATA_DIR / q["image_path"], top_k=10)
        except (CBIRError, ValueError) as exc:
            errors.append({"test_id": q["id"], "error": str(exc)})
            continue
        res = resp["results"]
        cat_hits = [r["category_slug"] == q["category_slug"] for r in res]
        sub_hits = [h and r["subcategory_slug"] == q["subcategory_slug"] for h, r in zip(cat_hits, res)]
        key = f"{q['category_slug']}/{q['subcategory_slug']}"
        row = {"test_id": q["id"], "category": q["category"], "category_slug": q["category_slug"],
               "subcategory": q["subcategory"], "subcategory_slug": q["subcategory_slug"],
               "n_catalog_same_subcategory": n_catalog_sub[key],
               "top1_product_id": res[0]["product_id"], "top1_category_slug": res[0]["category_slug"],
               "top1_subcategory": res[0]["subcategory"], "top1_score": res[0]["similarity"],
               "search_ms": resp["timings_ms"]["total"], "load_ms": resp["timings_ms"]["load_preprocess"],
               "extract_ms": resp["timings_ms"]["feature_extraction"], "rank_ms": resp["timings_ms"]["ranking"],
               "top10_product_ids": ";".join(r["product_id"] for r in res)}
        for k in KS:
            row[f"p@{k}_category"] = precision_at_k(cat_hits, k)
            row[f"p@{k}_subcategory"] = precision_at_k(sub_hits, k)
            row[f"max_p@{k}_subcategory"] = min(k, n_catalog_sub[key]) / k
        rows.append(row); responses[q["id"]] = (q, resp)
    if not rows:
        print("ERREUR : aucune requête évaluée.")
        return 2

    cats = [{"slug": s, "name": n} for s, n in
            sorted({(r["category_slug"], r["category"]) for r in rows},
                   key=lambda t: [c for c in ("electronique", "mode", "beaute", "maison", "jouets")].index(t[0])
                   if t[0] in ("electronique", "mode", "beaute", "maison", "jouets") else 99)]

    def agg(sel):
        out = {"n_queries": len(sel)}
        for lvl in ("category", "subcategory"):
            out[f"{lvl}_level"] = {f"p@{k}": float(np.mean([r[f"p@{k}_{lvl}"] for r in sel])) for k in KS}
        for k in KS:
            out["subcategory_level"][f"max_attainable_p@{k}"] = float(np.mean([r[f"max_p@{k}_subcategory"] for r in sel]))
        return out

    ok_top1 = [r["top1_score"] for r in rows if r["top1_category_slug"] == r["category_slug"]]
    ko_top1 = [r["top1_score"] for r in rows if r["top1_category_slug"] != r["category_slug"]]
    by_sub = defaultdict(list)
    for r in rows:
        by_sub[f"{r['category_slug']}/{r['subcategory_slug']}"].append(r)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "protocol": {
            "queries": "images de la table test_images (distinctes du catalogue)",
            "catalog_size": len(index), "top_k": 10, "similarity": "cosinus sur vecteurs MobileNetV2 L2-normalisés",
            "relevance_proxy": ("Pertinence approchée : un résultat est pertinent s'il partage la catégorie "
                                "(niveau catégorie) ou la sous-catégorie (niveau sous-catégorie) de l'image de test. "
                                "Ce n'est pas un jugement visuel humain."),
            "precision_definition": "Precision@k = résultats pertinents parmi les k premiers / k",
            "max_attainable": "min(k, produits du catalogue dans la sous-catégorie) / k, moyenné sur les requêtes",
            "timing": ("Temps de bout en bout par requête (lecture du fichier, prétraitement, extraction, classement), "
                       "après amorçage du modèle ; chargement du modèle exclu et rapporté séparément."),
            "limits": ["Images de test issues du même dataset que le catalogue (photos catalogue, fonds souvent blancs) : "
                       "résultats probablement plus favorables qu'avec des photos d'utilisateurs.",
                       "Sous-catégories de petite taille : Precision@10 par sous-catégorie plafonnée (voir max atteignable).",
                       "50 requêtes seulement : les écarts entre catégories sont indicatifs (échantillons de 10 requêtes)."],
        },
        "n_queries": len(rows), "n_errors": len(errors), "errors": errors,
        "overall": agg(rows),
        "by_category": {c["slug"]: {"name": c["name"], **agg([r for r in rows if r["category_slug"] == c["slug"]])} for c in cats},
        "by_subcategory": {k: {"n_catalog": n_catalog_sub[k], **agg(v)} for k, v in sorted(by_sub.items())},
        "top1_score": {"correct_category": summarize(ok_top1), "other_category": summarize(ko_top1)},
        "timing_ms": {"total": summarize([r["search_ms"] for r in rows]), "load_preprocess": summarize([r["load_ms"] for r in rows]),
                      "feature_extraction": summarize([r["extract_ms"] for r in rows]), "ranking": summarize([r["rank_ms"] for r in rows])},
        "model_load_seconds": round(model_load_s, 2),
        "model_signature": config.model_signature(), "signature_parameters": config.model_signature_dict(),
        "environment": {"python": sys.version.split()[0], "platform": platform.platform(), "processor": platform.processor()},
    }
    try:
        import keras, tensorflow as tf
        report["environment"].update(tensorflow=tf.__version__, keras=keras.__version__, numpy=np.__version__,
                                     devices=[d.device_type for d in tf.config.list_physical_devices()])
    except Exception:
        pass

    out = config.EVAL_DIR
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "results_per_query.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    report["charts"] = make_charts(rows, cats, report, out / "charts")

    # Exemples : pour chaque catégorie, la requête la mieux et la moins bien classée (critères objectifs)
    report["examples"] = {"criteria": ("succès = meilleure requête de la catégorie (P@10 sous-catégorie, puis P@10 catégorie, "
                                       "puis score top-1 les plus élevés) ; moins pertinent = pire requête (mêmes critères, ordre inverse)."),
                          "success": [], "weak": []}
    if not args.no_examples:
        from .visualization import plot_query_results
        for c in cats:
            sel = [r for r in rows if r["category_slug"] == c["slug"]]
            key = lambda r: (r["p@10_subcategory"], r["p@10_category"], r["top1_score"])
            for label, r in (("success", max(sel, key=key)), ("weak", min(sel, key=key))):
                q, resp = responses[r["test_id"]]
                path = plot_query_results(
                    config.DATA_DIR / q["image_path"], resp["results"], out / "examples" / f"{label}_{c['slug']}_{q['id']}.png",
                    reference={"category_slug": q["category_slug"], "subcategory_slug": q["subcategory_slug"]},
                    title=f"{'Résultat favorable' if label == 'success' else 'Résultat moins pertinent'} — {q['id']} "
                          f"({q['category']} / {q['subcategory']}) · P@10 catégorie = {r['p@10_category']:.1f}, "
                          f"sous-catégorie = {r['p@10_subcategory']:.1f}")
                report["examples"][label].append({"test_id": q["id"], "file": f"examples/{path.name}"})
    (out / "evaluation_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    ov, t = report["overall"], report["timing_ms"]["total"]
    print(f"\nRésultats réels sur {len(rows)} requêtes ({len(errors)} erreur(s)) — pertinence APPROCHÉE par les annotations")
    print(f"{'':<22}{'P@1':>7}{'P@5':>7}{'P@10':>7}")
    print(f"{'Catégorie principale':<22}" + "".join(f"{ov['category_level'][f'p@{k}']:>7.3f}" for k in KS))
    print(f"{'Sous-catégorie':<22}" + "".join(f"{ov['subcategory_level'][f'p@{k}']:>7.3f}" for k in KS))
    print(f"{'  (max atteignable)':<22}" + "".join(f"{ov['subcategory_level'][f'max_attainable_p@{k}']:>7.3f}" for k in KS))
    print(f"Temps moyen de recherche : {t['mean']:.1f} ms (médiane {t['median']:.1f}, p95 {t['p95']:.1f})")
    print(f"\nRapport : {out / 'evaluation_report.json'}\nCSV     : {out / 'results_per_query.csv'}\nFigures : {out / 'charts'}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
