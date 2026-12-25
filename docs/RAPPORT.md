# SmartShop-CBIR – Rapport de mini-projet

**Application web e-commerce avec recherche d'articles par image (CBIR – Content-Based Image Retrieval)**
Module : Python pour les sciences de données – ENSA, 4<sup>e</sup> année Génie Informatique – binôme.

> Les diagrammes sont en Mermaid (rendus par VS Code avec l'extension « Markdown Preview Mermaid Support », GitHub, ou https://mermaid.live).
> Les emplacements `[CAPTURE n]` sont à remplacer par de **vraies** captures d'écran de l'application lancée sur votre machine.

---

## 1. Introduction générale
Le commerce en ligne repose le plus souvent sur la recherche par mots-clés, difficile à utiliser lorsque l'on ne connaît pas le nom ou la marque d'un article. SmartShop-CBIR propose une alternative : l'utilisateur fournit une **image** et l'application retrouve, dans un catalogue de 500 produits, les articles **visuellement similaires**. Le projet associe vision par ordinateur (MobileNetV2), calcul vectoriel (similarité cosinus) et développement web (Flask, Bootstrap, JavaScript).

## 2. Contexte et problématique
Problématique : *comment retrouver des produits à partir du seul contenu visuel d'une image, rapidement (sans recalculer tout le catalogue à chaque requête), de façon robuste (fichiers invalides) et avec une interface utilisable sur ordinateur comme sur smartphone ?* Le sujet impose aussi de savoir expliquer la différence entre classification d'image et recherche d'images similaires (§10).

## 3. Cahier des charges
Résumé du sujet officiel (`Description_mini_projet_CBIR_2026_2027.pdf`) : page d'accueil dynamique (recherche textuelle facultative, import d'image ordinateur/caméra, aperçu, bouton activé conditionnellement, indicateur de chargement, messages d'erreur, grille de suggestions aléatoires multi-catégories) ; recherche par image (validation, prétraitement, extraction CNN pré-entraîné, comparaison cosinus/euclidienne, classement, affichage, message si aucun résultat pertinent) ; recherche textuelle éventuellement combinée ; architecture client-serveur séparant front-end, back-end, base de données et module visuel ; exigences non fonctionnelles (ergonomie, compatibilité, performance, robustesse, sécurité côté serveur, maintenabilité) ; tests ; livrables (code, base, images de test, rapport, guide d'installation, démonstration). Extensions facultatives : filtres, recherche combinée, score expliqué, espace admin, mise à jour des vecteurs, comparaison de deux modèles. Le tableau de conformité détaillé est dans `docs/CONFORMITE.md`.

## 4. Analyse des besoins
**Fonctionnels** : parcourir le catalogue (catégories, filtres, tri, pagination) ; consulter une fiche produit ; rechercher par texte ; rechercher par image (fichier, glisser-déposer, caméra) ; voir les résultats classés avec leur score ; rechercher les produits proches d'un produit donné.
**Non fonctionnels** : ergonomie (retour visuel, messages en français), responsive, performance (vecteurs pré-calculés, modèle chargé une fois), robustesse (fichiers invalides, images introuvables, catalogue vide, modèle indisponible), sécurité (contrôles serveur, SQL paramétré, échappement), maintenabilité (modules, docstrings, configuration centralisée).

## 5. Répartition du travail
| Membre | Responsabilités |
|---|---|
| Membre 1 – Data Science et IA | dataset, nettoyage et validation des images, catalogue de 500 produits, 50 images de test, base SQLite, MobileNetV2, extraction des 500 vecteurs, normalisation L2, similarité cosinus, moteur CBIR, évaluation expérimentale, validation technique |
| Membre 2 – Développement web | back-end Flask, API REST, front-end HTML/CSS/Bootstrap/JavaScript, accueil, catalogue, fiches, interface de recherche par image, intégration du moteur CBIR, tests fonctionnels du site |

## 6. Architecture générale
```mermaid
flowchart LR
  B["Navigateur<br/>HTML · Bootstrap · JS"] -- "pages + JSON (fetch)" --> F["Flask<br/>routes · services · utils"]
  F -- "SQL paramétré (lecture seule)" --> D[("SQLite<br/>smartshop.db")]
  F -- "search_similar_products()" --> C["Moteur CBIR<br/>MobileNetV2 · cosinus"]
  C -- "500 vecteurs en cache" --> D
  F -- "images du catalogue" --> I[("data/images")]
```
Les quatre composants demandés par le sujet sont séparés : front-end (`frontend/`), back-end (`backend/`), base de données (`data/smartshop.db`), module de recherche visuelle (`cbir/`).

