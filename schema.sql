-- schema.sql : base observatoire.db (SQLite)
-- PK = clé primaire, FK = clé étrangère. 
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS minerais (
    id_minerai   INTEGER PRIMARY KEY AUTOINCREMENT,
    nom          TEXT NOT NULL UNIQUE,
    symbole      TEXT,
    unite_cours  TEXT,               -- unité d'origine de la source
    source_cours TEXT                -- Pink Sheet / fichier local
);

CREATE TABLE IF NOT EXISTS cours_mensuels (
    id_minerai   INTEGER NOT NULL REFERENCES minerais(id_minerai),
    date_cours   TEXT    NOT NULL,   -- AAAA-MM-01
    cours_usd_t  REAL    NOT NULL CHECK (cours_usd_t > 0),
    source       TEXT    NOT NULL,   -- pink_sheet | fichier_local
    PRIMARY KEY (id_minerai, date_cours)
);

CREATE TABLE IF NOT EXISTS provinces (
    id_province  INTEGER PRIMARY KEY AUTOINCREMENT,
    nom          TEXT NOT NULL UNIQUE,
    latitude     REAL,
    longitude    REAL,
    cible        INTEGER NOT NULL DEFAULT 0   -- 1 = province de la matrice
);

CREATE TABLE IF NOT EXISTS sites_miniers (
    id_site          TEXT PRIMARY KEY,         -- pcode IPIS
    nom              TEXT,
    id_province      INTEGER REFERENCES provinces(id_province),
    date_visite      TEXT,
    nb_travailleurs  INTEGER DEFAULT 0,
    acces_saison_seche  TEXT,
    acces_saison_humide TEXT,
    latitude         REAL,
    longitude        REAL,
    source           TEXT NOT NULL             -- ipis
);

-- Un site peut avoir plusieurs minerais : table de liaison (relation N-N)
CREATE TABLE IF NOT EXISTS site_minerai (
    id_site      TEXT    NOT NULL REFERENCES sites_miniers(id_site),
    id_minerai   INTEGER NOT NULL REFERENCES minerais(id_minerai),
    rang         INTEGER NOT NULL DEFAULT 1,   -- 1 = minerai principal (mineral1)
    PRIMARY KEY (id_site, id_minerai)
);

CREATE TABLE IF NOT EXISTS production_rdc (
    id_minerai         INTEGER NOT NULL REFERENCES minerais(id_minerai),
    annee              INTEGER NOT NULL,
    production_rdc_t   REAL,
    production_monde_t REAL,
    prix_moyen_usd_t   REAL,
    source             TEXT NOT NULL,          -- usgs
    PRIMARY KEY (id_minerai, annee)
);

-- Source 4 : cours spot (MetalpriceAPI), un relevé par jour et par minerai
CREATE TABLE IF NOT EXISTS prix_spot (
    id_minerai   INTEGER NOT NULL REFERENCES minerais(id_minerai),
    date_releve  TEXT    NOT NULL,   -- AAAA-MM-JJ
    prix_usd_t   REAL    NOT NULL CHECK (prix_usd_t > 0),
    source       TEXT    NOT NULL,   -- metalpriceapi
    PRIMARY KEY (id_minerai, date_releve)
);

-- Source 5 : exportations RDC par minerai (UN Comtrade, codes HS)
CREATE TABLE IF NOT EXISTS exportations_rdc (
    id_minerai            INTEGER NOT NULL REFERENCES minerais(id_minerai),
    annee                 INTEGER NOT NULL,
    code_hs               TEXT,
    valeur_usd            REAL,
    volume_kg             REAL,
    prix_implicite_usd_t  REAL,      -- valeur / (volume en tonnes)
    source                TEXT    NOT NULL,   -- comtrade
    PRIMARY KEY (id_minerai, annee)
);
