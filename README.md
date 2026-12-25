# SmartShop-CBIR

Application web e-commerce avec recherche de produits par image (CBIR – *Content-Based Image Retrieval*).
Module : Python pour les sciences de données.

**Stack retenue** : HTML / CSS / Bootstrap / JavaScript · Flask · SQLite · MobileNetV2 (TensorFlow/Keras, sans ré-entraînement) · similarité cosinus · top 10.

## Avancement

| Phase | Contenu | État |
|---|---|---|
| 1 | Dataset, catalogue 500 produits, images de test, base SQLite, vérifications | **validée** |
| 2 | Moteur de recherche visuelle CBIR (MobileNetV2, similarité cosinus), évaluation | **validée** |
| 3 | Back-end Flask, API REST, front-end, intégration du moteur CBIR | **livrée** (voir « Application web » ci-dessous) |
| 4 | Tests, documentation, rapport | **livrés** (`tests/`, `docs/`) |

## Arborescence

```
SmartShop-CBIR/
├── README.md
├── requirements.txt
├── .gitignore
├── database/
│   └── schema.sql              # schéma SQLite
├── pipeline/                   # phase 1 (exécuté avec python -m pipeline.<module>)
│   ├── config.py               # chemins, quotas, seuils qualité
│   ├── taxonomy.py             # catégories, sous-catégories (cœur/compléments), regex, mots-clés, prix
│   ├── utils.py                # nettoyage texte, traitement d'images, hachage
│   ├── pricing.py              # prix fictifs en MAD
│   ├── audit_taxonomy.py       # (optionnel) audit des catégories + simulation de la répartition, sans images
│   ├── prepare_dataset.py      # streaming + nettoyage + sélection + export
│   ├── create_database.py      # création de smartshop.db + import des CSV
│   ├── repair_text_encoding.py # migration ponctuelle, sauvegardée et vérifiée
│   └── validate_data.py        # vérifications automatiques
├── docs/
│   ├── DATASET.md              # provenance, licence, nettoyage, prix fictifs, limites
│   └── CBIR.md                 # principes du CBIR, choix techniques, protocole d'évaluation
├── data/                       # généré par les scripts
│   ├── products.csv
│   ├── test_images.csv
│   ├── smartshop.db
│   ├── images/catalog/<categorie>/<sous-categorie>/P0001.jpg
│   ├── images/test/<categorie>/<sous-categorie>/T001.jpg
│   ├── reports/                # selection_report.json, validation_report.json, audit_taxonomy.txt
│   └── _work/                  # cache de candidats (ignoré par git)
├── requirements-cbir.txt       # phase 2 : TensorFlow, Keras, Matplotlib…
├── cbir/                       # phase 2 : moteur CBIR (indépendant de Flask)
│   ├── config.py               # paramètres du modèle, validation d'images, seuils
│   ├── preprocessing.py        # validation + prétraitement (identiques catalogue/requête)
│   ├── features.py             # MobileNetV2 -> vecteurs 1280 D normalisés L2
│   ├── database.py             # lecture/écriture de product_features
│   ├── index_catalog.py        # calcul et stockage des vecteurs du catalogue
│   ├── search.py               # search_similar_products(image_path, top_k=10)
│   ├── search_cli.py           # recherche en terminal + figure Matplotlib
│   ├── evaluate.py             # Precision@k, temps, graphiques, exemples
│   ├── validate_cbir.py        # contrôles d'intégrité du moteur et des vecteurs
│   └── visualization.py, errors.py
├── backend/                    # phase 3 : application Flask (voir docs/WEB.md)
│   ├── __init__.py, config.py, errors.py
│   ├── routes/                 # pages.py (HTML), api.py (REST)
│   ├── services/               # catalog_service.py (SQLite), search_service.py (adaptateur CBIR)
│   └── utils/                  # uploads.py (fichiers sécurisés), params.py (validation)
├── frontend/                   # phase 3 : templates Jinja2 + static (css, js, vendor Bootstrap local)
├── tests/                      # pytest : unitaires (mock), recherche combinée, intégration réelle
├── run.py                      # lancement : python run.py
├── requirements-web.txt        # Flask, pytest
└── docs/WEB.md, API.md, RAPPORT.md, INSTALLATION_WINDOWS.md, DEMO.md, CONFORMITE.md
```

## Prérequis

* Windows 10/11, **Python 3.10, 3.11 ou 3.12** (3.11 recommandé, pour la compatibilité TensorFlow en phase 2)
* VS Code (extension Python conseillée)
* Connexion Internet pour l'étape de récupération (le dataset est public : aucun compte Hugging Face requis)

