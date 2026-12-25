"""Extraction des vecteurs de caractéristiques avec MobileNetV2 (TensorFlow/Keras).

* MobileNetV2 pré-entraîné sur ImageNet, ``include_top=False``, ``pooling="avg"`` :
  chaque image produit un vecteur de 1 280 valeurs ; aucune couche de classification.
* Aucun entraînement, aucun fine-tuning.
* Prétraitement officiel ``keras.applications.mobilenet_v2.preprocess_input``.
* Normalisation L2 : le produit scalaire de deux vecteurs est alors leur similarité cosinus.
* Le modèle est chargé UNE seule fois (singleton ``get_extractor``).
"""
from __future__ import annotations

import os
import threading

# Variables à définir AVANT l'import de TensorFlow : moins de logs, résultats numériques stables.
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")

import numpy as np

from . import config
from .errors import FeatureExtractionError, ModelLoadError


def l2_normalize(x: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    """Normalise chaque ligne (ou le vecteur) à une norme L2 égale à 1."""
    x = np.asarray(x, dtype=np.float32)
    norms = np.linalg.norm(x, axis=-1, keepdims=True)
    return (x / np.maximum(norms, eps)).astype(np.float32)


def validate_vector(vec: np.ndarray, tol: float = 1e-3) -> None:
    """Vérifie dimension, valeurs finies et norme L2 ≈ 1. Lève ``FeatureExtractionError``."""
    v = np.asarray(vec)
    if v.shape != (config.FEATURE_DIM,):
        raise FeatureExtractionError(f"Dimension inattendue {v.shape}, attendu ({config.FEATURE_DIM},).")
    if not np.all(np.isfinite(v)):
        raise FeatureExtractionError("Le vecteur contient des valeurs non finies (NaN/inf).")
    norm = float(np.linalg.norm(v))
    if abs(norm - 1.0) > tol:
        raise FeatureExtractionError(f"Norme L2 = {norm:.5f} (attendu 1 ± {tol}).")


class FeatureExtractor:
    """Enveloppe MobileNetV2 : tableaux d'images prétraités -> vecteurs L2 (N, 1280)."""

    def __init__(self) -> None:
        self.weights = config.WEIGHTS
        self.signature = config.model_signature()
        self._model = None
        self._preprocess = None
        self._build()

    def _build(self) -> None:
        try:
            import keras
            from keras.applications import MobileNetV2
            from keras.applications.mobilenet_v2 import preprocess_input

            size = config.INPUT_SIZE
            self._model = MobileNetV2(
                input_shape=(size, size, 3), alpha=config.ALPHA, include_top=False,
                weights=self.weights, pooling=config.POOLING,
            )
            self._preprocess = preprocess_input
            self.keras_version = keras.__version__
        except Exception as exc:
            raise ModelLoadError(
                "Impossible de charger MobileNetV2. Vérifiez l'installation de TensorFlow "
                "(pip install -r requirements-cbir.txt) et la connexion Internet au premier lancement "
                "(téléchargement des poids ImageNet, mis ensuite en cache dans ~/.keras). "
                f"Détail : {exc!r}") from exc
        out_dim = self._model.output_shape[-1]
        if out_dim != config.FEATURE_DIM:
            raise ModelLoadError(f"Dimension de sortie {out_dim} ≠ {config.FEATURE_DIM} attendue.")

    def extract_arrays(self, arrays: np.ndarray, batch_size: int | None = None) -> np.ndarray:
        """Tableau (N, 224, 224, 3) float32 dans [0, 255] -> vecteurs L2 (N, 1280) float32."""
        arrays = np.asarray(arrays, dtype=np.float32)
        expected = (config.INPUT_SIZE, config.INPUT_SIZE, 3)
        if arrays.ndim != 4 or arrays.shape[1:] != expected:
            raise FeatureExtractionError(f"Forme d'entrée {arrays.shape}, attendu (N, {expected[0]}, {expected[1]}, 3).")
        batch_size = batch_size or config.BATCH_SIZE
        outputs = []
        for start in range(0, len(arrays), batch_size):
            chunk = self._preprocess(arrays[start:start + batch_size].copy())
            outputs.append(np.asarray(self._model.predict(chunk, batch_size=len(chunk), verbose=0)))
        return l2_normalize(np.concatenate(outputs, axis=0))

    def warmup(self) -> None:
        """Premier passage (tracé du graphe) pour les tailles de lot 1 : à faire avant toute mesure de temps."""
        size = config.INPUT_SIZE
        self.extract_arrays(np.zeros((1, size, size, 3), dtype=np.float32))


_extractor: FeatureExtractor | None = None
_lock = threading.Lock()


def get_extractor() -> FeatureExtractor:
    """Retourne l'extracteur partagé, en le construisant au premier appel (thread-safe)."""
    global _extractor
    if _extractor is None or _extractor.signature != config.model_signature():
        with _lock:
            if _extractor is None or _extractor.signature != config.model_signature():
                _extractor = FeatureExtractor()
    return _extractor
