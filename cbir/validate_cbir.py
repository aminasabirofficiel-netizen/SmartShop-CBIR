"""Contrôles d'intégrité du moteur CBIR et des vecteurs stockés.

Sections :  [1] schéma  [2] vecteurs en base  [3] index mémoire et auto-récupération (sans modèle)
            [4] gestion des erreurs  [5] moteur de bout en bout (nécessite MobileNetV2)

Usage :  python -m cbir.validate_cbir [--skip-model]
Code de sortie : 0 si aucun échec, 1 sinon (les avertissements sont tolérés).
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import config, database as db
from .errors import CatalogNotIndexedError, CBIRError, InvalidImageError
from .features import validate_vector
from .search import get_catalog_index, rank_by_similarity, search_similar_products


class Checker:
    def __init__(self) -> None:
        self.results: list[dict] = []

    def add(self, level: str, name: str, detail: str = "") -> bool:
        self.results.append({"level": level, "check": name, "detail": detail})
        icon = {"PASS": "✔", "WARN": "⚠", "FAIL": "✖"}[level]
        print(f"  {icon} [{level}] {name}" + (f" — {detail}" if detail else ""))
        return level == "PASS"

    def check(self, cond: bool, name: str, ok: str = "", ko: str = "", level: str = "FAIL") -> bool:
        return self.add("PASS" if cond else level, name, ok if cond else ko)

    def count(self, level: str) -> int:
        return sum(r["level"] == level for r in self.results)


def raises(exc_types, fn) -> str | None:
    """Retourne None si ``fn`` lève l'une des exceptions attendues, sinon une description du problème."""
    try:
        fn()
    except exc_types:
        return None
    except Exception as exc:  # exception inattendue
        return f"exception inattendue {type(exc).__name__}: {exc}"
    return "aucune exception levée"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Validation du moteur CBIR.")
    ap.add_argument("--skip-model", action="store_true", help="ignore les contrôles qui exigent MobileNetV2")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    chk = Checker()

    # ------------------------------------------------------------------ [1] schéma
    print("\n[1] Base de données")
    try:
        conn = db.connect()
        db.check_schema(conn)
    except CBIRError as exc:
        chk.add("FAIL", "base SQLite et tables requises", str(exc))
        return 1
    chk.add("PASS", "base SQLite et tables requises")
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(product_features)")}
    chk.check({"image_sha256", "model_signature"} <= cols, "colonnes image_sha256 et model_signature présentes",
              ko="exécutez `python -m cbir.index_catalog` (migration additive)")
    products = db.fetch_products(conn)
    n_products = len(products)
    chk.check(conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "PRAGMA integrity_check")
    chk.check(not conn.execute("PRAGMA foreign_key_check").fetchall(), "PRAGMA foreign_key_check")

    # ------------------------------------------------------------------ [2] vecteurs
    print("\n[2] Vecteurs stockés")
    if not {"image_sha256", "model_signature"} <= cols:
        return 1
    feats = conn.execute("SELECT product_id, model_name, dimension, vector, image_sha256, model_signature "
                         "FROM product_features").fetchall()
    chk.check(len(feats) == n_products, f"un vecteur par produit ({n_products})",
              ok=f"{len(feats)} vecteurs", ko=f"{len(feats)} vecteurs pour {n_products} produits")
    by_id = {r["id"]: r for r in products}
    chk.check(set(f["product_id"] for f in feats) <= set(by_id), "aucun vecteur orphelin")
    signature = config.model_signature()
    bad_sig = [f["product_id"] for f in feats if f["model_signature"] != signature]
    chk.check(not bad_sig, "configuration du modèle identique pour tous les vecteurs",
              ok=f"signature {signature}", ko=f"{len(bad_sig)} vecteurs périmés (ex. {bad_sig[:3]}) : relancer index_catalog")
    bad_model = [f["product_id"] for f in feats if f["model_name"] != config.MODEL_NAME]
    chk.check(not bad_model, f"model_name = {config.MODEL_NAME}", ko=str(bad_model[:3]))
    bad_dim, bad_vec, bad_nonneg, vecs = [], [], [], []
    for f in feats:
        try:
            if f["dimension"] != config.FEATURE_DIM:
                bad_dim.append(f["product_id"]); continue
            v = db.blob_to_vector(f["vector"], f["dimension"])
            validate_vector(v)
            if v.min() < -1e-6:
                bad_nonneg.append(f["product_id"])
            vecs.append((f["product_id"], v))
        except Exception:
            bad_vec.append(f["product_id"])
    chk.check(not bad_dim, f"dimension = {config.FEATURE_DIM}", ko=str(bad_dim[:5]))
    chk.check(not bad_vec, "vecteurs valides (taille BLOB, valeurs finies, norme L2 = 1)", ko=f"{len(bad_vec)} invalides : {bad_vec[:5]}")
    chk.check(not bad_nonneg, "valeurs ≥ 0 (sortie ReLU6 + moyenne, attendue pour MobileNetV2)", ko=str(bad_nonneg[:5]), level="WARN")
    bad_sha = []
    for f in feats:
        p = by_id.get(f["product_id"])
        path = config.DATA_DIR / p["image_path"] if p else None
        if not path or not path.is_file() or db.sha256_file(path) != f["image_sha256"]:
            bad_sha.append(f["product_id"])
    chk.check(not bad_sha, "vecteurs à jour par rapport aux fichiers images (SHA-256)", ko=f"{len(bad_sha)} périmés : {bad_sha[:5]}")
    if vecs:
        mat = np.vstack([v for _, v in vecs])
        uniq = len({m.tobytes() for m in mat})
        chk.check(uniq == len(mat), "aucun vecteur strictement identique entre produits", ko=f"{len(mat) - uniq} doublons", level="WARN")
        chk.check(float(mat.std(axis=0).max()) > 1e-4, "vecteurs non constants (extraction informative)")
    conn.close()

    # ------------------------------------------------------------------ [3] index mémoire
    print("\n[3] Index mémoire et classement (sans modèle)")
    try:
        index = get_catalog_index(force_reload=True)
    except CatalogNotIndexedError as exc:
        chk.add("FAIL", "chargement de l'index", str(exc))
        index = None
    if index is not None:
        chk.check(len(index) == n_products and index.n_stale == 0, "index complet",
                  ok=f"{len(index)} x {index.matrix.shape[1]}", ko=f"{len(index)} chargés, {index.n_stale} périmés")
        chk.check(get_catalog_index() is get_catalog_index(), "index réutilisé (pas de rechargement entre deux recherches)")
        fails = []
        for i in range(len(index)):
            order, scores, _, _ = rank_by_similarity(index.matrix[i], index, 10)
            if index.meta[int(order[0])]["product_id"] != index.meta[i]["product_id"] and scores[0] - scores[1] > 1e-6:
                fails.append(index.meta[i]["product_id"])
            if not np.all(np.diff(scores) <= 1e-7) or scores[0] < 0.9999:
                fails.append(index.meta[i]["product_id"])
        chk.check(not fails, "auto-récupération : chaque produit est son propre résultat n°1 (score ≈ 1), tri décroissant",
                  ko=f"{len(set(fails))} anomalies : {sorted(set(fails))[:5]}")
        o, _, n0, _ = rank_by_similarity(index.matrix[0], index, 10, min_similarity=1.0 + 1e-6)
        chk.check(len(o) == 0 and n0 == 0, "un seuil supérieur à tout score ne retourne aucun résultat")

    # ------------------------------------------------------------------ [4] erreurs (sans modèle)
    print("\n[4] Gestion des erreurs")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        fake = tmp / "faux.jpg"; fake.write_text("ceci n'est pas une image")
        txt = tmp / "note.txt"; txt.write_text("x")
        empty = tmp / "vide.png"; empty.write_bytes(b"")
        gif = tmp / "anim.gif"; gif.write_bytes(b"GIF89a")
        for label, target in (("fichier inexistant", tmp / "absent.jpg"), ("extension non prise en charge (.txt)", txt),
                              ("extension non prise en charge (.gif)", gif), ("fichier vide", empty),
                              ("faux JPEG (contenu texte)", fake)):
            problem = raises(InvalidImageError, lambda t=target: search_similar_products(t))
            chk.check(problem is None, f"rejet : {label}", ko=problem or "")
        if index is not None:
            sample = config.DATA_DIR / index.meta[0]["image_path"]
            chk.check(raises(ValueError, lambda: search_similar_products(sample, top_k=0)) is None, "rejet : top_k = 0")
            chk.check(raises(ValueError, lambda: search_similar_products(sample, top_k=config.MAX_TOP_K + 1)) is None, "rejet : top_k trop grand")
            chk.check(raises(ValueError, lambda: search_similar_products(sample, min_similarity=2)) is None, "rejet : min_similarity hors [-1, 1]")

    # ------------------------------------------------------------------ [5] bout en bout
    print("\n[5] Moteur de bout en bout (MobileNetV2)")
    if args.skip_model or index is None:
        chk.add("WARN", "contrôles avec modèle ignorés", "--skip-model ou index indisponible")
    else:
        from .features import get_extractor
        from .preprocessing import load_model_input
        try:
            extractor = get_extractor()
        except CBIRError as exc:
            chk.add("FAIL", "chargement de MobileNetV2", str(exc))
            extractor = None
        if extractor is not None:
            # a) recalcul de vecteurs d'échantillon : cohérence prétraitement/stockage
            sample_ids = [index.meta[i]["product_id"] for i in range(0, len(index), max(1, len(index) // 10))][:10]
            arrays = [load_model_input(config.DATA_DIR / index.meta[[m["product_id"] for m in index.meta].index(pid)]["image_path"])[0]
                      for pid in sample_ids]
            fresh = extractor.extract_arrays(np.stack(arrays))
            pos = {m["product_id"]: i for i, m in enumerate(index.meta)}
            cos = [float(fresh[k] @ index.matrix[pos[pid]]) for k, pid in enumerate(sample_ids)]
            chk.check(min(cos) >= 0.999, "vecteurs recalculés = vecteurs stockés (cosinus ≥ 0,999)",
                      ok=f"min {min(cos):.6f} sur {len(cos)} produits", ko=f"min {min(cos):.6f}")
            # b) requête = image du catalogue -> le produit lui-même en n°1
            self_ok = True
            for pid in sample_ids[:3]:
                resp = search_similar_products(config.DATA_DIR / index.meta[pos[pid]]["image_path"], top_k=10)
                self_ok &= resp["results"][0]["product_id"] == pid and resp["results"][0]["similarity"] >= 0.999
            chk.check(self_ok, "requête = image du catalogue : le produit est n°1 avec un score ≈ 1")
            # c) format de la réponse
            conn = db.connect()
            test_path = conn.execute("SELECT image_path FROM test_images ORDER BY id LIMIT 1").fetchone()
            conn.close()
            if test_path:
                resp = search_similar_products(config.DATA_DIR / test_path[0], top_k=10)
                res = resp["results"]
                need = {"rank", "product_id", "name", "category", "subcategory", "price", "image_path", "similarity"}
                sims = [r["similarity"] for r in res]
                chk.check(len(res) == 10 and all(need <= set(r) for r in res), "réponse : 10 résultats avec tous les champs requis")
                chk.check(sims == sorted(sims, reverse=True) and all(-1 <= s <= 1 for s in sims), "réponse : scores triés décroissants dans [-1, 1]")
                chk.check(len({r["product_id"] for r in res}) == 10, "réponse : résultats sans doublon")
                json.dumps(resp)
                chk.add("PASS", "réponse sérialisable en JSON (intégration Flask)")
                strict = search_similar_products(config.DATA_DIR / test_path[0], min_similarity=1.0)
                chk.check(strict["count"] == 0 and bool(strict["message"]), "seuil très élevé : liste vide + message explicite",
                          ko=f"{strict['count']} résultats", level="WARN")
                chk.check(resp["timings_ms"]["total"] > 0, f"temps de recherche mesuré ({resp['timings_ms']['total']:.0f} ms)")

    n_pass, n_warn, n_fail = chk.count("PASS"), chk.count("WARN"), chk.count("FAIL")
    print(f"\nBilan : {n_pass} réussis, {n_warn} avertissement(s), {n_fail} échec(s)")
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    config.VALIDATION_REPORT.write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_skipped": bool(args.skip_model), "signature": signature,
        "summary": {"pass": n_pass, "warn": n_warn, "fail": n_fail}, "results": chk.results,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Rapport : {config.VALIDATION_REPORT}")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