### Diagramme de cas d'utilisation
```mermaid
flowchart LR
  U((Visiteur))
  subgraph SmartShop
    A(Consulter les suggestions)
    B(Parcourir le catalogue et filtrer)
    C(Rechercher par texte)
    D(Consulter une fiche produit)
    E(Rechercher par image)
    G(Prendre une photo - mobile)
    H(Voir produits similaires d'un produit)
  end
  U --> A & B & C & D & E & H
  E -. extend .-> G
  H -. include .-> E
```

### Diagramme de séquence – recherche par image
```mermaid
sequenceDiagram
  actor U as Utilisateur
  participant JS as search.js
  participant API as Flask /api/search/image
  participant UP as uploads.py
  participant CB as cbir.search
  participant DB as SQLite (vecteurs en cache)
  U->>JS: choisit une image
  JS->>JS: contrôle type/taille, aperçu
  JS->>API: POST multipart (image, top_k, q?)
  API->>UP: save_upload (extension, taille, format réel)
  UP-->>API: fichier temporaire (nom uuid)
  API->>CB: search_similar_products(chemin, top_k)
  CB->>CB: prétraitement 224×224 + MobileNetV2 → vecteur 1280 (L2)
  CB->>DB: matrice 500×1280 (déjà en mémoire)
  CB-->>API: résultats triés par cosinus décroissant
  API->>UP: suppression du fichier temporaire (finally)
  API-->>JS: JSON {results, count, timings_ms, …}
  JS-->>U: cartes classées (rang, image, prix, score)
```

### Diagramme du parcours utilisateur
```mermaid
flowchart TD
  S([Accueil]) --> Q{Que faire ?}
  Q -->|Explorer| CAT[Catégories / Catalogue] --> F[Filtres, tri, pagination] --> P[Fiche produit]
  Q -->|Mot-clé| T[Texte seul → catalogue filtré] --> P
  Q -->|Image| IMG[Importer / déposer / photographier] --> V{Fichier valide ?}
  V -->|Non| ERR[Message d'erreur clair] --> IMG
  V -->|Oui| R[Résultats classés + scores] --> P
  P --> SIM[Rechercher des produits similaires] --> R
  R --> N[Nouvelle recherche] --> IMG
```

## 7. Conception de la base de données (SQLite)
Schéma défini en partie 1 (`database/schema.sql`), non modifié ; 5 catégories, 37 sous-catégories utilisées, 500 produits, 50 images de test, 500 vecteurs.
```mermaid
erDiagram
  categories ||--o{ subcategories : contient
  categories ||--o{ products : classe
  subcategories ||--o{ products : precise
  products ||--o| product_features : possede
  categories ||--o{ test_images : classe
  subcategories ||--o{ test_images : precise
  categories { int id PK  text slug  text name }
  subcategories { int id PK  int category_id FK  text slug  text name }
  products { text id PK  text name  text description  text brand  int category_id FK  int subcategory_id FK  real price  text currency  int price_is_synthetic  text image_path  text image_sha256 }
  product_features { text product_id PK  text model_name  int dimension  blob vector  text image_sha256  text model_signature }
  test_images { text id PK  text title  int category_id FK  int subcategory_id FK  text image_path }
```
Le vecteur est un BLOB de 1 280 `float32` (5 120 octets), normalisé L2. L'application web n'ouvre la base qu'en **lecture seule**.

## 8. Préparation du dataset
Source : Shopify/product-catalogue (Hugging Face, Apache-2.0, consulté le 25/11/2026). Sélection par taxonomie (Électronique 90, Mode 140, Beauté 80, Maison 150, Jouets 40), exclusion des produits d'occasion, titres non latins, contenus sensibles ; contrôle de cohérence titre/catégorie ; images ≥ 200 px, décodables, sans doublons (SHA-256 + hachage perceptuel dHash) ; 50 images de test issues de lignes différentes du catalogue. Les **prix sont fictifs** (dataset sans prix). Limites de qualité (bruit d'étiquetage, multilingue, sous-catégories de compléments) : `docs/DATASET.md`.