## Installation (PowerShell, depuis le terminal VS Code ouvert à la racine du projet)

```powershell
cd SmartShop-CBIR
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Si l'activation est bloquée par la politique d'exécution PowerShell :

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

(ou, dans `cmd` : `.\.venv\Scripts\activate.bat`). Dans VS Code : `Ctrl+Maj+P` → *Python: Select Interpreter* → `.venv`.

## Exécution (ordre à respecter)

```powershell
# 0) OPTIONNEL mais recommandé : catégories réellement présentes + simulation de la répartition (texte seul)
python -m pipeline.audit_taxonomy

# 1) Récupération en streaming, nettoyage, sélection, export des images et CSV
#    (premier lancement après une mise à jour de taxonomy.py : ajouter --reset)
python -m pipeline.prepare_dataset --reset

# 2) Création de la base SQLite et import
python -m pipeline.create_database

# 2b) Migration ponctuelle des caractères U+FFFD irrécupérables (si présents)
python -m pipeline.repair_text_encoding

# 3) Vérification automatique de l'intégrité
python -m pipeline.validate_data
```

Chaque script retourne un code de sortie non nul en cas de problème (validation : 1 si un contrôle échoue).

### Options utiles de `prepare_dataset`

| Option | Effet |
|---|---|
| `--max-rows N` | limite le nombre de lignes lues (défaut : illimité) |
| `--skip-download` | refait la sélection à partir du cache `data/_work/` sans réseau |
| `--reset` | supprime le cache de candidats et force un nouveau parcours du flux |
| `--no-keyword-check` | désactive le filtre de cohérence titre/catégorie (plus de candidats, plus de bruit) |
| `--shuffle-buffer N` | mélange le flux (défaut 0 : ordre original, identifiants de ligne traçables) |

**Parcours du flux** : les sous-catégories rares ne sont connues qu'après lecture du flux ; le script
parcourt donc en général **tout le split `train`** (images comprises, contrairement à l'audit qui ne lit
que le texte). Prévoyez un temps de téléchargement significatif (volume non mesuré lors de la conception).
Une progression est affichée toutes les 2 000 lignes.

**Reprise / cache** : si le flux est interrompu (réseau, Ctrl+C), relancez la même commande ; les images
déjà validées sont conservées dans `data/_work/` (le flux est relu depuis le début, sans retraiter ce qui
est déjà accepté). Une fois le flux entièrement parcouru, les relances suivantes réutilisent le cache sans
réseau (ex. pour modifier un quota) ; `--reset` force un nouveau parcours.

## Répartition cible (adaptée aux disponibilités réelles)

L'audit du 25/11/2026 a montré que plusieurs sous-catégories sont trop petites pour imposer 25 produits
chacune. Les quotas sont donc fixés **par catégorie** (`config.CATEGORY_TARGETS`) :

| Catégorie | Produits | Images de test |
|---|---|---|
| Électronique | 90 | 10 |
| Mode | 140 | 10 |
| Beauté | 80 | 10 |
| Maison | 150 | 10 |
| Jouets | 40 | 10 |
| **Total** | **500** | **50** |

Règles de sélection (`prepare_dataset.py`) :

1. Pour chaque catégorie, on alloue `quota + 10` images (catalogue + test) entre ses sous-catégories
   **« cœur »** par *remplissage équilibré* : les petites sous-catégories sont prises en entier, le reste est
   partagé à parts égales entre les grandes.
2. **Plafond de diversité** : une sous-catégorie ne dépasse pas 40 % des (catalogue + test) de sa catégorie
   (`config.MAX_SUB_SHARE`).
3. Les sous-catégories **« compléments »** (`extra=True` dans `taxonomy.py`, ex. composants informatiques,
   accessoires photo/audio, maquillage du visage, soins des cheveux, autres jouets) ne servent qu'à combler
   le manque lorsque le cœur ne suffit pas.
4. Les 10 images de test de chaque catégorie sont réparties **proportionnellement** à l'allocation et tirées
   d'entrées différentes de celles du catalogue (contrôles SHA-256 + dHash).
5. La répartition obtenue est affichée, enregistrée dans `data/reports/selection_report.json`
   (`allocation`, `extras_used`) et vérifiée par `validate_data` (alerte si une sous-catégorie dépasse le plafond
   ou si une catégorie compte moins de 3 sous-catégories). **Elle est à décrire dans le rapport.**
6. Si une catégorie reste insuffisante après validation des images, `prepare_dataset` s'arrête (code 3)
   **sans produire de catalogue partiel** et indique le manque ; aucune donnée n'est inventée.

Changements de taxonomie depuis la première livraison : `voitures-miniatures` → `vehicules-miniatures`
(le nœud « Play Vehicles » inclut aussi camions, avions et vaisseaux) ; `cremes` couvre désormais tous les
soins de la peau ; `lits` supprimé (0 produit dans le dataset) ; les anciens « replis » sont devenus des
sous-catégories cœur ou compléments ; les peluches pour animaux de compagnie ne sont plus captées.

## Contenu de `products.csv`

`product_id, name, description, brand, category, subcategory, category_slug, subcategory_slug,
price, currency, price_is_synthetic, image_path, image_sha256, source_taxonomy_path, source_row`

* `image_path` est **relatif au dossier `data/`** et utilise des `/` (compatible Windows et Linux).
* Encodage UTF-8 sans BOM. Dans Excel : *Données → À partir d'un fichier texte/CSV → UTF-8*.
* `source_row` (ex. `train:1234`) = index de la ligne dans le split Hugging Face (traçabilité).
* Les noms et descriptions sources peuvent être multilingues. Les caractères sont stockés en UTF-8,
  mais aucune traduction automatique n'est appliquée.

## Base SQLite (`data/smartshop.db`)

`categories`, `subcategories` (cœur + compléments utilisés), `products`, `test_images` et
`product_features` (vecteurs MobileNetV2 pré-calculés). Schéma : `database/schema.sql`.
`python -m pipeline.create_database` sauvegarde la base existante dans `data/backups/` avant
réimport et conserve les vecteurs dont l'empreinte d'image est inchangée.

## Prix fictifs

Le dataset ne fournit aucun prix : tous les prix sont **fictifs, en dirhams marocains (MAD)**,
générés de façon déterministe par sous-catégorie. Voir `docs/DATASET.md`.

## Données sources et licence

Dataset `Shopify/product-catalogue` (licence déclarée Apache-2.0). Provenance, conditions
d'utilisation, traitements appliqués et limites : **`docs/DATASET.md`**.

## Phase 2 – Moteur de recherche visuelle (CBIR)

Détails techniques et protocole d'évaluation : **`docs/CBIR.md`**.

### Installation (dans l'environnement virtuel existant, sans le recréer)

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-cbir.txt
python -c "import tensorflow as tf, keras, numpy; print(tf.__version__, keras.__version__, numpy.__version__)"
```

