-- SmartShop-CBIR : schéma SQLite (phase 1)
-- Les clés étrangères sont activées côté Python (PRAGMA foreign_keys = ON).

CREATE TABLE categories (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    slug  TEXT NOT NULL UNIQUE,
    name  TEXT NOT NULL
);

CREATE TABLE subcategories (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id  INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    slug         TEXT NOT NULL,
    name         TEXT NOT NULL,
    UNIQUE (category_id, slug)
);

CREATE TABLE products (
    id                    TEXT PRIMARY KEY,                       -- ex. P0001
    name                  TEXT NOT NULL,
    description           TEXT NOT NULL DEFAULT '',
    brand                 TEXT NOT NULL DEFAULT '',
    category_id           INTEGER NOT NULL REFERENCES categories(id),
    subcategory_id        INTEGER NOT NULL REFERENCES subcategories(id),
    price                 REAL NOT NULL CHECK (price > 0),
    currency              TEXT NOT NULL DEFAULT 'MAD',
    price_is_synthetic    INTEGER NOT NULL DEFAULT 1 CHECK (price_is_synthetic IN (0, 1)),
    image_path            TEXT NOT NULL UNIQUE,                   -- relatif au dossier data/
    image_sha256          TEXT NOT NULL UNIQUE,
    source_taxonomy_path  TEXT,
    source_row            TEXT,
    created_at            TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_products_category    ON products(category_id);
CREATE INDEX idx_products_subcategory ON products(subcategory_id);
CREATE INDEX idx_products_name        ON products(name);

-- Images de test (hors catalogue) avec leur catégorie de référence
CREATE TABLE test_images (
    id                    TEXT PRIMARY KEY,                       -- ex. T001
    title                 TEXT,
    category_id           INTEGER NOT NULL REFERENCES categories(id),
    subcategory_id        INTEGER NOT NULL REFERENCES subcategories(id),
    image_path            TEXT NOT NULL UNIQUE,
    image_sha256          TEXT NOT NULL UNIQUE,
    source_taxonomy_path  TEXT,
    source_row            TEXT
);

-- Vecteurs de caractéristiques MobileNetV2 (remplis en phase 2 par `python -m cbir.index_catalog`)
-- vector          : 1280 float32 little-endian (5120 octets), normalisés L2
-- image_sha256    : empreinte du fichier image lors du calcul (détecte une image modifiée)
-- model_signature : empreinte de la configuration du modèle (détecte une configuration modifiée)
-- Les deux dernières colonnes sont ajoutées par migration additive sur une base existante.
CREATE TABLE product_features (
    product_id       TEXT PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    model_name       TEXT NOT NULL,
    dimension        INTEGER NOT NULL,
    vector           BLOB NOT NULL,
    updated_at       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    image_sha256     TEXT,
    model_signature  TEXT
);
