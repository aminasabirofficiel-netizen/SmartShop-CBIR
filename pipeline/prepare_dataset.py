"""Phase 1 – Récupération (streaming), nettoyage, sélection et export du catalogue.

Étapes :
  1. Lecture en STREAMING du dataset Hugging Face (pas de téléchargement complet sur disque).
     Les candidats valides sont conservés dans un cache (data/_work), jusqu'à
     ``POOL_CAP_PER_SUB`` par sous-catégorie. Les sous-catégories rares n'étant connues
     qu'après lecture du flux, le parcours va en général jusqu'au bout du split.
  2. Filtrage : catégorie, produit neuf, texte latin, mots interdits, cohérence
     titre/catégorie, image valide, doublons exacts (SHA-256) et quasi-doublons (dHash).
  3. Sélection par catégorie (quotas dans config.CATEGORY_TARGETS) :
       - répartition ÉQUILIBRÉE entre sous-catégories « cœur » (les petites sont prises
         en entier, le reste est partagé à parts égales, avec un plafond de
         config.MAX_SUB_SHARE par sous-catégorie) ;
       - les sous-catégories « compléments » ne servent qu'en cas de manque ;
       - 10 images de test par catégorie, réparties proportionnellement et tirées
         d'entrées distinctes de celles du catalogue.
  4. Export : images, products.csv, test_images.csv, selection_report.json.

Usage :  python -m pipeline.prepare_dataset [options]
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

from . import config
from .pricing import generate_price
from .taxonomy import CATEGORIES, SUB_BY_KEY, SUBCATEGORIES, match_subcategory, subcategories_of
from .utils import (
    apportion,
    clean_text,
    dhash,
    encode_jpeg,
    hamming,
    has_blocked_word,
    image_quality_problem,
    is_latin_text,
    load_rgb_image,
    looks_like_code,
    read_jsonl,
    resize_for_storage,
    sha256_bytes,
    tiered_allocation,
    title_key,
)


def log(msg: str) -> None:
    print(msg, flush=True)


# =========================================================================== #
# 1. Pool de candidats
# =========================================================================== #
class PoolIndex:
    """Index en mémoire des candidats déjà acceptés (pour la déduplication)."""

    def __init__(self) -> None:
        self.entries: list[dict] = []
        self.sha: set[str] = set()
        self.dhashes: list[int] = []
        self.titles: set[str] = set()
        self.rows: set[str] = set()
        self.count: Counter = Counter()

    def add(self, entry: dict) -> None:
        self.entries.append(entry)
        self.sha.add(entry["sha256"])
        self.dhashes.append(int(entry["dhash"], 16))
        self.titles.add(title_key(entry["title"]))
        self.rows.add(entry["source_row"])
        self.count[entry["sub_key"]] += 1

    def near_duplicate(self, h: int) -> bool:
        return any(hamming(h, x) <= config.PHASH_MAX_DISTANCE for x in self.dhashes)

    def is_saturated(self) -> bool:
        """Toutes les sous-catégories ont atteint le plafond (cas rare)."""
        return all(self.count[s.key] >= config.POOL_CAP_PER_SUB for s in SUBCATEGORIES)

    def feasible_categories(self) -> int:
        """Nombre de catégories dont le quota (catalogue + test) est déjà atteignable."""
        ok = 0
        for cat in CATEGORIES:
            subs = subcategories_of(cat.slug)
            needed = config.CATEGORY_TARGETS[cat.slug] + config.TEST_PER_CATEGORY
            cap = int(config.MAX_SUB_SHARE * needed)
            core = {s.key: min(self.count[s.key], cap) for s in subs if not s.extra}
            extra = {s.key: min(self.count[s.key], cap) for s in subs if s.extra}
            _, missing = tiered_allocation(core, extra, needed)
            ok += missing == 0
        return ok


def load_pool() -> PoolIndex:
    index = PoolIndex()
    stale = 0
    for entry in read_jsonl(config.POOL_INDEX):
        if entry["sub_key"] not in SUB_BY_KEY:
            stale += 1
            continue
        if (config.DATA_DIR / entry["file"]).exists() and entry["sha256"] not in index.sha:
            index.add(entry)
    if stale:
        log(f"⚠ {stale} candidats d'une ancienne taxonomie ignorés (utilisez --reset pour repartir proprement).")
    return index


def load_state() -> dict:
    try:
        return json.loads(config.POOL_STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(**kw) -> None:
    config.WORK_DIR.mkdir(parents=True, exist_ok=True)
    config.POOL_STATE.write_text(json.dumps(kw, indent=2), encoding="utf-8")


def stream_rows(split: str, max_rows: int, shuffle_buffer: int):
    """Itère sur le dataset Hugging Face en streaming. Retourne (index_ligne, ligne)."""
    from datasets import Image as HFImage  # import tardif : inutile avec --skip-download
    from datasets import load_dataset

    ds = load_dataset(config.HF_DATASET_ID, split=split, streaming=True)
    ds = ds.cast_column("product_image", HFImage(decode=False))  # octets bruts, décodés à la demande
    if shuffle_buffer:
        ds = ds.shuffle(seed=config.SEED, buffer_size=shuffle_buffer)
    for idx, row in enumerate(ds):
        if max_rows and idx >= max_rows:
            return
        yield idx, row


def collect_pool(rows, index: PoolIndex, split: str, keyword_check: bool, stats: Counter) -> None:
    """Filtre les lignes du flux et ajoute les candidats valides au pool (sur disque)."""
    config.POOL_DIR.mkdir(parents=True, exist_ok=True)
    started = time.time()
    with open(config.POOL_INDEX, "a", encoding="utf-8") as pool_fh:
        for idx, row in rows:
            stats["rows_seen"] += 1
            if idx and idx % 2000 == 0:
                log(f"  … {idx:>6} lignes lues | catégories réalisables : "
                    f"{index.feasible_categories()}/{len(CATEGORIES)} | "
                    f"{len(index.entries)} candidats | {time.time() - started:.0f}s")

            path = (row.get("ground_truth_category") or "").strip()
            sub = match_subcategory(path)
            if sub is None:
                continue
            stats["category_matched"] += 1

            if row.get("ground_truth_is_secondhand"):
                stats["rej_secondhand"] += 1
                continue
            if index.count[sub.key] >= config.POOL_CAP_PER_SUB:
                stats["skipped_pool_full"] += 1
                continue
            source_row = f"{split}:{idx}"
            if source_row in index.rows:
                continue

            # ---- texte -------------------------------------------------------
            title = clean_text(row.get("product_title"), config.MAX_NAME_LEN)
            if len(title) < 3:
                stats["rej_title_empty"] += 1
                continue
            if not is_latin_text(title):
                stats["rej_non_latin"] += 1
                continue
            desc_full = clean_text(row.get("product_description"))
            if has_blocked_word(title) or has_blocked_word(desc_full[:300]):
                stats["rej_blocked_word"] += 1
                continue
            if keyword_check and not sub.matches_text(f"{title} {desc_full[:400]}"):
                stats["rej_keyword_mismatch"] += 1
                continue
            if title_key(title) in index.titles:
                stats["rej_dup_title"] += 1
                continue

            description = ""
            if len(desc_full) >= 10 and not looks_like_code(desc_full):
                description = clean_text(desc_full, config.MAX_DESC_LEN)
            else:
                stats["description_missing_or_code"] += 1
            brand = clean_text(row.get("ground_truth_brand"), 60)
            if brand and not is_latin_text(brand):
                brand = ""

            # ---- image -------------------------------------------------------
            image_field = row.get("product_image") or {}
            raw = image_field.get("bytes") if isinstance(image_field, dict) else None
            if not raw:
                stats["rej_no_image"] += 1
                continue
            img = load_rgb_image(raw)
            if img is None:
                stats["rej_invalid_image"] += 1
                continue
            problem = image_quality_problem(img)
            if problem:
                stats[f"rej_image_{problem}"] += 1
                continue
            img = resize_for_storage(img)
            jpeg = encode_jpeg(img)
            sha = sha256_bytes(jpeg)
            if sha in index.sha:
                stats["rej_dup_sha"] += 1
                continue
            h = dhash(img)
            if index.near_duplicate(h):
                stats["rej_dup_phash"] += 1
                continue

            # ---- acceptation -------------------------------------------------
            dest = config.POOL_DIR / sub.category / sub.slug / f"{sha[:16]}.jpg"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(jpeg)
            entry = {
                "sub_key": sub.key,
                "sha256": sha,
                "dhash": f"{h:016x}",
                "file": dest.relative_to(config.DATA_DIR).as_posix(),
                "title": title,
                "description": description,
                "brand": brand,
                "taxonomy_path": path,
                "source_row": source_row,
                "width": img.width,
                "height": img.height,
            }
            pool_fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            pool_fh.flush()
            index.add(entry)
            stats["accepted"] += 1

            if index.is_saturated():
                log(f"  ✔ Toutes les sous-catégories ont atteint le plafond (ligne {idx}). Arrêt du flux.")
                return


# =========================================================================== #
# 2. Sélection
# =========================================================================== #
def select_products(entries: list[dict]):
    """Retourne (catalogue, test, allocation, manques).

    catalogue / test : listes de tuples (SubCategory, entry).
    allocation : {sub_key: {tier, pool, catalog, test}} pour le rapport.
    """
    by_sub: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        by_sub[e["sub_key"]].append(e)

    catalog: list[tuple] = []
    test: list[tuple] = []
    allocation: dict[str, dict] = {}
    shortfalls: list[dict] = []

    for cat in CATEGORIES:
        target = config.CATEGORY_TARGETS[cat.slug]
        needed = target + config.TEST_PER_CATEGORY
        subs = subcategories_of(cat.slug)
        cap = int(config.MAX_SUB_SHARE * needed)       # diversité : plafond par sous-catégorie
        core_av = {s.key: min(len(by_sub[s.key]), cap) for s in subs if not s.extra}
        extra_av = {s.key: min(len(by_sub[s.key]), cap) for s in subs if s.extra}

        alloc, missing = tiered_allocation(core_av, extra_av, needed)
        if missing > 0:
            shortfalls.append({
                "category": cat.slug, "needed": needed, "missing": missing,
                "available_core": sum(core_av.values()), "available_extra": sum(extra_av.values()),
            })
            continue

        # images de test : répartition proportionnelle à l'allocation de la catégorie
        test_alloc = apportion(config.TEST_PER_CATEGORY, {k: v for k, v in alloc.items() if v > 0})
        for s in subs:
            n_total = alloc.get(s.key, 0)
            n_test = test_alloc.get(s.key, 0)
            n_cat = n_total - n_test
            items = by_sub[s.key][:n_total]            # ordre du flux (déterministe)
            catalog += [(s, e) for e in items[:n_cat]]
            test += [(s, e) for e in items[n_cat:]]
            allocation[s.key] = {"tier": "extra" if s.extra else "core",
                                 "pool": len(by_sub[s.key]), "catalog": n_cat, "test": n_test}
    return catalog, test, allocation, shortfalls


# =========================================================================== #
# 3. Export
# =========================================================================== #
CATALOG_FIELDS = [
    "product_id", "name", "description", "brand",
    "category", "subcategory", "category_slug", "subcategory_slug",
    "price", "currency", "price_is_synthetic",
    "image_path", "image_sha256", "source_taxonomy_path", "source_row",
]
TEST_FIELDS = [
    "test_id", "title", "category", "subcategory", "category_slug", "subcategory_slug",
    "image_path", "image_sha256", "source_taxonomy_path", "source_row",
]


def export_all(catalog, test) -> None:
    shutil.rmtree(config.CATALOG_IMAGES_DIR, ignore_errors=True)
    shutil.rmtree(config.TEST_IMAGES_DIR, ignore_errors=True)
    cat_name = {c.slug: c.name for c in CATEGORIES}

    product_rows = []
    for n, (sub, e) in enumerate(catalog, start=1):
        pid = f"P{n:04d}"
        dest = config.CATALOG_IMAGES_DIR / sub.category / sub.slug / f"{pid}.jpg"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(config.DATA_DIR / e["file"], dest)
        product_rows.append({
            "product_id": pid,
            "name": e["title"],
            "description": e["description"] or e["title"],
            "brand": e["brand"] or "Générique",
            "category": cat_name[sub.category],
            "subcategory": sub.name,
            "category_slug": sub.category,
            "subcategory_slug": sub.slug,
            "price": f"{generate_price(pid, sub):.2f}",
            "currency": config.CURRENCY,
            "price_is_synthetic": 1,
            "image_path": dest.relative_to(config.DATA_DIR).as_posix(),
            "image_sha256": e["sha256"],
            "source_taxonomy_path": e["taxonomy_path"],
            "source_row": e["source_row"],
        })

    test_rows = []
    for n, (sub, e) in enumerate(test, start=1):
        tid = f"T{n:03d}"
        dest = config.TEST_IMAGES_DIR / sub.category / sub.slug / f"{tid}.jpg"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(config.DATA_DIR / e["file"], dest)
        test_rows.append({
            "test_id": tid,
            "title": e["title"],
            "category": cat_name[sub.category],
            "subcategory": sub.name,
            "category_slug": sub.category,
            "subcategory_slug": sub.slug,
            "image_path": dest.relative_to(config.DATA_DIR).as_posix(),
            "image_sha256": e["sha256"],
            "source_taxonomy_path": e["taxonomy_path"],
            "source_row": e["source_row"],
        })

    for path, fields, rows in (
        (config.PRODUCTS_CSV, CATALOG_FIELDS, product_rows),
        (config.TEST_CSV, TEST_FIELDS, test_rows),
    ):
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)


def hf_revision() -> str | None:
    try:
        from huggingface_hub import HfApi

        return HfApi().dataset_info(config.HF_DATASET_ID).sha
    except Exception:
        return None


def write_report(index, catalog, test, allocation, shortfalls, stats, args) -> None:
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    per_cat = Counter(s.category for s, _ in catalog)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": config.HF_DATASET_ID,
        "dataset_revision": hf_revision(),
        "split": args.split,
        "parameters": {
            "seed": config.SEED, "category_targets": config.CATEGORY_TARGETS,
            "test_per_category": config.TEST_PER_CATEGORY, "pool_cap_per_sub": config.POOL_CAP_PER_SUB,
            "keyword_check": not args.no_keyword_check,
            "max_rows": args.max_rows, "shuffle_buffer": args.shuffle_buffer,
        },
        "stream_stats_this_run": dict(stats),
        "pool_candidates_per_subcategory": {k: v for k, v in sorted(index.count.items())},
        "catalog_per_category": dict(per_cat),
        "allocation": allocation,
        "extras_used": sorted(k for k, v in allocation.items()
                              if v["tier"] == "extra" and (v["catalog"] + v["test"]) > 0),
        "shortfalls": shortfalls,
        "totals": {"catalog": len(catalog), "test": len(test)},
    }
    config.SELECTION_REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


# =========================================================================== #
# Main
# =========================================================================== #
def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Prépare le catalogue SmartShop-CBIR (phase 1).")
    p.add_argument("--split", default=config.HF_SPLIT, help="split Hugging Face (défaut : train)")
    p.add_argument("--max-rows", type=int, default=0, help="limite de lignes lues (0 = illimité)")
    p.add_argument("--shuffle-buffer", type=int, default=0,
                   help="taille du tampon de mélange du flux (0 = ordre original, recommandé)")
    p.add_argument("--skip-download", action="store_true", help="n'utilise que le cache déjà collecté")
    p.add_argument("--reset", action="store_true", help="supprime le cache de candidats avant de commencer")
    p.add_argument("--no-keyword-check", action="store_true",
                   help="désactive le filtre de cohérence titre/catégorie")
    return p.parse_args(argv)


def print_allocation(allocation: dict) -> None:
    for cat in CATEGORIES:
        rows = [(k, v) for k, v in allocation.items() if k.startswith(cat.slug + "/")]
        n_cat = sum(v["catalog"] for _, v in rows)
        n_test = sum(v["test"] for _, v in rows)
        log(f"\n{cat.name} : {n_cat} produits + {n_test} images de test")
        for k, v in rows:
            if v["catalog"] + v["test"] == 0:
                continue
            tag = " (complément)" if v["tier"] == "extra" else ""
            log(f"   {SUB_BY_KEY[k].name:<34} {v['catalog']:>3} catalogue | {v['test']:>2} test "
                f"| disponibles : {v['pool']:>3}{tag}")


def main(argv=None) -> int:
    args = parse_args(argv)
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)

    if args.reset and config.WORK_DIR.exists():
        shutil.rmtree(config.WORK_DIR)
        log("Cache de candidats supprimé.")

    index = load_pool()
    log(f"Pool existant : {len(index.entries)} candidats.")
    stats: Counter = Counter()

    state = load_state()
    already = (state.get("completed") and state.get("split") == args.split
               and state.get("max_rows") == args.max_rows)
    if not args.skip_download and not already:
        log(f"Lecture en streaming de {config.HF_DATASET_ID} (split « {args.split} »).")
        log("Les sous-catégories rares exigent en général de parcourir tout le split : "
            "la reprise après interruption est possible (relancer la même commande).")
        try:
            rows = stream_rows(args.split, args.max_rows, args.shuffle_buffer)
            collect_pool(rows, index, args.split, not args.no_keyword_check, stats)
            save_state(completed=True, split=args.split, max_rows=args.max_rows,
                       rows_seen=stats["rows_seen"],
                       finished_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        except KeyboardInterrupt:
            log("Interrompu. Les candidats collectés sont conservés : relancez la commande pour reprendre.")
            return 2
        except Exception as exc:  # erreur réseau, etc.
            log(f"ERREUR pendant le flux : {exc!r}")
            log("Les candidats collectés sont conservés : relancez la commande pour reprendre.")
            return 2
    elif already:
        log("Flux déjà parcouru en entier lors d'une exécution précédente : réutilisation du cache "
            "(--reset pour tout refaire).")

    if not index.entries:
        log("Aucun candidat disponible. Lancez sans --skip-download.")
        return 2

    catalog, test, allocation, shortfalls = select_products(index.entries)

    if shortfalls:
        log("\n✖ Sélection impossible : candidats valides insuffisants (aucune donnée n'est inventée).")
        for s in shortfalls:
            log(f"   - {s['category']} : il faut {s['needed']} (catalogue + test), il manque {s['missing']} "
                f"(cœur disponible : {s['available_core']}, compléments : {s['available_extra']})")
        log("   Pistes : réduire le quota de cette catégorie dans config.CATEGORY_TARGETS, ajouter des")
        log("   sous-catégories dans pipeline/taxonomy.py, ou utiliser --no-keyword-check (plus de bruit).")
        write_report(index, catalog, test, allocation, shortfalls, stats, args)
        return 3

    export_all(catalog, test)
    write_report(index, catalog, test, allocation, shortfalls, stats, args)

    log(f"\n✔ {len(catalog)} produits et {len(test)} images de test exportés.")
    log(f"  - {config.PRODUCTS_CSV}")
    log(f"  - {config.TEST_CSV}")
    log(f"  - {config.SELECTION_REPORT}")
    print_allocation(allocation)
    if stats:
        log("\nStatistiques de ce passage :")
        for k, v in sorted(stats.items()):
            log(f"   {k:<30} {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
