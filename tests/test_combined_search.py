"""Recherche combinée texte + image : le texte filtre TOUT le catalogue, l'image classe les candidats.
Extracteur simulé (vecteur d'un produit connu) : l'index, le filtrage et le classement sont réels."""
from __future__ import annotations

import numpy as np
import pytest

from backend.services import search_service
from cbir import search as cbir_search


class FakeExtractor:
    def __init__(self, vec):
        self.vec = vec

    def extract_arrays(self, arrays):
        return self.vec[None, :]


@pytest.fixture()
def index():
    return cbir_search.get_catalog_index()


def _use_vector_of(monkeypatch, index, product_id):
    row = int(np.flatnonzero(index.ids == product_id)[0])
    monkeypatch.setattr(search_service, "get_extractor", lambda: FakeExtractor(index.matrix[row].copy()))
    return row


def test_combined_filters_whole_catalog_then_ranks(post_image, jpg_bytes, monkeypatch, index):
    mode_ids = [m["product_id"] for m in index.meta if m["category_slug"] == "mode"]
    query_pid = mode_ids[0]
    _use_vector_of(monkeypatch, index, query_pid)
    body = post_image(jpg_bytes, category="mode").get_json()
    assert body["ok"] and body["mode"] == "combined" and body["n_candidates"] == 140
    assert body["count"] == 10 and {r["category_slug"] for r in body["results"]} == {"mode"}   # 10 produits « mode » même si le top 10 global n'en contient pas 10
    sims = [r["similarity"] for r in body["results"]]
    assert sims == sorted(sims, reverse=True) and body["results"][0]["product_id"] == query_pid
    assert abs(sims[0] - 1.0) < 1e-3
    assert len({r["product_id"] for r in body["results"]}) == 10


def test_combined_with_text_keyword(post_image, jpg_bytes, monkeypatch, index):
    _use_vector_of(monkeypatch, index, "P0001")
    body = post_image(jpg_bytes, q="samsung", top_k="50").get_json()
    assert body["ok"] and 0 < body["count"] == body["n_candidates"]
    assert all("samsung" in (r["brand"] + r["name"]).lower() for r in body["results"])


def test_combined_text_without_candidates(post_image, jpg_bytes, monkeypatch, index):
    _use_vector_of(monkeypatch, index, "P0001")
    body = post_image(jpg_bytes, q="zzzzqqqq").get_json()
    assert body["ok"] and body["count"] == 0 and body["results"] == [] and "Aucun produit" in body["message"]


def test_combined_threshold_gives_message(post_image, jpg_bytes, monkeypatch, index):
    _use_vector_of(monkeypatch, index, "P0001")
    body = post_image(jpg_bytes, category="jouets", min_similarity="1").get_json()
    assert body["ok"] and body["count"] == 0 and body["message"]
