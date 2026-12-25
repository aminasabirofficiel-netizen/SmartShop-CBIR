# Moteur CBIR – principes, choix techniques et protocole d'évaluation

## 1. Classification d'image ou recherche d'images similaires ?

Une **classification** prédit une étiquette (« ceci est une caméra ») à partir d'un ensemble de classes fixé
à l'avance. Une **recherche d'images similaires (CBIR)** ne prédit aucune classe : elle compare le *contenu
visuel* de l'image requête à celui de chaque image du catalogue et classe le catalogue du plus proche au plus
éloigné. Ici, le modèle est utilisé uniquement comme **extracteur de caractéristiques** : la couche de
classification d'ImageNet est retirée (`include_top=False`).

## 2. Chaîne de traitement (identique pour le catalogue et pour la requête)

| Étape | Choix | Fichier |
|---|---|---|
| Validation | existence, extension (.jpg/.jpeg/.png/.webp), taille ≤ 10 Mo, **format réel** détecté par Pillow, image non corrompue, côté ≥ 32 px | `cbir/preprocessing.py` |
| Couleur | conversion RGB (transparence composée sur fond blanc) | `preprocessing.py` |
| Redimensionnement | mise au carré par bandes blanches (rapport d'aspect conservé) puis 224 × 224, interpolation bilinéaire. `RESIZE_MODE = "stretch"` est possible dans `cbir/config.py` | `preprocessing.py` |
| Prétraitement | `keras.applications.mobilenet_v2.preprocess_input` (valeurs dans [-1, 1]) | `cbir/features.py` |
| Modèle | MobileNetV2 ImageNet, `include_top=False`, `pooling="avg"`, sans entraînement ni fine-tuning | `features.py` |
| Vecteur | 1 280 valeurs, **normalisées L2** | `features.py` |
| Similarité | cosinus = produit scalaire des vecteurs normalisés | `cbir/search.py` |
| Classement | tri décroissant du cosinus, égalités départagées par identifiant produit (résultat déterministe) | `search.py` |

Le **rôle du vecteur de caractéristiques** : il résume l'apparence (formes, textures, couleurs, motifs) sous forme
numérique ; deux images d'apparence proche donnent deux vecteurs de direction proche, donc un cosinus élevé.

> **Le score n'est pas une probabilité.** Un cosinus de 0,80 ne signifie ni « 80 % de chances de correspondre »
> ni « 80 % du même produit ». Il sert à *classer* les produits entre eux. Le seuil optionnel `min_similarity`
> écarte les produits sous une valeur de cosinus ; il doit être choisi empiriquement (voir la distribution des
> scores dans les graphiques d'évaluation), pas interprété comme un niveau de confiance.

## 3. Stockage des vecteurs et performances

* Les vecteurs du catalogue sont calculés **une seule fois** (`python -m cbir.index_catalog`) et stockés dans
  `product_features` (BLOB float32 little-endian de 5 120 octets).
* Colonnes d'origine utilisées : `product_id`, `model_name`, `dimension`, `vector`, `updated_at`. Deux colonnes
  NULLables sont ajoutées par **migration additive** (aucune donnée supprimée) : `image_sha256` et
  `model_signature`. Elles permettent de recalculer un vecteur si l'image ou la configuration du modèle change.
* Au moment de la recherche, la matrice (500 × 1 280) est chargée **une fois** en mémoire et réutilisée ; elle n'est
  rechargée que si le fichier SQLite a été modifié. Seul le vecteur de l'image requête est calculé.
* Pour un catalogue beaucoup plus volumineux, `rank_by_similarity` pourrait être remplacé par un index FAISS sans
  changer l'interface de `search_similar_products`.

## 4. Interface réutilisable (future API Flask)

```python
from cbir.search import search_similar_products
resp = search_similar_products("photo.jpg", top_k=10, min_similarity=None)
resp["results"]   # liste triée : rank, product_id, name, brand, category, subcategory, price, currency, image_path, similarity
resp["message"]   # None, ou texte explicite si aucun produit n'atteint le seuil
```

Exceptions (`cbir/errors.py`) : `InvalidImageError` (→ HTTP 400), `CatalogNotIndexedError` / `ModelLoadError`
(→ HTTP 503), `ValueError` (paramètres invalides). La réponse est sérialisable en JSON.

## 5. Protocole d'évaluation (`python -m cbir.evaluate`)

* Requêtes : les 50 images de la table `test_images` (distinctes du catalogue). Catalogue : 500 produits. k = 10.
* **Pertinence approchée** : il n'existe pas d'annotation de pertinence visuelle humaine. Un résultat est déclaré
  pertinent s'il partage la **catégorie principale** (niveau 1) ou la **sous-catégorie** (niveau 2) de l'image de
  test. Deux objets visuellement proches mais de catégories différentes sont donc comptés comme erreurs.
* Precision@k = résultats pertinents parmi les k premiers / k, moyenne sur les requêtes.
* **Maximum atteignable** : certaines sous-catégories ont moins de 10 produits dans le catalogue ; le rapport
  fournit min(k, n_catalogue) / k pour interpréter Precision@10 au niveau sous-catégorie.
* **Temps de recherche** : de bout en bout par requête (lecture du fichier, prétraitement, extraction, classement),
  après amorçage du modèle ; le chargement du modèle est rapporté à part.
* Sorties (`data/reports/cbir_evaluation/`) : `evaluation_report.json`, `results_per_query.csv`, `charts/*.png`,
  `examples/*.png` (par catégorie : requête la mieux classée et la moins bien classée selon un critère objectif,
  pas un choix manuel).

## 6. Limites à discuter dans le rapport

* Les caractéristiques d'ImageNet captent surtout forme, texture et couleur, pas la *fonction* de l'objet : des
  objets de catégories différentes mais d'apparence proche (ex. sac et chapeau de même couleur) peuvent se
  confondre.
* Les images de test proviennent du même dataset que le catalogue (photos de catalogue, fonds souvent blancs) :
  les résultats seront probablement meilleurs qu'avec des photos d'utilisateurs (éclairage, fond, angle).
* La sous-catégorie sert de proxy de pertinence : un résultat visuellement très proche mais classé dans une autre
  sous-catégorie est compté comme faux.
* Seulement 50 requêtes (10 par catégorie) : les écarts entre catégories sont indicatifs.
* Le choix `pad` (bandes blanches) vs `stretch` n'a pas été comparé expérimentalement ; il peut l'être en
  changeant `RESIZE_MODE`, en réindexant et en relançant l'évaluation.
