# Documentation de l'API REST – SmartShop-CBIR

Base : `http://127.0.0.1:5000`. Toutes les réponses JSON ont la forme `{"ok": true, ...}` (succès) ou
`{"ok": false, "error": {"status", "code", "message"}}` (erreur, message en français, sans chemin interne ni trace).

| Méthode | URL | Rôle |
|---|---|---|
| GET | `/api/health` | État du serveur, de la base, des vecteurs, du modèle |
| GET | `/api/products` | Liste paginée, filtrée et triée |
| GET | `/api/products/random` | Produits suggérés aléatoires (plusieurs catégories) |
| GET | `/api/products/<id>` | Fiche détaillée + produits liés |
| GET | `/api/products/<id>/similar` | Recherche CBIR à partir de l'image d'un produit du catalogue |
| GET | `/api/categories` | Catégories, sous-catégories, effectifs, fourchette de prix |
| GET | `/api/brands` | Marques les plus fréquentes (suggestions du filtre) |
| GET | `/api/search/text` | Recherche textuelle (paramètre `q` obligatoire) |
| POST | `/api/search/image` | Recherche visuelle CBIR (texte facultatif = recherche combinée) |

## GET /api/health
`200` si base, vecteurs (500/500 pour la signature courante) et dossier d'images sont présents, sinon `503` (`status: "degraded"`).
```json
{"ok": true, "status": "ok",
 "checks": {"database": true, "vectors_indexed": true, "images_dir": true, "tensorflow_installed": true},
 "details": {"products": 500, "categories": 5, "vectors": 500, "model_loaded": true, "index_loaded": true,
             "model": "MobileNetV2 (imagenet)", "feature_dimension": 1280}}
```

## GET /api/products  et  GET /api/search/text
| Paramètre | Type | Défaut | Description |
|---|---|---|---|
| `q` | texte ≤ 100 car. | – | mots combinés par ET ; cherche dans nom, marque, catégorie, sous-catégorie, description (sans accents, sans casse). **Obligatoire** pour `/search/text` |
| `category`, `subcategory` | slug | – | ex. `mode`, `smartphones` |
| `brand` | texte | – | marque (contient) |
| `min_price`, `max_price` | nombre ≥ 0 | – | en MAD |
| `sort` | `relevance` `price_asc` `price_desc` `name_asc` `name_desc` | `relevance` | |
| `page`, `per_page` | entiers | 1, 12 (max 48) | page hors limites → dernière page |

```bash
curl "http://127.0.0.1:5000/api/products?category=mode&max_price=300&sort=price_asc&per_page=2"
```
```json
{"ok": true, "items": [{"id": "P0123", "name": "…", "brand": "…", "category": "Mode", "category_slug": "mode",
  "subcategory": "Sacs", "subcategory_slug": "sacs", "price": 120.0, "currency": "MAD", "price_is_synthetic": true,
  "image_url": "/images/catalog/mode/sacs/P0123.jpg", "description": "…", "url": "/produit/P0123"}],
 "pagination": {"page": 1, "per_page": 2, "total": 57, "pages": 29, "has_prev": false, "has_next": true},
 "filters": {"category": "mode", "max_price": 300.0, "sort": "price_asc"}}
```
Erreurs : `400` paramètre invalide (`page=abc`, `sort=…` inconnu, prix négatif, `min_price > max_price`…).

## GET /api/products/random?count=8
`count` de 1 à 24. Sélection répartie sur les 5 catégories, `Cache-Control: no-store`.

## GET /api/products/<id>?related=8
Retourne `{"product": {... description complète ...}, "related": [...]}`. `404 product_not_found` si l'identifiant n'existe pas.

## GET /api/products/<id>/similar?top_k=10&min_similarity=
Appelle le moteur CBIR avec le fichier image du produit ; **le produit lui-même est exclu** (il serait toujours rang 1, score ≈ 1).
Réponse identique à `/api/search/image` avec `"mode": "product"`.

## POST /api/search/image
`multipart/form-data` :

| Champ | Obligatoire | Description |
|---|---|---|
| `image` | oui | fichier JPEG, PNG ou WEBP, ≤ 10 Mo, côté ≥ 32 px |
| `top_k` | non | 1 à 50 (défaut 10) |
| `min_similarity` | non | seuil de cosinus dans [-1, 1] |
| `q`, `category`, `subcategory` | non | **recherche combinée** : ces critères filtrent tout le catalogue, l'image classe les produits restants |

```bash
curl -F "image=@photo.jpg" -F "top_k=10" http://127.0.0.1:5000/api/search/image
curl -F "image=@photo.jpg" -F "category=mode" http://127.0.0.1:5000/api/search/image
```
```json
{"ok": true, "mode": "image", "count": 10, "top_k": 10, "min_similarity": null, "n_catalog": 500,
 "n_above_threshold": 500, "max_similarity_in_catalog": 0.83, "message": null,
 "similarity_metric": "cosine", "similarity_note": "Score = similarité cosinus … Ce n'est pas une probabilité de correspondance.",
 "query": {"width": 640, "height": 480},
 "timings_ms": {"load_preprocess": 12.1, "feature_extraction": 45.3, "ranking": 0.3, "total": 57.7, "model_load": 0.0},
 "results": [{"rank": 1, "product_id": "P0042", "id": "P0042", "name": "…", "brand": "…", "category": "Mode",
   "category_slug": "mode", "subcategory": "Sacs", "subcategory_slug": "sacs", "price": 250.0, "currency": "MAD",
   "image_path": "images/catalog/mode/sacs/P0042.jpg", "image_url": "/images/catalog/mode/sacs/P0042.jpg",
   "url": "/produit/P0042", "similarity": 0.8312}]}
```
(valeurs d'exemple pour illustrer le format.) Le score est une **similarité cosinus, pas une probabilité**.
Sans résultat (seuil trop haut, aucun candidat textuel) : `count: 0`, `results: []`, `message` explicite.

| Code | Cause |
|---|---|
| 400 | image absente / vide / corrompue / trop petite, paramètre invalide |
| 413 | fichier > 10 Mo |
| 415 | extension ou format réel non accepté (ex. GIF, PDF, texte renommé) |
| 500 | erreur inattendue (détails uniquement dans `logs/smartshop.log`) |
| 503 | modèle MobileNetV2 indisponible ou vecteurs absents |
