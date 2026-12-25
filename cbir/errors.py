"""Exceptions du moteur CBIR (faciles à convertir en réponses HTTP en phase 3)."""
from __future__ import annotations


class CBIRError(Exception):
    """Classe de base des erreurs du moteur CBIR."""


class InvalidImageError(CBIRError, ValueError):
    """Image requête invalide : fichier absent, format/taille non acceptés, image corrompue.

    Le message est rédigé pour pouvoir être affiché tel quel à l'utilisateur.
    """


class ModelLoadError(CBIRError):
    """Impossible de construire MobileNetV2 (TensorFlow absent, poids non téléchargeables…)."""


class FeatureExtractionError(CBIRError):
    """Vecteur de caractéristiques invalide (dimension, valeurs non finies, norme nulle)."""


class CatalogNotIndexedError(CBIRError):
    """Aucun vecteur exploitable en base : exécuter ``python -m cbir.index_catalog``."""


class DatabaseSchemaError(CBIRError):
    """La base SQLite est absente ou son schéma ne correspond pas à celui attendu."""
