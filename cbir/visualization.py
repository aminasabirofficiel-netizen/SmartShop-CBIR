"""Visualisations Matplotlib : image requête + résultats avec leurs scores de similarité."""
from __future__ import annotations

import textwrap
from pathlib import Path

import matplotlib

from . import config

COLORS = {"same_sub": "#2e7d32", "same_cat": "#ef6c00", "other": "#c62828"}


def _imread(path):
    from PIL import Image
    with Image.open(path) as im:
        return im.convert("RGB").copy()


def plot_query_results(query_path, results, output_path, reference: dict | None = None,
                       title: str | None = None, show: bool = False) -> Path:
    """Enregistre une figure : requête à gauche, résultats (2 x 5) à droite.

    ``reference`` (facultatif) = {"category_slug": ..., "subcategory_slug": ...} de la requête ; les
    cadres des résultats sont alors colorés : vert = même sous-catégorie, orange = même catégorie
    mais autre sous-catégorie, rouge = autre catégorie.
    """
    if not show:
        matplotlib.use("Agg", force=True)
    import matplotlib.pyplot as plt

    n = len(results)
    cols = 5
    rows_n = max(1, -(-n // cols))
    fig = plt.figure(figsize=(17, 3.9 * max(rows_n, 2) / 2 + 1.3))
    gs = fig.add_gridspec(rows_n, cols + 2, width_ratios=[2.2, 0.15] + [1] * cols, wspace=0.12, hspace=0.55)

    ax = fig.add_subplot(gs[:, 0])
    ax.imshow(_imread(query_path))
    ax.set_title("Image requête", fontsize=12, fontweight="bold")
    ax.axis("off")

    for i, r in enumerate(results):
        ax = fig.add_subplot(gs[i // cols, 2 + i % cols])
        ax.imshow(_imread(config.DATA_DIR / r["image_path"]))
        ax.set_xticks([]); ax.set_yticks([])
        color = "#9e9e9e"
        if reference:
            if r["subcategory_slug"] == reference["subcategory_slug"] and r["category_slug"] == reference["category_slug"]:
                color = COLORS["same_sub"]
            elif r["category_slug"] == reference["category_slug"]:
                color = COLORS["same_cat"]
            else:
                color = COLORS["other"]
        for spine in ax.spines.values():
            spine.set_edgecolor(color); spine.set_linewidth(4 if reference else 1)
        name = textwrap.shorten(r["name"], width=38, placeholder="…")
        sub = textwrap.shorten(r["subcategory"], width=26, placeholder="…")
        ax.set_title(f"#{r['rank']}  cos = {r['similarity']:.3f}\n{textwrap.fill(name, 21)}\n"
                     f"{sub} · {r['price']:.0f} {r['currency']}", fontsize=7.5, pad=6)
    fig.suptitle(title or "Produits les plus similaires (similarité cosinus, pas une probabilité)",
                 fontsize=12, fontweight="bold", y=1.08)
    if reference:
        from matplotlib.patches import Patch
        fig.legend(handles=[Patch(color=COLORS["same_sub"], label="même sous-catégorie"),
                            Patch(color=COLORS["same_cat"], label="même catégorie, autre sous-catégorie"),
                            Patch(color=COLORS["other"], label="autre catégorie")],
                   loc="lower center", ncol=3, fontsize=9, frameon=False)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=110, bbox_inches="tight")
    if show:
        plt.show()
    plt.close(fig)
    return out
