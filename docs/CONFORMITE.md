# Tableau de conformité au cahier des charges

Légende « vérification » : **Auto** = couvert par un test pytest exécuté (46 réussis) ; **Manuelle** = à vérifier visuellement dans le navigateur (non réalisable dans l'environnement de développement) ; **Réel CBIR** = nécessite MobileNetV2 + poids (tests `-m integration`, non exécutés dans l'environnement de développement faute de téléchargement des poids).

## Exigences obligatoires
| Exigence du professeur | Fonctionnalité | Fichier / module | Implémentation | Vérification |
|---|---|---|---|---|
| Accueil dynamique, zone de recherche identifiable | Héros + `_searchbox` | `index.html`, `_searchbox.html` | Faite | Auto (rendu) + Manuelle |
| Champ texte facultatif | `#q-input` | `_searchbox.html`, `search.js` | Faite | Manuelle |
| Sélection image ordinateur / caméra | parcourir, glisser-déposer, `capture` | `search.js` | Faite | Manuelle (caméra : smartphone requis) |
| Aperçu, remplacer, annuler | `#dz-preview` | `search.js` | Faite | Manuelle |
| Bouton activé si données disponibles | `refresh()` | `search.js` | Faite | Manuelle |
| Indicateur de chargement, message d'erreur clair | spinner, squelettes, `#search-error` | `_results.html`, `search.js` | Faite | Manuelle + Auto (messages API) |
| Grille de suggestions aléatoires multi-catégories | `/api/products/random` | `catalog_service.random_products`, `home.js` | Faite | Auto |
| Fiche produit | `/produit/<id>` | `pages.py`, `product.html` | Faite | Auto |
| Validation fichier (format, taille, vraie image) côté serveur | `save_upload`, `check_image_file` | `utils/uploads.py` | Faite | Auto (txt renommé, corrompu, vide, 11 Mo, GIF, PDF, trop petite) |
| Prétraitement + CNN pré-entraîné + vecteur | MobileNetV2, 224², 1280 D | `cbir/` (partie 1, inchangé) | Faite (partie 1) | Rapport partie 1 ; Réel CBIR |
| Comparaison cosinus, classement décroissant | `rank_by_similarity` | `cbir/search.py` (inchangé) | Faite (partie 1) | Auto (ordre, via API) ; Réel CBIR |
| Affichage image, nom, prix, infos, message si aucun résultat | cartes + état vide | `search.js`, `_results.html` | Faite | Auto (JSON `message`) + Manuelle |
| Vecteurs pré-calculés, pas de recalcul | index en cache, préchauffage | `cbir/search.py`, `run.py` | Faite | Rapport d'indexation partie 1 |
| Séparation front / back / BDD / module visuel | dossiers distincts | `frontend/`, `backend/`, `data/`, `cbir/` | Faite | – |
| API REST | 9 endpoints | `routes/api.py`, `docs/API.md` | Faite | Auto |
| Responsive | Bootstrap + CSS | `style.css` | Faite | Manuelle |
| Robustesse : fichiers invalides, trop grands, catalogue vide, réseau | erreurs 400/413/415/503, états vides, `api()` | `errors.py`, `main.js` | Faite | Auto (serveur) + Manuelle (réseau) |
| Sécurité côté serveur | voir `docs/WEB.md` §8 | `uploads.py`, `catalog_service.py` | Faite | Auto |
| Maintenabilité : modules + docs | docstrings, `docs/` | tout le code | Faite | Revue |
| Catalogue ≥ id, nom, catégorie, prix, chemin image | 500 produits SQLite | `data/smartshop.db` (partie 1) | Faite (partie 1) | Auto (compteurs) |
| Tests : rejet fichiers, classement, pertinence | pytest + évaluation | `tests/`, `data/reports/cbir_evaluation/` | Faite | Auto (46) ; pertinence : rapport partie 1 |
| Livrables : code, base, images de test, rapport, guide, démo | ZIP final | `docs/RAPPORT.md`, `INSTALLATION_WINDOWS.md`, `DEMO.md` | Faits (rapport en Markdown ; captures à insérer) | – |
| Expliquer classification vs similarité, vecteur, mesure, classement | page À propos, rapport, démo | `about.html`, `RAPPORT.md`, `DEMO.md` | Fait | Revue |
| Ressources externes citées | dataset, modèle, bibliothèques | `RAPPORT.md` §20, `DATASET.md` | Fait | Revue |

## Extensions facultatives
| Extension | État | Remarque |
|---|---|---|
| Filtres catégorie, prix, marque | Réalisés | disponibilité/stock : non (pas de donnée) |
| Recherche combinant texte et image | Réalisée | `search_service.combined_search` ; Auto (tests sur l'index réel, extracteur simulé) ; Réel CBIR |
| Score de similarité expliqué | Réalisé | encadré + page À propos |
| Espace administrateur | Non réalisé | hors périmètre |
| Mise à jour auto des vecteurs | Non réalisée au niveau web | existe en partie 1 (`index_catalog`, détection par SHA-256) |
| Comparaison de deux modèles | Non réalisée | |

## Fichiers ajoutés / modifiés
**Ajoutés** : `run.py`, `requirements-web.txt`, `pytest.ini`, `backend/**`, `frontend/**` (dont `static/vendor/` : Bootstrap 5.3.3 et Icons 1.11.3, licence MIT), `tests/**`, `docs/WEB.md`, `API.md`, `RAPPORT.md`, `INSTALLATION_WINDOWS.md`, `DEMO.md`, `CONFORMITE.md`.
**Modifiés** : `README.md` (statut des phases, arborescence, section « Application web », mention de l'API Flask ; contenu de la partie 1 conservé) ; `.gitignore` (+ `logs/`). Supprimés : les deux `.gitkeep` de `backend/` et `frontend/` (dossiers désormais remplis).
**Partie 1** (`cbir/`, `pipeline/`, `database/`, `data/`, `docs/CBIR.md`, `docs/DATASET.md`, `requirements*.txt` existants) : **aucune modification**.
