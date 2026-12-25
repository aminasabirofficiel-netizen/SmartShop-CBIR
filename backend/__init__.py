"""SmartShop-CBIR – partie web (Flask). Fabrique d'application : ``create_app()``."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from flask import Flask

from . import config as default_config
from .errors import register_error_handlers
from .routes import register_routes


def _setup_logging(app: Flask) -> None:
    """Journal technique dans logs/smartshop.log (les détails ne sont jamais envoyés au client)."""
    log_dir = app.config["LOG_DIR"]
    if not log_dir:
        return
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_dir / "smartshop.log", maxBytes=1_000_000, backupCount=2,
                                  encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.setLevel(logging.INFO)
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)


def create_app(overrides: dict | None = None) -> Flask:
    """Crée l'application. ``overrides`` permet aux tests de changer la configuration."""
    app = Flask(__name__,
                template_folder=str(default_config.FRONTEND_DIR / "templates"),
                static_folder=str(default_config.FRONTEND_DIR / "static"),
                static_url_path="/static")
    app.config.from_object(default_config)
    if overrides:
        app.config.update(overrides)
    app.json.ensure_ascii = False          # accents lisibles dans les réponses JSON
    app.json.sort_keys = False
    _setup_logging(app)
    register_error_handlers(app)
    register_routes(app)
    return app
