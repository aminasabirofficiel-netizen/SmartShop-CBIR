# Partie web – architecture Flask, API et intégration CBIR

Cette partie (back-end Flask + front-end Bootstrap/JavaScript) s'appuie sur la partie Data Science **sans la modifier** :
aucun fichier de `cbir/`, `pipeline/`, `database/` ni de `data/` n'a été changé.

## 1. Architecture

```
Navigateur (HTML · Bootstrap · JS fetch)
        │  pages Jinja2 + appels JSON
        ▼
Flask  backend/
  routes/pages.py   → pages HTML et service des images du catalogue
  routes/api.py     → API REST (/api/…)
  services/         → catalog_service (SQLite) · search_service (adaptateur CBIR)
  utils/            → uploads (fichiers sécurisés) · params (validation)
  errors.py         → ApiError + gestionnaires d'erreurs centralisés
        │ appels Python directs
        ▼
cbir/search.py  (moteur existant)  →  MobileNetV2 (singleton) + index des 500 vecteurs (cache)
        │
        ▼
data/smartshop.db (+ data/images/)
```

## 2. Rôle de chaque fichier ajouté

| Fichier | Rôle |
|---|---|
| `run.py` | lance Flask sur 127.0.0.1:5000 ; préchauffe le modèle et l'index dans un thread (désactivable : `SMARTSHOP_WARMUP=0`) |
| `backend/__init__.py` | fabrique `create_app()` : configuration, journal, erreurs, blueprints |
| `backend/config.py` | configuration centralisée ; **reprend** les limites de `cbir/config.py` (formats, 10 Mo, dimensions) |
| `backend/errors.py` | `ApiError`, conversion des exceptions du moteur (`InvalidImageError`→400, `ModelLoadError`/`CatalogNotIndexedError`/`DatabaseSchemaError`→503…), erreurs 404/405/413/500 en JSON (pour `/api`) ou en page HTML |
| `backend/routes/api.py` | les endpoints REST |
| `backend/routes/pages.py` | `/`, `/catalogue`, `/produit/<id>`, `/recherche-image`, `/a-propos`, `/images/<chemin>` |
| `backend/services/catalog_service.py` | requêtes SQLite paramétrées (lecture seule) : listes, filtres, tri, pagination, fiches, aléatoire, catégories |
| `backend/services/search_service.py` | adaptateur vers `cbir.search` : recherche visuelle, recherche combinée, recherche « à partir d'un produit » |
| `backend/utils/uploads.py` | réception sécurisée d'une image, fichier temporaire garanti supprimé |
| `backend/utils/params.py` | validation des paramètres (entiers, nombres, slugs, listes blanches) |
| `frontend/templates/*.html` | `base`, `index`, `catalogue`, `product`, `search`, `about`, `_searchbox`, `_results`, `errors/` |
| `frontend/static/css/style.css` | thème (blanc, bleu nuit, bleu/violet) |
| `frontend/static/js/*.js` | `main` (utilitaires, carte produit), `home`, `catalogue`, `product`, `search` (import, aperçu, appel API, résultats) |
| `frontend/static/vendor/` | Bootstrap 5.3.3 et Bootstrap Icons 1.11.3 **copiés localement** (fonctionne sans Internet) |
| `tests/` | tests pytest (unitaires avec mock, combinée, intégration réelle) |

## 3. Routes et endpoints
Pages : voir ci-dessus. API : voir **`docs/API.md`** (paramètres, codes, exemples).

## 4. Requêtes SQLite (`catalog_service.py`)
* Connexion **en lecture seule** (`file:…?mode=ro`) : l'application web ne peut pas modifier `smartshop.db`. Elle est fermée dans un `finally`.
* Requêtes paramétrées (`?`) ; seuls des fragments SQL écrits dans le code (`ORDER BY`) sont assemblés, choisis dans une **liste blanche** (`SORTS`).
* Recherche textuelle : fonction SQL `fold()` (minuscules + suppression des accents) enregistrée sur la connexion ; chaque mot est cherché par `LIKE … ESCAPE '\'` dans nom, marque, catégorie, sous-catégorie, description (mots combinés par ET). Les caractères `%` et `_` saisis sont échappés.
* Jointures `products → categories → subcategories` ; pagination `LIMIT/OFFSET` ; compteur `COUNT(*)` avec le même `WHERE`.
* Suggestions aléatoires : `ORDER BY RANDOM() LIMIT ?` **par catégorie**, puis mélange (diversité garantie).

