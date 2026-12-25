"""Point d'entrée : ``python run.py`` puis http://127.0.0.1:5000"""
from __future__ import annotations

import os
import threading

from backend import create_app

app = create_app()


def _warmup() -> None:
    """Charge MobileNetV2 et l'index des 500 vecteurs en arrière-plan : la 1re recherche est alors rapide."""
    try:
        from cbir.features import get_extractor
        from cbir.search import get_catalog_index
        get_catalog_index()
        get_extractor().warmup()
        app.logger.info("Moteur CBIR prêt (modèle et index chargés).")
    except Exception as exc:                                    # le site reste utilisable sans recherche visuelle
        app.logger.error("Préchauffage du moteur CBIR impossible : %s", exc)
        print(f"[SmartShop] Préchauffage CBIR impossible ({type(exc).__name__}) — voir logs/smartshop.log")


if __name__ == "__main__":
    # Avec le rechargeur de Flask, le code s'exécute deux fois : on ne préchauffe que dans le processus serveur.
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    if app.config["WARMUP_ON_START"] and (not debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true"):
        threading.Thread(target=_warmup, daemon=True).start()
    print("SmartShop-CBIR → http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")), debug=debug, threaded=True)