* Versions : `tensorflow==2.21.0` (wheel Windows CPU pour Python 3.11), Keras ≥ 3.12, NumPy ≥ 1.26.
* Si l'import de TensorFlow échoue avec une erreur de DLL, installer le *Microsoft Visual C++ Redistributable 2015-2022 (x64)*.
* Au **premier** calcul, Keras télécharge les poids ImageNet de MobileNetV2 (Internet requis, mis en cache dans `%USERPROFILE%\.keras`).
* Les messages d'information de TensorFlow (oneDNN, CPU) sont normaux.

### 1. Calculer et enregistrer les 500 vecteurs

```powershell
python -m cbir.index_catalog
```

Barre de progression, reprise après interruption (relancer la même commande), recalcul automatique si une image ou
la configuration du modèle change. Options : `--dry-run` (n'exécute rien, affiche ce qui serait calculé), `--force`
(recalcule tout), `--batch-size N`. La base n'est ni supprimée ni recréée : deux colonnes NULLables sont ajoutées à
`product_features` (`image_sha256`, `model_signature`).

### 2. Tester une recherche individuelle

```powershell
$img = Get-ChildItem data\images\test -Recurse -Filter T001.jpg | Select-Object -First 1
python -m cbir.search_cli $img.FullName
python -m cbir.search_cli $img.FullName --top-k 10 --min-similarity 0.5 --show
```

Affiche les produits les plus similaires (score = **similarité cosinus, pas une probabilité**) et enregistre une
figure Matplotlib dans `data\reports\cbir_search\`. Options : `--output`, `--show`, `--no-plot`, `--json`.
Fonctionne avec n'importe quelle image JPEG/PNG/WEBP (≤ 10 Mo) : `python -m cbir.search_cli "C:\chemin\photo.jpg"`.

### 3. Évaluer le moteur sur les 50 images de test

```powershell
python -m cbir.evaluate
```

Produit dans `data\reports\cbir_evaluation\` : `evaluation_report.json`, `results_per_query.csv`, `charts\*.png`
(Precision@k globale et par catégorie, matrice de confusion, distribution des scores, temps) et `examples\*.png`
(requêtes les mieux/moins bien classées de chaque catégorie). La pertinence est **approchée** par les annotations
(même catégorie / même sous-catégorie) ; ce n'est pas un jugement visuel humain.

### 4. Valider l'intégrité du moteur et des vecteurs

```powershell
python -m cbir.validate_cbir
python -m cbir.validate_cbir --skip-model    # sans charger MobileNetV2 (contrôles de base et d'index)
```

### Utilisation depuis Python (utilisé par l'API Flask)

```python
from cbir.search import search_similar_products
resp = search_similar_products("photo.jpg", top_k=10, min_similarity=None)
```

## Application web (phase 3) – SmartShop-CBIR

Application e-commerce Flask avec recherche de produits **par image** (CBIR), recherche textuelle, catalogue filtrable
et recherche combinée texte + image. Interface en français, responsive (Bootstrap 5 embarqué, fonctionne hors ligne).
La partie Data Science (`cbir/`, `pipeline/`, `data/`, `database/`) est utilisée **telle quelle**, sans modification.

### Fonctionnalités
* Accueil : zone de recherche (texte facultatif, import d'image, glisser-déposer, caméra sur mobile, aperçu, remplacement/suppression, chargement, erreurs), catégories, suggestions aléatoires multi-catégories.
* Catalogue des 500 produits : pagination, recherche, filtres (catégorie, sous-catégorie, prix, marque), tri, réinitialisation.
* Fiches produit avec suggestions et bouton « Rechercher des produits similaires » (moteur CBIR réel).
* Recherche par image : résultats classés (rang, image, nom, catégorie, prix, score de similarité cosinus + explication, temps).
* Page « À propos » pédagogique (étapes, schéma, dataset, classification vs CBIR, résultats d'évaluation réels).
* API REST (`/api/…`) documentée dans `docs/API.md`.

### Installation et lancement rapides (Windows, Python 3.11) – détails : `docs/INSTALLATION_WINDOWS.md`
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -r requirements-cbir.txt
pip install -r requirements-web.txt
python run.py
```
Puis ouvrir **http://127.0.0.1:5000**. La base et les 500 vecteurs sont déjà fournis : **aucune réindexation** n'est nécessaire.
Au premier lancement, Keras télécharge les poids MobileNetV2 (Internet requis, mis en cache dans `%USERPROFILE%\.keras`).

### Utilisation
Accueil → déposez une image (ou prenez une photo sur smartphone) → *Rechercher*. Avec du texte en plus, le texte filtre le catalogue et l'image classe les produits restants. Sans image, le texte ouvre le catalogue filtré. Le score est une similarité cosinus, **pas une probabilité**.

### Tests
```powershell
pytest -m "not integration" -v   # rapides, moteur simulé
pytest -m integration -v         # réels (TensorFlow + poids MobileNetV2 ; ignorés sinon)
```
Les tests utilisent une copie de la base et vérifient que `data/smartshop.db` reste intacte.

### Dépannage (application web)
| Symptôme | Piste |
|---|---|
| `ModuleNotFoundError: flask` | `pip install -r requirements-web.txt` (environnement activé) |
| Recherche par image : « moteur indisponible » (503) | poids MobileNetV2 non téléchargés : connexion Internet puis relancer ; détails dans `logs/smartshop.log` |
| `/api/health` renvoie 503 | base ou vecteurs absents : voir `details` ; ne pas supprimer `data/smartshop.db` |
| Port 5000 occupé | `$env:PORT=5001; python run.py` |

Documentation : `docs/WEB.md` (architecture), `docs/API.md`, `docs/RAPPORT.md`, `docs/DEMO.md`, `docs/CONFORMITE.md`.

## Dépannage

| Symptôme | Piste |
|---|---|
| `ModuleNotFoundError: pipeline` | lancer depuis la racine `SmartShop-CBIR`, avec `python -m pipeline.xxx` |
| Audit : catégorie `INSUFFISANT` | réduire son quota dans `config.CATEGORY_TARGETS` ou ajouter des sous-catégories dans `taxonomy.py` |
| Aucun chemin ne correspond à une regex | corriger la regex dans `taxonomy.py` d'après les chemins listés par l'audit |
| Avertissement `HF_HUB_DISABLE_SYMLINKS` | sans gravité sous Windows (`set HF_HUB_DISABLE_SYMLINKS_WARNING=1` pour le masquer) |
| Téléchargement lent ou interrompu | relancer la commande (reprise) ; éviter `--reset` |
| `ModuleNotFoundError: cbir` ou `tensorflow` | lancer depuis la racine du projet, environnement activé, après `pip install -r requirements-cbir.txt` |
| `ModelLoadError` au premier lancement | vérifier la connexion Internet (poids ImageNet) puis relancer |
| `CatalogNotIndexedError` | exécuter `python -m cbir.index_catalog` |
| `⚠ … candidats d'une ancienne taxonomie ignorés` | relancer avec `--reset` |
