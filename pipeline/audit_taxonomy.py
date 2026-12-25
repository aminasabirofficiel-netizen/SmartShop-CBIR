"""Audit des catégories réellement disponibles dans le dataset (sans télécharger les images).

Parcourt le dataset en streaming en ne lisant (si possible) que les colonnes texte, puis
indique, pour chaque sous-catégorie SmartShop :
  * le nombre de lignes dont le chemin taxonomique correspond ;
  * les rejets par filtre (occasion, texte, mots-clés) et le nombre de lignes retenues ;
  * les chemins taxonomiques les plus fréquents (pour vérifier les regex) ;
puis simule, par catégorie, la répartition qu'obtiendrait la sélection (avant rejets
liés aux images), et liste les préfixes taxonomiques non couverts.

Usage :  python -m pipeline.audit_taxonomy [--max-rows N]
"""
from __future__ import annotations

import argparse
import itertools
import sys
from collections import Counter, defaultdict

from . import config
from .taxonomy import CATEGORIES, SUBCATEGORIES, match_subcategory, subcategories_of
from .utils import clean_text, has_blocked_word, is_latin_text, tiered_allocation

COLUMNS = ["product_title", "product_description", "ground_truth_category",
           "ground_truth_brand", "ground_truth_is_secondhand"]
ROOTS = ("Electronics", "Apparel & Accessories", "Health & Beauty", "Furniture",
         "Home & Garden", "Toys & Games", "Luggage & Bags", "Cameras & Optics")


def open_stream(split: str):
    from datasets import load_dataset

    try:
        ds = load_dataset(config.HF_DATASET_ID, split=split, streaming=True, columns=COLUMNS)
        it = iter(ds)
        first = next(it)                      # force l'évaluation pour détecter une erreur éventuelle
        print("Lecture des colonnes texte uniquement (images non téléchargées).")
        return itertools.chain([first], it)
    except Exception as exc:
        print(f"(Lecture par colonnes indisponible : {exc!r}\n"
              f" Repli : flux complet, plus lent car les images sont aussi lues.)")
        ds = load_dataset(config.HF_DATASET_ID, split=split, streaming=True)
        return iter(ds)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Audit de la taxonomie du dataset.")
    p.add_argument("--split", default=config.HF_SPLIT)
    p.add_argument("--max-rows", type=int, default=0, help="limite de lignes (0 = tout le split)")
    args = p.parse_args(argv)

    matched: Counter = Counter()
    kept: Counter = Counter()
    rej: dict[str, Counter] = defaultdict(Counter)
    leaf_paths: dict[str, Counter] = defaultdict(Counter)
    uncovered: Counter = Counter()
    total = 0

    print(f"Audit de {config.HF_DATASET_ID} / {args.split} …")
    for idx, row in enumerate(open_stream(args.split)):
        if args.max_rows and idx >= args.max_rows:
            break
        total += 1
        if idx and idx % 5000 == 0:
            print(f"  … {idx} lignes", flush=True)
        path = (row.get("ground_truth_category") or "").strip()
        sub = match_subcategory(path)
        if sub is None:
            if path.startswith(ROOTS):
                uncovered[" > ".join(path.split(" > ")[:3])] += 1
            continue
        matched[sub.key] += 1
        leaf_paths[sub.key][path] += 1

        title = clean_text(row.get("product_title"), config.MAX_NAME_LEN)
        desc = clean_text(row.get("product_description"))
        if row.get("ground_truth_is_secondhand"):
            rej[sub.key]["occasion"] += 1
        elif len(title) < 3 or not is_latin_text(title) or has_blocked_word(title) or has_blocked_word(desc[:300]):
            rej[sub.key]["texte"] += 1
        elif not sub.matches_text(f"{title} {desc[:400]}"):
            rej[sub.key]["mots-clés"] += 1
        else:
            kept[sub.key] += 1

    lines: list[str] = [f"Audit : {total} lignes lues dans {config.HF_DATASET_ID} ({args.split})", ""]
    lines.append(f"{'Sous-catégorie':<40}{'chemin':>7}{'occas.':>8}{'texte':>7}{'m-clés':>8}{'retenus':>9}")
    lines.append("-" * 80)
    for cat in CATEGORIES:
        lines.append(f"[{cat.name}]")
        for s in subcategories_of(cat.slug):
            r = rej[s.key]
            tag = " (compl.)" if s.extra else ""
            lines.append(f"  {s.key + tag:<38}{matched[s.key]:>7}{r['occasion']:>8}{r['texte']:>7}"
                         f"{r['mots-clés']:>8}{kept[s.key]:>9}")

    lines += ["", "Simulation de la sélection (effectifs retenus, AVANT rejets liés aux images/doublons) :"]
    for cat in CATEGORIES:
        subs = subcategories_of(cat.slug)
        target = config.CATEGORY_TARGETS[cat.slug]
        needed = target + config.TEST_PER_CATEGORY
        cap = int(config.MAX_SUB_SHARE * needed)
        core = {s.key: min(kept[s.key], cap) for s in subs if not s.extra}
        extra = {s.key: min(kept[s.key], cap) for s in subs if s.extra}
        alloc, missing = tiered_allocation(core, extra, needed)
        status = "RÉALISABLE" if missing == 0 else f"INSUFFISANT (manque {missing})"
        lines.append(f"  {cat.name}: objectif {target} + {config.TEST_PER_CATEGORY} test = {needed} | "
                     f"cœur disponible {sum(core.values())} | compléments {sum(extra.values())} | {status}")
        parts = sorted(((k.split('/')[-1], n) for k, n in alloc.items() if n > 0), key=lambda kv: -kv[1])
        lines.append("      " + ", ".join(f"{k} {n}" for k, n in parts))
        margin = sum(core.values()) + sum(extra.values()) - needed
        if missing == 0 and margin < 0.15 * needed:
            lines.append("      ⚠ marge faible : des rejets d'images/doublons pourraient causer un manque")

    lines += ["", "Chemins les plus fréquents par sous-catégorie (vérifier la pertinence) :"]
    for s in SUBCATEGORIES:
        lines.append(f"  {s.key}")
        for path, n in leaf_paths[s.key].most_common(5):
            lines.append(f"      {n:>5}  {path}")
        if not leaf_paths[s.key]:
            lines.append("      (aucun chemin ne correspond)")
    lines += ["", "Préfixes taxonomiques NON couverts (alternatives possibles) :"]
    for prefix, n in uncovered.most_common(30):
        lines.append(f"  {n:>6}  {prefix}")

    report = "\n".join(lines)
    print("\n" + report)
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    config.AUDIT_REPORT.write_text(report, encoding="utf-8")
    print(f"\nRapport enregistré : {config.AUDIT_REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
