"""Exceptions de l'API et gestion centralisée des erreurs (JSON pour /api, pages HTML sinon)."""
from __future__ import annotations

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from cbir.errors import (CatalogNotIndexedError, DatabaseSchemaError, FeatureExtractionError,
                         InvalidImageError, ModelLoadError)


class ApiError(Exception):
    """Erreur « métier » convertie en réponse JSON : statut HTTP, code court, message en français."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


# Messages affichables à l'utilisateur (jamais de chemins internes ni de traces).
_HTTP_MESSAGES = {
    400: "Requête invalide.",
    404: "La ressource demandée est introuvable.",
    405: "Méthode non autorisée pour cette adresse.",
    413: "Le fichier envoyé est trop volumineux (maximum 10 Mo).",
    415: "Type de fichier non pris en charge.",
    500: "Une erreur interne est survenue. Veuillez réessayer.",
    503: "Le service est momentanément indisponible.",
}


def error_payload(status: int, code: str, message: str) -> dict:
    return {"ok": False, "error": {"status": status, "code": code, "message": message}}


def _wants_json() -> bool:
    return request.path.startswith("/api/")


def _respond(status: int, code: str, message: str):
    if _wants_json():
        return jsonify(error_payload(status, code, message)), status
    template = "errors/404.html" if status == 404 else "errors/error.html"
    return render_template(template, status=status, message=message), status


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ApiError)
    def _api_error(exc: ApiError):
        return _respond(exc.status, exc.code, exc.message)

    @app.errorhandler(InvalidImageError)
    def _invalid_image(exc):
        # Les messages d'InvalidImageError sont rédigés pour l'utilisateur, mais peuvent citer un
        # chemin de fichier : on n'en conserve que le texte sans chemin.
        return _respond(400, "invalid_image", _clean_cbir_message(str(exc)))

    @app.errorhandler(ModelLoadError)
    def _model(exc):
        app.logger.error("Modèle indisponible : %s", exc)
        return _respond(503, "model_unavailable",
                        "Le moteur de recherche visuelle est momentanément indisponible. "
                        "Vous pouvez utiliser la recherche textuelle et le catalogue.")

    @app.errorhandler(CatalogNotIndexedError)
    def _not_indexed(exc):
        app.logger.error("Catalogue non indexé : %s", exc)
        return _respond(503, "catalog_not_indexed",
                        "L'index visuel du catalogue n'est pas disponible. Contactez l'administrateur.")

    @app.errorhandler(DatabaseSchemaError)
    def _db(exc):
        app.logger.error("Base de données : %s", exc)
        return _respond(503, "database_unavailable", "La base de données est momentanément indisponible.")

    @app.errorhandler(FeatureExtractionError)
    def _features(exc):
        app.logger.error("Extraction de caractéristiques : %s", exc)
        return _respond(500, "feature_extraction_failed", "L'analyse de l'image a échoué. Essayez une autre image.")

    @app.errorhandler(HTTPException)
    def _http(exc: HTTPException):
        status = exc.code or 500
        return _respond(status, exc.name.lower().replace(" ", "_"), _HTTP_MESSAGES.get(status, "Erreur."))

    @app.errorhandler(Exception)
    def _unexpected(exc: Exception):
        app.logger.exception("Erreur inattendue sur %s %s", request.method, request.path)
        return _respond(500, "internal_error", _HTTP_MESSAGES[500])


def _clean_cbir_message(message: str) -> str:
    """Retire un éventuel chemin de fichier d'un message du moteur (ex. « Fichier introuvable : /tmp/x »)."""
    if message.startswith("Fichier introuvable"):
        return "Le fichier image est introuvable."
    # « Ce n'est pas une image valide (ou est corrompu) : nom.jpg » -> sans le nom interne
    if " : " in message and ("corrompu" in message):
        return message.split(" : ")[0] + "."
    return message
