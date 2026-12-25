"""Calcule et enregistre les vecteurs MobileNetV2 des produits dans ``product_features``.

* Reprise : chaque lot est validé puis enregistré (commit) ; relancer la commande après une
  interruption ne recalcule que ce qui manque.
* Détection : un vecteur est recalculé s'il est absent, si la configuration du modèle a changé
  (``model_signature``), si le fichier image a changé (SHA-256) ou si ``--force`` est fourni.
* La base n'est jamais supprimée ni recréée (migration additive : voir ``database.py``).

Usage :  python -m cbir.index_catalog [--force] [--dry-run] [--batch-size 32]
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from collections import Counter
from datetime import datetime, timezone

import numpy as np

from . import config, database as db
from .errors import CBIRError, FeatureExtractionError, ModelLoadError
from .features import get_extractor, validate_vector
from .preprocessing import load_model_input


def log(msg: str) -> None:
    print(msg, flush=True)


def plan_work(conn, force: bool):
    """Détermine les produits à (re)calculer. Retourne (à_faire, ignorés, anomalies_sha)."""
    signature = config.model_signature()
    state = db.fetch_feature_state(conn)
    todo, skipped, sha_mismatch = [], 0, []
    for p in db.fetch_products(conn):
        path = config.DATA_DIR / p["image_path"]
        if not path.is_file():
            todo.append({"id": p["id"], "path": path, "sha": None, "reason": "image_absente"})
            continue
        sha = db.sha256_file(path)
        if p["image_sha256"] and p["image_sha256"] != sha:
            sha_mismatch.append(p["id"])
        feat = state.get(p["id"])
        if force:
            reason = "forcé"
        elif feat is None:
            reason = "nouveau"
        elif feat["model_signature"] != signature or feat["dimension"] != config.FEATURE_DIM:
            reason = "configuration_modifiée"
        elif feat["image_sha256"] != sha:
            reason = "image_modifiée"
        else:
            skipped += 1
            continue
        todo.append({"id": p["id"], "path": path, "sha": sha, "reason": reason})
    return todo, skipped, sha_mismatch


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Indexation du catalogue (vecteurs MobileNetV2).")
    ap.add_argument("--force", action="store_true", help="recalcule tous les vecteurs")
    ap.add_argument("--dry-run", action="store_true", help="affiche ce qui serait calculé, sans charger le modèle")
    ap.add_argument("--batch-size", type=int, default=config.BATCH_SIZE)
    args = ap.parse_args(argv)

    try:
        conn = db.connect()
        added = db.ensure_feature_columns(conn)
    except CBIRError as exc:
        log(f"ERREUR base de données : {exc}")
        return 2
    if added:
        log(f"Migration additive de product_features : colonnes ajoutées {added}.")

    todo, skipped, sha_mismatch = plan_work(conn, args.force)
    total = skipped + len(todo)
    reasons = Counter(t["reason"] for t in todo)
    log(f"Catalogue : {total} produits | à calculer : {len(todo)} | déjà à jour : {skipped}")
    if reasons:
        log("  raisons : " + ", ".join(f"{k}={v}" for k, v in sorted(reasons.items())))
    if sha_mismatch:
        log(f"⚠ {len(sha_mismatch)} image(s) dont le SHA-256 diffère de products.image_sha256 "
            f"(ex. {sha_mismatch[:3]}) : le SHA actuel du fichier est utilisé.")
    if args.dry_run or not todo:
        log("Rien à faire." if not todo else "Mode --dry-run : aucun calcul effectué.")
        conn.close()
        return 0

    log(f"Chargement de MobileNetV2 ({config.WEIGHTS}) — premier lancement : téléchargement des poids…")
    t0 = time.perf_counter()
    try:
        extractor = get_extractor()
    except ModelLoadError as exc:
        log(f"ERREUR modèle : {exc}")
        conn.close()
        return 2
    model_load_s = time.perf_counter() - t0
    log(f"Modèle prêt en {model_load_s:.1f}s | signature de configuration : {extractor.signature}")

    try:
        from tqdm import tqdm
        bar = tqdm(total=len(todo), unit="img", desc="Indexation")
    except ImportError:  # tqdm absent : pas de barre, le reste fonctionne
        bar = None

    errors: list[dict] = []
    done = 0
    t_start = time.perf_counter()
    try:
        for start in range(0, len(todo), args.batch_size):
            chunk = todo[start:start + args.batch_size]
            arrays, ok_items = [], []
            for item in chunk:
                try:
                    arr, _ = load_model_input(item["path"])
                    arrays.append(arr)
                    ok_items.append(item)
                except CBIRError as exc:
                    errors.append({"product_id": item["id"], "stage": "image", "error": str(exc)})
            if arrays:
                try:
                    vectors = extractor.extract_arrays(np.stack(arrays), batch_size=args.batch_size)
                except Exception as exc:  # erreur TensorFlow sur le lot
                    for item in ok_items:
                        errors.append({"product_id": item["id"], "stage": "model", "error": repr(exc)})
                    vectors = []
                for item, vec in zip(ok_items, vectors):
                    try:
                        validate_vector(vec)
                        db.upsert_feature(conn, item["id"], vec, item["sha"], extractor.signature)
                        done += 1
                    except FeatureExtractionError as exc:
                        errors.append({"product_id": item["id"], "stage": "vector", "error": str(exc)})
                conn.commit()           # point de reprise : le lot est durablement enregistré
            if bar:
                bar.update(len(chunk))
    except KeyboardInterrupt:
        conn.commit()
        log("\nInterrompu : les lots déjà enregistrés sont conservés. Relancez la même commande pour reprendre.")
        return 130
    finally:
        if bar:
            bar.close()
        conn.commit()

    elapsed = time.perf_counter() - t_start
    n_features = conn.execute("SELECT COUNT(*) FROM product_features").fetchone()[0]
    conn.close()

    try:
        import keras, tensorflow as tf
        versions = {"tensorflow": tf.__version__, "keras": keras.__version__, "numpy": np.__version__}
    except Exception:
        versions = {}
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    config.INDEXING_REPORT.write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "signature": extractor.signature, "signature_parameters": config.model_signature_dict(),
        "products_total": total, "computed": done, "skipped_up_to_date": skipped,
        "reasons": dict(reasons), "errors": errors, "vectors_in_table": n_features,
        "sha_mismatch_with_products_table": sha_mismatch,
        "model_load_seconds": round(model_load_s, 2), "indexing_seconds": round(elapsed, 2),
        "batch_size": args.batch_size, "versions": versions, "python": sys.version.split()[0],
        "platform": platform.platform(),
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    log(f"\n✔ {done} vecteur(s) enregistré(s) en {elapsed:.1f}s ({n_features} au total dans product_features).")
    if errors:
        log(f"✖ {len(errors)} erreur(s) :")
        for e in errors[:10]:
            log(f"   - {e['product_id']} [{e['stage']}] {e['error']}")
        log(f"   Détails : {config.INDEXING_REPORT}")
        return 1
    log(f"Rapport : {config.INDEXING_REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
