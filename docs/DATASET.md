# Provenance et conditions d'utilisation des données

## 1. Source

| Élément | Valeur |
|---|---|
| Nom | `Shopify/product-catalogue` |
| URL | https://huggingface.co/datasets/Shopify/product-catalogue |
| Éditeur | Shopify (organisation Hugging Face « Shopify ») |
| Taille annoncée | 48,3 k lignes (train : 38,6 k ; test : 9,66 k), format Parquet |
| Modalités | image + texte |
| Licence déclarée | **Apache-2.0** (indiquée dans l'en-tête de la page du dataset) |
| Date de consultation | 25 novembre 2026 |

Colonnes utilisées : `product_title`, `product_description`, `product_image`,
`ground_truth_brand`, `ground_truth_is_secondhand`, `ground_truth_category`
(chemin de taxonomie de produits, ex. `Apparel & Accessories > Clothing > Pants > Cargo Pants`).

La révision exacte du dataset utilisée lors de l'exécution (hash Git Hugging Face) est
enregistrée automatiquement dans `data/reports/selection_report.json`
(champ `dataset_revision`, si l'API Hugging Face était joignable).

## 2. Conditions d'utilisation – ce qu'il faut respecter

* **Apache-2.0** : conserver la mention de la licence et de la source, et **indiquer les
  modifications** apportées. Ici, les images sont redimensionnées (côté maximal 800 px) et
  recompressées en JPEG ; les textes sont nettoyés (balises HTML/CSS retirées, troncature).
* Les images et textes proviennent d'annonces de commerçants réels. La licence du dataset
  ne garantit pas, à elle seule, les droits des tiers sur chaque image ou marque. Ce projet
  est un **prototype pédagogique, non commercial**. Ne pas republier publiquement les
  images du catalogue en dehors du cadre du mini-projet ; les marques citées restent la
  propriété de leurs détenteurs.
* **À vérifier par vos soins** : relire la section « Dataset card » de la page Hugging Face
  pour d'éventuelles restrictions complémentaires. Le texte intégral de cette carte n'a pas
  pu être relu lors de la préparation de ce projet.

Citation à reporter dans le rapport (ressource externe, comme l'exige le sujet) :

> Shopify. *product-catalogue* [jeu de données]. Hugging Face.
> https://huggingface.co/datasets/Shopify/product-catalogue (consulté le 25/11/2026).

## 3. Récupération

Le script `pipeline/prepare_dataset.py` lit le dataset en **streaming** (`load_dataset(...,
streaming=True)`) : les données sont lues à la volée, sans copie complète du dataset sur le disque.
Seuls les candidats validés (au plus 70 par sous-catégorie) sont conservés dans `data/_work/`.
Comme certaines sous-catégories sont rares, le flux est en pratique parcouru en entier (split `train`).

Effectifs observés par l'audit du 25/11/2026 (`python -m pipeline.audit_taxonomy`, 38 631 lignes du split
`train`), après filtres texte : environ 77 caméras, 29 casques, 8 ordinateurs et 2 smartphones en
Électronique ; 181 vêtements, 85 sacs, 44 chapeaux, 43 chaussures en Mode ; entre 11 et 31 produits par
sous-catégorie de Beauté ; 263 meubles de rangement, 87 chaises, 41 lampes en Maison ; 26 puzzles et
28 véhicules miniatures en Jouets. Ces disparités justifient la répartition par catégorie (et non par
sous-catégorie) décrite au §4.

## 4. Sélection et nettoyage appliqués

**Répartition** : catalogue de 500 produits = Électronique 90, Mode 140, Beauté 80, Maison 150, Jouets 40 ;
50 images de test (10 par catégorie). À l'intérieur d'une catégorie, l'allocation est équilibrée entre
sous-catégories (petites sous-catégories prises en entier, reste partagé à parts égales), avec un plafond
de 40 % par sous-catégorie ; des sous-catégories « compléments » comblent le manque si nécessaire. La
répartition effective est consignée dans `data/reports/selection_report.json`.

**Nettoyage** :

1. Correspondance du chemin `ground_truth_category` avec une sous-catégorie SmartShop
   (`pipeline/taxonomy.py`, expressions vérifiées sur les chemins réels de l'audit) ; accessoires et
   pièces détachées exclus lorsqu'ils figurent sous le nœud retenu.
2. Exclusion des produits d'occasion (`ground_truth_is_secondhand`).
3. Exclusion des titres à alphabet non latin ; titres vides ou de moins de 3 caractères.
4. Exclusion de mots sensibles (contenu adulte, armes) dans le titre/la description.
5. Filtre de cohérence titre/catégorie par mots-clés (désactivable avec `--no-keyword-check`) :
   des étiquettes incohérentes ont été observées dans l'aperçu du dataset (voir §6).
6. Descriptions vides ou contenant du CSS/JS : remplacées par le nom du produit.
7. Images : décodage obligatoire, plus petit côté ≥ 200 px, rapport d'aspect ≤ 2,5,
   rejet des images quasi uniformes, conversion RGB (fond blanc si transparence).
8. Doublons : SHA-256 identique, quasi-doublons par hachage perceptuel dHash
   (distance de Hamming ≤ 4), titres identiques.
9. Les 50 images de test proviennent de lignes sources **différentes** de celles du
   catalogue, avec contrôle SHA-256 et dHash catalogue ↔ test.

**Encodage et import** : `products.csv` est écrit en UTF-8 sans BOM, lu explicitement en UTF-8,
et SQLite déclare également l'encodage UTF-8. Les chaînes accentuées du CSV et de la base sont
identiques ; les caractères mal affichés dans certains terminaux Windows peuvent provenir de leur
page de code et ne signifient pas que les données stockées sont corrompues. Sept caractères U+FFFD
(`�`) étaient présents dans la description de P0075 ; leur symbole d'origine est irrécupérable. La
migration ponctuelle `python -m pipeline.repair_text_encoding` les remplace par des espaces, après
vérification de la lisibilité et de la présence des caractéristiques décrites. Elle sauvegarde
octet pour octet le CSV et SQLite avant modification, puis vérifie que les 500 produits et les
500 vecteurs CBIR sont inchangés. Le réimport sauvegarde aussi la base existante et recopie les
vecteurs si l'image correspondante n'a pas changé.

## 5. Prix : données fictives de démonstration

Le dataset **ne contient aucun prix**. Tous les prix de `products.csv` et de la base sont
**fictifs**, exprimés en dirhams marocains (MAD), et ne correspondent à aucune offre réelle.

* Génération déterministe (graine 42 + identifiant produit), donc reproductible.
* Fourchette propre à chaque sous-catégorie (définie dans `pipeline/taxonomy.py`,
  ex. smartphones 1 200–12 000 MAD, shampoings 30–400 MAD), distribution biaisée vers les
  prix bas, puis arrondi « psychologique » (… 9 ou … 99).
* Chaque produit porte `price_is_synthetic = 1` et `currency = MAD`.
* À mentionner dans le rapport et dans l'interface (ex. mention « prix de démonstration »).

## 6. Limites connues

* **Bruit d'étiquetage** : dans l'aperçu consulté, certaines étiquettes `ground_truth_category`
  ne correspondaient pas au produit (par ex. une pièce industrielle étiquetée « excavateur »).
  Le filtre par mots-clés réduit ce risque sans l'éliminer ; **parcourez visuellement le
  catalogue final** (dossiers `data/images/catalog/...`) avant la phase 2.
* **Dataset multilingue** : seuls les titres à alphabet latin sont conservés, mais des noms et
  descriptions en anglais, allemand, espagnol, italien, néerlandais, portugais, etc. subsistent.
  Aucune traduction fiable hors ligne n'est disponible dans les dépendances du projet ; les traduire
  sans service externe ou validation humaine risquerait de déformer les caractéristiques originales.
* **Sous-catégories de compléments** : certains produits d'Électronique (composants informatiques,
  accessoires photo/audio) sont moins « emblématiques » que des smartphones ou des caméras ; ils comblent
  la faible disponibilité de la catégorie dans le dataset. À mentionner dans la discussion du rapport.
* **Images de test non indépendantes de la distribution** : elles viennent du même dataset
  (même style de photos catalogue) ; elles seront plus « faciles » que de vraies photos
  prises au smartphone. À signaler dans la discussion des résultats (rapport).
* Les expressions de `taxonomy.py` ont été confrontées aux chemins réels de l'audit ; les nœuds de
  compléments (composants, accessoires, maquillage du visage, soins des cheveux) n'ont été vus qu'au niveau
  de leur préfixe : vérifiez leurs chemins dans le rapport d'audit relancé.
