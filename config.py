"""
config.py - Tous les réglages du projet au même endroit.
J'appelle ce fichiers autrement du nom de Interrupteur 
"""
import os
import os
import unicodedata
from pathlib import Path

# ---------- Dossiers ----------
RACINE = Path(__file__).parent
RAW = RACINE / "data" / "raw"              # fichiers téléchargés (cache)
PROCESSED = RACINE / "data" / "processed"  # fichiers nettoyés
LIVRABLES = RACINE / "livrables"           # PDF, PNG, CSV à rendre
DB = RACINE / "observatoire.db"
SCHEMA_SQL = RACINE / "schema.sql"
for dossier in (RAW, PROCESSED, LIVRABLES):
    dossier.mkdir(parents=True, exist_ok=True)

# ---------- Sources ----------
# sur la page officielle. Si les deux échouent -> cache local (data/raw/.)
URL_PAGE_BM = "https://www.worldbank.org/en/research/commodity-markets"
URL_PINK_SHEET = (
    "https://thedocs.worldbank.org/en/doc/"
    "74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx"
)
# IPIS (International Peace Information Service) : données sur les sites miniers artisanaux.
URL_IPIS =("https://ipisresearch.be/wp-content/uploads/2026/05/"
    "cod_mines_curated_all_opendata_p_ipis.csv")
FICHIER_IPIS_LOCAL = RAW / "cod_mines_curated_all_opendata_p_ipis.csv"
IPIS_EXCLURE_SITES_VIDES = True
# USGS automatique : le script télécharge les PDF "Mineral Commodity Summaries" et lit le tableau
# "World Mine Production" (lignes "Congo (Kinshasa)" et "World total"). Mets False pour tout faire à la main.
USGS_AUTO = True
# Éditions des PDF à lire : 2017 -> 2026 = 10 éditions (chaque édition donne 2 années ; la plus récente gagne si une année est répétée)
USGS_EDITIONS = list(range(2017, 2027))
URL_USGS_PDF = "https://pubs.usgs.gov/periodicals/mcs{annee}/mcs{annee}-{chapitre}.pdf"
CHAPITRES_USGS = {"cuivre": "copper", "cobalt": "cobalt", "étain": "tin", "coltan": "tantalum",
                  "or": "gold", "zinc": "zinc", "diamant": "diamond-industrial"}   # noms de fichiers à vérifier
# Cours mensuels des minerais absents du Pink Sheet (cobalt, coltan, diamant) : colonnes minerai, date_cours, cours_usd_t
FICHIER_USGS_LOCAL = RAW / "usgs_production.csv"   # colonnes : minerai, annee, production_rdc_t, production_monde_t, prix_moyen_usd_t
# Chemin absolu vers le fichier de cours complémentaires
FICHIER_COURS_COMPLEMENTAIRES = RAW / "cours_complementaires.csv"
# MetalpriceAPI (source 4) : clé gratuite (100 requêtes/mois) 
METALPRICE_API_KEY = os.environ.get("METALPRICE_API_KEY", "46157ba1052fdd7f69a338e4f5e4d9d6")   # colle ta clé ici OU dans la variable d'environnement
URL_METALPRICE = "https://api.metalpriceapi.com/v1/latest"
# Symboles des métaux chez MetalpriceAPI (XAU or, XCU cuivre, XSN étain ) :
SYMBOLES_METALPRICE = {"or": "XAU", "cuivre": "XCU", "étain": "XSN"}
# UN Comtrade (source 5) : clé gratuite (500 requêtes/jour).
COMTRADE_API_KEY = os.environ.get("COMTRADE_API_KEY", "f6679dfeb65d4b633ccd8bff144abda2")
URL_COMTRADE = "https://comtradeapi.un.org/data/v1/get/C/A/HS"
CODE_PAYS_RDC = 180                                  # code Comtrade de la RDC
# Codes HS  
CODES_HS = {"cuivre": "2603", "cobalt": "8105", "coltan": "2615", "or": "7108",
            "étain": "2609", "zinc": "2608", "diamant": "7102"}