## 5. Intégration du moteur CBIR
* **Recherche visuelle** : `search_service.visual_search` appelle `cbir.search.search_similar_products(image_path, top_k, min_similarity)` (signature vérifiée : `image_path, top_k=10, min_similarity=None, db_path=None`). Les champs retournés (`results`, `count`, `top_k`, `min_similarity`, `message`, `similarity_metric`, `similarity_note`, `timings_ms`, …) sont transmis tels quels ; l'adaptateur ajoute seulement `id`, `image_url`, `url` à chaque résultat et retire `query.image_path` (chemin local).
* **Cache** : le moteur garde MobileNetV2 (`get_extractor`, singleton) et la matrice 500 × 1280 (`get_catalog_index`, rechargée seulement si le fichier SQLite change). `run.py` les charge au démarrage pour que la première recherche soit rapide. Aucun vecteur n'est recalculé par une recherche.
* **Recherche combinée** (extension facultative) : `search_service.combined_search`. Le texte sélectionne les produits candidats dans SQLite (tout le catalogue), puis on réutilise les briques publiques du moteur (`load_model_input`, `get_extractor`, `get_catalog_index`, `rank_by_similarity`) sur une copie réduite de la matrice. On ne filtre donc **pas** un top 10 déjà tronqué. Le moteur n'a pas été modifié.
* **« Rechercher des produits similaires »** (fiche produit) : `GET /api/products/<id>/similar` envoie le fichier image du produit au moteur (chemin contrôlé : il doit rester sous `data/images/`) et exclut le produit lui-même.
* Le score est présenté comme **similarité cosinus**, jamais comme probabilité ; la phrase d'explication vient du moteur (`similarity_note`) et de l'interface.

## 6. Communication JavaScript ↔ Flask
`main.js` fournit `api(url, options)` (fetch + gestion d'erreurs réseau/JSON, messages en français) et `esc()` (échappement HTML). Accueil : `GET /api/products/random`. Catalogue : `GET /api/products` avec l'état des filtres synchronisé dans l'URL (liens partageables) ; une requête plus récente invalide les réponses plus anciennes. Recherche : `POST /api/search/image` (`FormData`). Toutes les données affichées passent par `esc()` avant insertion dans le HTML.

## 7. Parcours complet d'une recherche par image
1. L'utilisateur choisit/dépose/photographie une image ; `search.js` contrôle type et taille (confort uniquement) et affiche l'aperçu.
2. `fetch POST /api/search/image` (multipart) ; le bouton passe en « Analyse en cours… », des cartes « squelette » s'affichent.
3. `uploads.save_upload` : extension, écriture par blocs dans un fichier au nom `uuid4` (taille limitée à 10 Mo → 413), fichier vide, format réel via Pillow (415 si non accepté, 400 si corrompu), dimensions.
4. `search_service` appelle le moteur : prétraitement → MobileNetV2 → vecteur 1280 normalisé → produit scalaire avec les 500 vecteurs → tri décroissant.
5. Le fichier temporaire est supprimé dans le `finally` de `temporary_upload`, succès ou exception.
6. JSON → `search.js` affiche l'image requête, le nombre de résultats, le temps, puis les cartes (rang, image, nom, catégorie, prix, score + barre) ; message dédié si `count == 0`.

## 8. Sécurité
Nom de fichier d'origine jamais utilisé ; extension **et** format réel vérifiés ; taille limitée pendant l'écriture et par `MAX_CONTENT_LENGTH` ; image trop petite/trop grande rejetée ; requêtes SQL paramétrées ; listes blanches (tri, slugs) ; `send_from_directory` contre la traversée de chemins (testé) ; échappement HTML côté JS et Jinja2 (auto-échappement) ; base ouverte en lecture seule ; aucune trace ni chemin interne dans les réponses (détails dans `logs/smartshop.log`).

## 9. Gestion des erreurs
`errors.py` convertit toute exception en réponse cohérente : JSON pour `/api/*`, page HTML sinon. Codes : 400, 404, 405, 413, 415, 500, 503. Images produit introuvables : image de remplacement (`placeholder.svg`) côté navigateur. Catalogue vide : message dédié. Modèle indisponible : 503 avec message invitant à utiliser la recherche textuelle ; le reste du site fonctionne.

## 10. Choix assumés / limites
* Les prix sont **fictifs** (cf. `docs/DATASET.md`) : l'interface l'indique sur la fiche produit et dans le pied de page.
* Pas de panier, stock, avis ou paiement (hors cahier des charges).
* Serveur de développement Flask (`threaded=True`) : suffisant pour la démonstration ; pour un usage réel, utiliser un serveur WSGI (Waitress/Gunicorn).
