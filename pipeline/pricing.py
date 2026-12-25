"""Génération de prix FICTIFS (données de démonstration) en dirhams marocains.

Le dataset source ne contient aucun prix. Les prix sont donc tirés de manière
déterministe (graine = SEED + identifiant produit) dans une fourchette propre à
chaque sous-catégorie (voir ``taxonomy.py``), avec une distribution biaisée vers
les prix bas (plus réaliste), puis arrondis à des prix « psychologiques » :
  < 100 MAD      : multiple de 5      (ex. 45)
  100–999 MAD    : se termine par 9   (ex. 349)
  >= 1000 MAD    : se termine par 99  (ex. 2 499)
"""
from __future__ import annotations

import random

from . import config
from .taxonomy import SubCategory


def _charm(price: float) -> int:
    if price < 100:
        return max(5, int(round(price / 5.0)) * 5)
    if price < 1000:
        return int(round(price / 10.0)) * 10 - 1
    return int(round(price / 100.0)) * 100 - 1


def generate_price(product_id: str, sub: SubCategory) -> float:
    lo, hi = sub.price_range
    rng = random.Random(f"{config.SEED}:{product_id}")
    u = rng.random() ** 1.6                      # biais vers les prix bas
    raw = lo * (hi / lo) ** u                    # distribution log-uniforme
    price = _charm(raw)
    price = min(max(price, lo), hi)
    return float(price)