HEADERS = {"User-Agent": "Mozilla/5.0 (observatoire-minerais; projet Kadea)"}
ANNEE_DEBUT = 2010                  # on garde les cours depuis cette année

# ---------- Minerais : (nom, symbole, unité d'origine, colonne dans le Pink Sheet) ----------
# colonne = None -> pas dans le Pink Sheet (cobalt, coltan, diamant) : ajoute leurs cours dans data/raw/cours_complementaires.csv
MINERAIS = [
    ("cuivre",  "Cu", "USD/t",   "Copper"),
    ("cobalt",  "Co", "USD/t",   None),
    ("étain",   "Sn", "USD/t",   "Tin"),
    ("or",      "Au", "USD/toz", "Gold"),
    ("coltan",  "Ta", "USD/t",   None),
    ("zinc",    "Zn", "USD/t",   "Zinc"),
    ("diamant", "C",  "USD/t",   None),
    ("nickel",  "Ni", "USD/t",   "Nickel"),   # référence seulement (hors matrice)
]
MINERAIS_CIBLES = ["cuivre", "cobalt", "étain", "or", "coltan", "zinc", "diamant"]
ONCE_TROY_PAR_TONNE = 32150.7466      # 1 tonne = 32 150,7466 onces troy

# ---------- Provinces (chef-lieu = repère pour la carte) ----------
PROVINCES = {
    "Lualaba":      (-10.71, 25.47),
    "Haut-Katanga": (-11.66, 27.48),
    "Sud-Kivu":     (-2.51, 28.86),
    "Nord-Kivu":    (-1.68, 29.22),
    "Maniema":      (-2.95, 25.92),
    "Tanganyika":   (-5.93, 29.19),
    "Kasaï":        (-6.42, 20.80),
}
# Contexte géologique SIMPLIFIÉ (connaissance générale) 
MINERAIS_PAR_PROVINCE = {
    "Lualaba":      ["cuivre", "cobalt"],
    "Haut-Katanga": ["cuivre", "cobalt", "zinc"],
    "Sud-Kivu":     ["or", "étain", "coltan"],
    "Nord-Kivu":    ["coltan", "étain", "or"],
    "Maniema":      ["étain", "or", "coltan"],
    "Tanganyika":   ["étain", "or"],
    "Kasaï":        ["diamant"],
}
# IPIS ne couvre que l'EST de la RDC : ailleurs, la densité de sites est "non mesurée".
PROVINCES_COUVERTES_IPIS = ["Sud-Kivu", "Nord-Kivu", "Maniema", "Tanganyika"]

# ---------- Règle métier : seuils et score de priorité (/100) ----------
SEUILS = {
    "hausse_12m": 5.0,    # % : au-dessus -> tendance favorable
    "baisse_12m": -5.0,   # % : en dessous -> Non prioritaire
    "vol_max": 40.0,      # % annualisée : au-dessus -> pas de Prioritaire
    "sites_min": 1,       # moins -> zone non prouvée
    "sites_max": 150,      # plus  -> zone saturée
}
# Poids du score de priorité (somme = 1)
POIDS_SCORE = {"tendance": 0.35, "potentiel": 0.30, "risque": 0.20, "densite": 0.15}
TENDANCE_MIN, TENDANCE_MAX = -20.0, 20.0   # variation 12 mois qui vaut 0 et 100 points
VOL_MAX_SCORE = 60.0                       # volatilité qui vaut 0 point

# reconnaître les noms des minerais et des provinces, même lorsque les accents ou les espaces sont différents.
def sans_accent(texte):
    """'Étain ' -> 'etain' : sert à comparer des noms écrits différemment."""
    texte = unicodedata.normalize("NFD", str(texte))
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")
    return texte.strip().lower()

def nom_canonique_minerai(texte):
    """Retrouve le nom officiel du minerai ('etain' -> 'étain'). None si inconnu."""
    for nom, *_ in MINERAIS:
        if sans_accent(nom) == sans_accent(texte):
            return nom
    return None

def nom_canonique_province(texte):
    for nom in PROVINCES:
        if sans_accent(nom) == sans_accent(texte):
            return nom
    return None
