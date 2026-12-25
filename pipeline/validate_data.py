"""Vérification automatique de l'intégrité des données (phase 1).

Contrôles : CSV, répartition, images, doublons, images de test, prix, base SQLite.
Code de sortie : 0 si aucun échec (les avertissements sont tolérés), 1 sinon.

Usage :  python -m pipeline.validate_data
"""
from __future__ import annotations

import csv
import json
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone

from PIL import Image

from . import config
from .taxonomy import CATEGORIES, SUB_BY_KEY
from .utils import dhash, hamming, sha256_file

REQUIRED_PRODUCT_COLS = ["product_id", "name", "description", "brand", "category", "subcategory",
                         "category_slug", "subcategory_slug", "price", "currency",
                         "price_is_synthetic", "image_path", "image_sha256"]
REQUIRED_TEST_COLS = ["test_id", "category", "subcategory", "category_slug", "subcategory_slug",
                      "image_path", "image_sha256"]


class Checker:
    def __init__(self) -> None:
        self.results: list[dict] = []

    def add(self, level: str, name: str, detail: str = "") -> None:
        self.results.append({"level": level, "check": name, "detail": detail})
        icon = {"PASS": "✔", "WARN": "⚠", "FAIL": "✖"}[level]
        print(f"  {icon} [{level}] {name}" + (f" — {detail}" if detail else ""))

    def check(self, cond: bool, name: str, ok: str = "", ko: str = "", level: str = "FAIL") -> bool:
        self.add("PASS" if cond else level, name, ok if cond else ko)
        return cond

    def count(self, level: str) -> int:
        return sum(1 for r in self.results if r["level"] == level)


def read_csv(path) -> tuple[list[str], list[dict]]:
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        return reader.fieldnames or [], list(reader)