## 9. Fonctionnement de MobileNetV2
MobileNetV2 est un réseau convolutif léger fondé sur des convolutions séparables en profondeur et des blocs « résiduels inversés » avec goulots linéaires (Sandler et al., 2018). Ici il est pré-entraîné sur ImageNet, utilisé **sans couche de classification** (`include_top=False`) avec un pooling moyen global : chaque image produit un vecteur de 1 280 valeurs. Aucun entraînement ni fine-tuning. Prétraitement officiel `mobilenet_v2.preprocess_input` après redimensionnement 224 × 224 (bandes blanches pour conserver le rapport d'aspect).

## 10. Fonctionnement du moteur CBIR
1. Les 500 images du catalogue sont transformées **une fois** en vecteurs normalisés L2 (`python -m cbir.index_catalog`, rapport : 500 calculés, ≈ 22 s) et stockées en base.
2. À chaque requête, seule l'image fournie est prétraitée et transformée en vecteur.
3. La **similarité cosinus** entre vecteurs normalisés se réduit à un produit scalaire ; la matrice 500 × 1 280 (en mémoire) est multipliée par le vecteur requête ; tri décroissant, égalités départagées par identifiant (résultat déterministe).
4. Le score n'est **pas une probabilité** : il classe les produits entre eux.

**Classification vs recherche d'images similaires** : la classification prédit une étiquette parmi des classes fixées ; la recherche compare des vecteurs et classe un catalogue, sans prédire de classe. Le vecteur de caractéristiques résume formes, textures et couleurs ; deux images proches ont des vecteurs de directions proches.

**Évaluation de la partie 1** (50 requêtes, k = 10, pertinence *approchée* par catégorie/sous-catégorie, `data/reports/cbir_evaluation/evaluation_report.json`) : niveau catégorie P@1 = 0,80, P@5 = 0,768, P@10 = 0,712 ; niveau sous-catégorie P@1 = 0,52, P@5 = 0,42, P@10 = 0,37 (maximum atteignable 0,90). Meilleure catégorie : Beauté (P@10 = 0,85) ; plus faible : Jouets (0,39). Rapport de validation technique : 34 contrôles réussis, 0 avertissement, 0 échec (`cbir_validation_report.json`, généré par la partie 1).

## 11. Développement du back-end Flask
Fabrique d'application (`create_app`), blueprints `pages` et `api`, couche `services` (SQLite, adaptateur CBIR), utilitaires de validation et de gestion des fichiers, gestionnaires d'erreurs centralisés, journal `logs/smartshop.log`. Détails : `docs/WEB.md`.

## 12. Développement du front-end
Pages Jinja2 (`base`, accueil, catalogue, fiche, recherche, à propos) ; Bootstrap 5 **embarqué localement** ; thème blanc / bleu nuit / violet ; zone de dépôt avec « coins de viseur » ; aperçu, remplacement, suppression ; bouton activé seulement si image ou texte ; indicateur de chargement (spinner + cartes squelette) ; bouton caméra (`capture="environment"` sur écran tactile) ; grilles responsives ; images en chargement différé ; image de remplacement si fichier introuvable ; `prefers-reduced-motion` respecté. `[CAPTURE 1 : accueil]` `[CAPTURE 2 : catalogue]` `[CAPTURE 3 : résultats d'une recherche]` `[CAPTURE 4 : version smartphone]`

## 13. Conception et documentation de l'API REST
9 endpoints JSON cohérents (`/api/health`, `/products`, `/products/random`, `/products/<id>`, `/products/<id>/similar`, `/categories`, `/brands`, `/search/text`, `/search/image`), codes 400/404/413/415/500/503, enveloppe `{"ok": …}`. Documentation complète avec exemples : `docs/API.md`.

## 14. Intégration entre les deux parties
Le back-end importe directement `cbir.search.search_similar_products` ; `backend/config.py` reprend les limites de `cbir/config.py` ; les chemins `image_path` (relatifs à `data/`) deviennent des URL `/images/...`. **Aucun fichier de la partie 1 n'a été modifié.** Pour la recherche combinée texte + image, un adaptateur réutilise les fonctions publiques du moteur sur un sous-ensemble de l'index (§ `docs/WEB.md` 5). Choix de combinaison : *le texte filtre tout le catalogue, l'image classe les produits restants*, comme le suggère le sujet.

## 15. Sécurité et optimisation
Contrôles côté serveur (extension, format réel, taille pendant l'écriture, dimensions, fichier vide/corrompu), noms de fichiers aléatoires, suppression systématique des temporaires, SQL paramétré et liste blanche de tri, `LIKE` échappé, base en lecture seule, protection contre la traversée de chemins, échappement HTML, messages sans chemin ni trace. Optimisation : modèle et index chargés une fois (préchauffage), aucun vecteur recalculé, pagination, `loading="lazy"`, requêtes asynchrones.

## 16. Tests et résultats réels
**Résultats effectivement obtenus lors du développement** (Python 3.12, Flask 3.1, pytest 9, TensorFlow 2.21 installé) :
`pytest -m "not integration"` → **46 tests réussis**, 0 échec (≈ 1 s). Ils couvrent : démarrage et `/api/health`, rendu des cinq pages, catégories, pagination, filtres (catégorie, sous-catégorie, prix, marque), tri, paramètres invalides, fiches et identifiant inexistant, suggestions aléatoires, recherche textuelle (accents, plusieurs mots, injection SQL, `%`), recherche par image avec moteur **simulé** (classement décroissant, absence de doublons, aucun chemin interne dans la réponse, aucun résultat pertinent, suppression des fichiers temporaires y compris en cas d'exception), rejet d'un fichier texte renommé en JPG, d'une image corrompue, vide, trop petite, GIF renommé, PDF, d'un fichier de 11 Mo (413), requête sans image, nom de fichier malveillant, traversée de chemin, et **recherche combinée** exécutée sur l'index réel des 500 vecteurs avec un extracteur simulé. Un test de session vérifie que `data/smartshop.db` n'a pas été modifiée (SHA-256 identique avant/après).

**Non exécuté dans l'environnement de développement** : les 9 tests d'intégration réels (`pytest -m integration`) ont été ignorés, car les poids ImageNet de MobileNetV2 n'étaient pas téléchargeables depuis cet environnement. La recherche par image avec le vrai modèle (images du catalogue, 50 images de test, seuil sans résultat, recherche combinée et « produits similaires » réels) **n'a donc pas été testée par l'auteur du code web** ; elle doit être lancée sur votre machine et ses résultats reportés ici :

| Test | Résultat sur votre machine |
|---|---|
| `pytest -m integration -v` (9 tests) | *à compléter* |
| Top-1 de la bonne catégorie, par catégorie (affiché par `-s`) | *à compléter* |
| Tests manuels (smartphone, tablette, navigateurs) | *à compléter* |

Les résultats de pertinence du moteur (partie 1, 50 requêtes) figurent au §10. `[CAPTURE 5 : sortie de pytest sur votre machine]`

## 17. Limites du projet
* Pertinence mesurée par un proxy (catégorie), non par des jugements humains ; seulement 50 requêtes.
* Images de test issues du même dataset que le catalogue : les photos d'utilisateurs (éclairage, fond, angle) seront plus difficiles.
* Un modèle ImageNet capte surtout forme, texture et couleur : des objets de catégories différentes mais d'apparence proche peuvent se confondre.
* Catalogue de 500 produits ; sous-catégories très déséquilibrées ; descriptions parfois en langues étrangères ; prix fictifs.
* Recherche linéaire exacte (suffisante pour 500 vecteurs) ; serveur Flask de développement ; pas de comptes utilisateurs, panier ou espace administrateur.
* Le premier lancement nécessite Internet pour télécharger les poids ImageNet.

## 18. Perspectives d'amélioration
Index FAISS pour de grands catalogues ; comparaison avec ResNet50 ou un modèle CLIP ; fine-tuning sur le catalogue ; seuil de similarité calibré à partir des distributions d'évaluation ; espace administrateur avec mise à jour automatique des vecteurs ; annotation humaine de la pertinence ; déploiement derrière un serveur WSGI.

## 19. Conclusion
SmartShop-CBIR répond au cahier des charges : un catalogue de 500 produits exploitable en ligne, une recherche par image fondée sur MobileNetV2 et la similarité cosinus, une interface responsive et des contrôles de robustesse côté serveur. La séparation en modules a permis de brancher l'interface web sur le moteur de la partie 1 sans le modifier. Les limites (proxy de pertinence, photos réelles) sont identifiées et ouvrent des perspectives claires.

## 20. Bibliographie et sources
1. Shopify. *product-catalogue* [jeu de données]. Hugging Face, licence Apache-2.0. https://huggingface.co/datasets/Shopify/product-catalogue (consulté le 25/11/2026). *(source déjà citée dans `docs/DATASET.md`)*
2. Sandler, M., Howard, A., Zhu, M., Zhmoginov, A., Chen, L.-C. (2018). *MobileNetV2: Inverted Residuals and Linear Bottlenecks.* CVPR 2018.
3. Deng, J. et al. (2009). *ImageNet: A Large-Scale Hierarchical Image Database.* CVPR 2009.
4. Documentation TensorFlow/Keras – `keras.applications.MobileNetV2`. https://keras.io/api/applications/
5. Documentation Flask. https://flask.palletsprojects.com/
6. Documentation Bootstrap 5.3 et Bootstrap Icons 1.11 (licence MIT, copiés dans `frontend/static/vendor/`). https://getbootstrap.com/
7. Documentation SQLite. https://www.sqlite.org/docs.html
8. Pillow – documentation. https://pillow.readthedocs.io/
9. Sujet du mini-projet : *Application Web E-commerce avec Recherche d'Articles par Image*, module Python pour les sciences de données, 2026-2027.
