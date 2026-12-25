"""Enregistrement des blueprints."""
from __future__ import annotations

from flask import Flask


def register_routes(app: Flask) -> None:
    from .api import api_bp
    from .pages import pages_bp
    app.register_blueprint(api_bp, url_prefix="/api")
    app.register_blueprint(pages_bp)