def inspect_images(rows, chk: Checker, label: str) -> tuple[dict[str, str], dict[str, int]]:
    """Vérifie existence, lisibilité, taille, SHA-256. Retourne ({id: sha}, {id: dhash})."""
    id_col = "product_id" if "product_id" in rows[0] else "test_id"
    missing, unreadable, small, sha_bad = [], [], [], []
    shas: dict[str, str] = {}
    hashes: dict[str, int] = {}
    for r in rows:
        path = config.DATA_DIR / r["image_path"]
        if not path.is_file():
            missing.append(r[id_col])
            continue
        try:
            with Image.open(path) as im:
                im.verify()
            with Image.open(path) as im:
                im.load()
                rgb = im.convert("RGB")
                if min(rgb.size) < config.MIN_IMAGE_SIDE:
                    small.append(r[id_col])
                hashes[r[id_col]] = dhash(rgb)
        except Exception:
            unreadable.append(r[id_col])
            continue
        actual = sha256_file(path)
        shas[r[id_col]] = actual
        if actual != r["image_sha256"]:
            sha_bad.append(r[id_col])
    chk.check(not missing, f"{label} : toutes les images existent", ko=f"manquantes : {missing[:5]}")
    chk.check(not unreadable, f"{label} : toutes les images sont lisibles", ko=f"illisibles : {unreadable[:5]}")
    chk.check(not small, f"{label} : taille minimale respectée (>= {config.MIN_IMAGE_SIDE}px)",
              ko=f"trop petites : {small[:5]}")
    chk.check(not sha_bad, f"{label} : SHA-256 conforme au CSV", ko=f"écarts : {sha_bad[:5]}")
    return shas, hashes


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="ascii", errors="backslashreplace")
    chk = Checker()

    # ------------------------------------------------------------------ CSV
    print("\n[1] Fichiers CSV")
    if not (config.PRODUCTS_CSV.exists() and config.TEST_CSV.exists()):
        print("ERREUR : CSV introuvables. Exécutez d'abord prepare_dataset.")
        return 1
    p_cols, products = read_csv(config.PRODUCTS_CSV)
    t_cols, tests = read_csv(config.TEST_CSV)
    chk.check(not [c for c in REQUIRED_PRODUCT_COLS if c not in p_cols], "products.csv : colonnes requises",
              ko=f"manquantes : {[c for c in REQUIRED_PRODUCT_COLS if c not in p_cols]}")
    chk.check(not [c for c in REQUIRED_TEST_COLS if c not in t_cols], "test_images.csv : colonnes requises",
              ko=f"manquantes : {[c for c in REQUIRED_TEST_COLS if c not in t_cols]}")
    if not products or not tests:
        chk.add("FAIL", "CSV non vides")
        return 1

    chk.check(len(products) == config.TOTAL_PRODUCTS, f"{config.TOTAL_PRODUCTS} produits",
              ok=f"{len(products)}", ko=f"{len(products)} trouvés")
    chk.check(len({r["product_id"] for r in products}) == len(products), "identifiants produits uniques")
    replacement_ids = [r["product_id"] for r in products
                       if any("\ufffd" in (value or "") for value in r.values())]
    chk.check(not replacement_ids, "CSV : aucun caractère de remplacement U+FFFD",
              ko=f"lignes à vérifier : {replacement_ids[:10]}", level="WARN")
    empty = [r["product_id"] for r in products
             if any(not (r.get(c) or "").strip() for c in ("name", "description", "brand", "category", "image_path"))]
    chk.check(not empty, "champs obligatoires non vides", ko=f"lignes concernées : {empty[:5]}")
    names = Counter(r["name"].strip().lower() for r in products)
    dup_names = [n for n, c in names.items() if c > 1]
    chk.check(not dup_names, "aucun nom de produit en double", ko=f"{len(dup_names)} doublons", level="WARN")

    # ------------------------------------------------------- répartition
    print("\n[2] Répartition")
    per_cat = Counter(r["category_slug"] for r in products)
    for cat in CATEGORIES:
        target = config.CATEGORY_TARGETS[cat.slug]
        chk.check(per_cat.get(cat.slug, 0) == target, f"catégorie {cat.name} = {target}",
                  ok=str(per_cat.get(cat.slug, 0)), ko=f"{per_cat.get(cat.slug, 0)} trouvés")
    per_sub = Counter(f"{r['category_slug']}/{r['subcategory_slug']}" for r in products)
    unknown = [k for k in per_sub if k not in SUB_BY_KEY]
    chk.check(not unknown, "sous-catégories connues de la taxonomie", ko=str(unknown))
    for cat in CATEGORIES:
        subs = {k: n for k, n in per_sub.items() if k.startswith(cat.slug + "/")}
        total = sum(subs.values()) or 1
        top_key, top_n = max(subs.items(), key=lambda kv: kv[1]) if subs else ("-", 0)
        chk.check(len(subs) >= 3, f"diversité {cat.name} : >= 3 sous-catégories",
                  ok=f"{len(subs)} sous-catégories", ko=f"seulement {len(subs)}", level="WARN")
        limit = config.MAX_SUB_SHARE + 0.05
        chk.check(top_n / total <= limit, f"diversité {cat.name} : aucune sous-catégorie > {limit:.0%}",
                  ok=f"max {top_n}/{total} ({top_key.split('/')[-1]})",
                  ko=f"{top_key} = {top_n}/{total}", level="WARN")
    print("\n    Répartition effective (catalogue) :")
    for cat in CATEGORIES:
        parts = sorted(((k.split('/')[-1], n) for k, n in per_sub.items() if k.startswith(cat.slug + "/")),
                       key=lambda kv: -kv[1])
        print(f"      {cat.name:<13} " + ", ".join(f"{k} {n}" for k, n in parts))

    # ------------------------------------------------------------- prix
    print("\n[3] Prix fictifs")
    bad_price, out_range, bad_cur = [], [], []
    for r in products:
        try:
            price = float(r["price"])
        except ValueError:
            bad_price.append(r["product_id"])
            continue
        if price <= 0:
            bad_price.append(r["product_id"])
        sub = SUB_BY_KEY.get(f"{r['category_slug']}/{r['subcategory_slug']}")
        if sub and not (sub.price_range[0] <= price <= sub.price_range[1]):
            out_range.append(r["product_id"])
        if r["currency"] != config.CURRENCY or r["price_is_synthetic"] != "1":
            bad_cur.append(r["product_id"])
    chk.check(not bad_price, "prix numériques et > 0", ko=str(bad_price[:5]))
    chk.check(not out_range, "prix dans la fourchette de leur sous-catégorie", ko=str(out_range[:5]))
    chk.check(not bad_cur, "devise MAD et marquage « prix fictif »", ko=str(bad_cur[:5]))

    # ----------------------------------------------------------- images
    print("\n[4] Images du catalogue")
    p_sha, p_hash = inspect_images(products, chk, "catalogue")
    chk.check(len(set(p_sha.values())) == len(p_sha), "catalogue : aucun doublon exact (SHA-256)")
    ids = list(p_hash)
    near = [(ids[i], ids[j]) for i in range(len(ids)) for j in range(i + 1, len(ids))
            if hamming(p_hash[ids[i]], p_hash[ids[j]]) <= config.PHASH_MAX_DISTANCE]
    chk.check(not near, "catalogue : aucun quasi-doublon (dHash)", ko=f"{len(near)} paires, ex. {near[:3]}")
    on_disk = sum(1 for _ in config.CATALOG_IMAGES_DIR.rglob("*.jpg"))
    chk.check(on_disk == len(products), "aucune image orpheline dans images/catalog",
              ok=f"{on_disk} fichiers", ko=f"{on_disk} fichiers pour {len(products)} produits")

    # ----------------------------------------------------- images de test
    print("\n[5] Images de test")
    chk.check(len(tests) == config.TOTAL_TEST, f"{config.TOTAL_TEST} images de test",
              ok=str(len(tests)), ko=f"{len(tests)} trouvées")
    t_cat = Counter(r["category_slug"] for r in tests)
    for cat in CATEGORIES:
        chk.check(t_cat.get(cat.slug, 0) == config.TEST_PER_CATEGORY,
                  f"test {cat.name} = {config.TEST_PER_CATEGORY}", ok=str(t_cat.get(cat.slug, 0)),
                  ko=f"{t_cat.get(cat.slug, 0)} trouvées")
    bad_t = [r["test_id"] for r in tests if f"{r['category_slug']}/{r['subcategory_slug']}" not in SUB_BY_KEY]
    chk.check(not bad_t, "test : catégories de référence connues", ko=str(bad_t[:5]))
    t_sha, t_hash = inspect_images(tests, chk, "test")
    chk.check(len({r["test_id"] for r in tests}) == len(tests), "identifiants de test uniques")
    chk.check(not (set(t_sha.values()) & set(p_sha.values())), "test ∩ catalogue = ∅ (SHA-256)")
    leaks = [(t, p) for t, th in t_hash.items() for p, ph in p_hash.items()
             if hamming(th, ph) <= config.PHASH_MAX_DISTANCE]
    chk.check(not leaks, "test ∩ catalogue = ∅ (quasi-doublons dHash)", ko=f"{len(leaks)} paires : {leaks[:3]}")
    p_rows = {r["source_row"] for r in products}
    chk.check(not ({r["source_row"] for r in tests} & p_rows), "test : lignes sources distinctes du catalogue")
    on_disk_t = sum(1 for _ in config.TEST_IMAGES_DIR.rglob("*.jpg"))
    chk.check(on_disk_t == len(tests), "aucune image orpheline dans images/test", ko=f"{on_disk_t} fichiers")

    # -------------------------------------------------------- SQLite
    print("\n[6] Base SQLite")
    if not config.DB_PATH.exists():
        chk.add("FAIL", "smartshop.db existe", "exécutez python -m pipeline.create_database")
    else:
        conn = sqlite3.connect(config.DB_PATH)
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            needed = {"categories", "subcategories", "products", "test_images", "product_features"}
            chk.check(needed <= tables, "tables requises présentes", ko=f"manquantes : {needed - tables}")
            chk.check(conn.execute("PRAGMA encoding").fetchone()[0].upper() == "UTF-8",
                      "SQLite : encodage UTF-8")
            chk.check(conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "PRAGMA integrity_check")
            fk = conn.execute("PRAGMA foreign_key_check").fetchall()
            chk.check(not fk, "PRAGMA foreign_key_check", ko=f"{len(fk)} violations")
            n_p = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
            n_t = conn.execute("SELECT COUNT(*) FROM test_images").fetchone()[0]
            chk.check(n_p == len(products), "products : lignes = CSV", ok=str(n_p), ko=f"{n_p} vs {len(products)}")
            chk.check(n_t == len(tests), "test_images : lignes = CSV", ok=str(n_t), ko=f"{n_t} vs {len(tests)}")
            replacement_db_ids = [r[0] for r in conn.execute(
                "SELECT id FROM products WHERE instr(name, char(65533)) > 0 "
                "OR instr(description, char(65533)) > 0 OR instr(brand, char(65533)) > 0")]
            chk.check(not replacement_db_ids, "SQLite : aucun caractère de remplacement U+FFFD",
                      ko=f"produits à vérifier : {replacement_db_ids[:10]}", level="WARN")
            db_ids = {r[0] for r in conn.execute("SELECT id FROM products")}
            chk.check(db_ids == {r["product_id"] for r in products}, "identifiants DB = CSV")
            gone = [p for (p,) in conn.execute("SELECT image_path FROM products")
                    if not (config.DATA_DIR / p).is_file()]
            chk.check(not gone, "products.image_path : fichiers existants", ko=str(gone[:5]))
            rows = conn.execute("""SELECT c.slug, COUNT(*) FROM products p
                                   JOIN categories c ON c.id = p.category_id GROUP BY c.slug""").fetchall()
            db_counts = dict(rows)
            chk.check(all(db_counts.get(c.slug) == config.CATEGORY_TARGETS[c.slug] for c in CATEGORIES),
                      "DB : effectifs par catégorie conformes aux quotas", ko=str(db_counts))
        finally:
            conn.close()

    # ---------------------------------------------------------- bilan
    n_pass, n_warn, n_fail = chk.count("PASS"), chk.count("WARN"), chk.count("FAIL")
    print(f"\nBilan : {n_pass} réussis, {n_warn} avertissement(s), {n_fail} échec(s)")
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    config.VALIDATION_REPORT.write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": {"pass": n_pass, "warn": n_warn, "fail": n_fail},
        "results": chk.results,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Rapport : {config.VALIDATION_REPORT}")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
