"""
etl.py - E (collecter) -> T (nettoyer) -> L (charger dans SQLite).
Repli en 2 niveaux pour chaque source :  1) source réelle en ligne   2) cache local data/raw/
AUCUNE donnée n'est inventée : si une source n'a répondu ni en ligne ni en cache, sa table reste vide
et le script me le dit clairement.
"""
import re
import sqlite3
from datetime import date, datetime

import numpy as np
import pandas as pd
import requests

import config as C


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}")


def telecharger(url):
    """Télécharge un fichier depuis internet. Retourne les octets, ou None si ça échoue."""
    try:
        rep = requests.get(url, headers=C.HEADERS, timeout=60) #transmet les informations définies dans ma configuration.
        rep.raise_for_status()
        return rep.content
    except Exception as e:
        log(f"  échec téléchargement ({type(e).__name__})")
        return None


# =====================================================================
# SOURCE 1 : Pink Sheet (cours mensuels) + fichier de cours complémentaires
# =====================================================================
COL_COURS = ["minerai", "date_cours", "cours_usd_t", "source"]


def collecter_pink_sheet():
    """Retourne le chemin du .xlsx (téléchargé, sinon en cache) ou None."""
    liens = [C.URL_PINK_SHEET]
    page = telecharger(C.URL_PAGE_BM)             # le lien change à chaque publication : on le recherche sur la page
    if page:
        trouves = re.findall(r'https://thedocs\.worldbank\.org[^"\']*CMO-Historical-Data-Monthly\.xlsx',
                             page.decode("utf-8", "ignore"))
        liens = trouves + liens
    for lien in liens:
        log(f"Pink Sheet : essai {lien[:70]}...")
        contenu = telecharger(lien)
        if contenu and contenu[:2] == b"PK":      # un .xlsx est un zip : il commence par 'PK'
            chemin = C.RAW / f"pink_sheet_{date.today():%Y%m%d}.xlsx"
            chemin.write_bytes(contenu)
            (C.RAW / "telechargement.txt").write_text(
                f"Pink Sheet telecharge le {date.today():%d/%m/%Y}\nURL: {lien}\nLicence: CC BY 4.0\n", encoding="utf-8")
            log("  OK : source réelle")
            return chemin
    caches = sorted(C.RAW.glob("pink_sheet_*.xlsx"))
    if caches:
        log(f"  repli : cache {caches[-1].name}")
        return caches[-1]
    return None


def nettoyer_pink_sheet(chemin):
    """Feuille 'Monthly Prices' -> tableau long : minerai, date_cours, cours_usd_t, source."""
    brut = pd.read_excel(chemin, sheet_name="Monthly Prices", header=None)
    ligne_noms = next(i for i in range(min(20, len(brut)))
                      if brut.iloc[i].astype(str).str.strip().str.lower().eq("copper").any()) # recherche la ligne qui contient le nom de la colonne Copper (cuivre). Elle permet de repérer les véritables en-têtes.
    noms = brut.iloc[ligne_noms].astype(str).str.strip().str.lower() # Récupère les noms des colonnes et les met en minuscules.
    donnees = brut[brut.iloc[:, 0].astype(str).str.match(r"^\d{4}M\d{2}$")]          # lignes du type 1960M01
    dates = pd.to_datetime(donnees.iloc[:, 0].str.replace("M", "-") + "-01")
    morceaux = []
    for nom, _, _, colonne in C.MINERAIS:
        if colonne is None:
            continue # Ignore les minerais qui n'ont pas de colonne de cours dans le Pink Sheet.
        idx = noms[noms == colonne.lower()].index # recherche la position de la colonne du minerai dans Excel.
        if len(idx) == 0:
            log(f"  colonne {colonne} introuvable dans le Pink Sheet")
            continue
        valeurs = pd.to_numeric(donnees.iloc[:, idx[0]], errors="coerce")             # '..' -> vide
        if colonne == "Gold":
            valeurs = valeurs * C.ONCE_TROY_PAR_TONNE                                 # USD/once -> USD/t
        morceaux.append(pd.DataFrame({"minerai": nom, "date_cours": dates.values, "cours_usd_t": valeurs.values}))
    df = pd.concat(morceaux, ignore_index=True)
    df = df.dropna(subset=["cours_usd_t"])
    df = df[(df["cours_usd_t"] > 0) & (df["date_cours"].dt.year >= C.ANNEE_DEBUT)]
    df = df.drop_duplicates(subset=["minerai", "date_cours"], keep="last")
    df["date_cours"] = df["date_cours"].dt.strftime("%Y-%m-01")
    df["source"] = "pink_sheet"
    return df.reset_index(drop=True)


def lire_cours_complementaires():
    """Cours des minerais absents du Pink Sheet (CSV : minerai, date_cours, cours_usd_t)."""
    f = C.FICHIER_COURS_COMPLEMENTAIRES
    if not f.exists():
        return pd.DataFrame(columns=COL_COURS)
    df = pd.read_csv(f)
    df["minerai"] = df["minerai"].map(C.nom_canonique_minerai)
    df["date_cours"] = pd.to_datetime(df["date_cours"], errors="coerce")
    df["cours_usd_t"] = pd.to_numeric(df["cours_usd_t"], errors="coerce")
    df = df.dropna(subset=["minerai", "date_cours", "cours_usd_t"])
    df = df[df["cours_usd_t"] > 0]
    df["date_cours"] = df["date_cours"].dt.strftime("%Y-%m-01")
    df["source"] = "fichier_local"
    if len(df):
        log(f"Cours complémentaires : {len(df)} lignes lues dans {f.name}")
    return df[COL_COURS]


def preparer_cours(): # réunir les cours de la Banque mondiale et les cours complémentaires dans un seul DataFrame, puis vérifier que les données nécessaires sont disponibles.
    chemin = collecter_pink_sheet()
    pink = nettoyer_pink_sheet(chemin) if chemin else pd.DataFrame(columns=COL_COURS)
    cours = pd.concat([pink, lire_cours_complementaires()], ignore_index=True)
    cours = cours.drop_duplicates(subset=["minerai", "date_cours"], keep="first")      # le Pink Sheet gagne
    if cours.empty:
        log("COURS : aucune donnée (ni en ligne, ni en cache). Vérifie URL_PINK_SHEET dans config.py.")
    manquants = [m for m in C.MINERAIS_CIBLES if m not in set(cours["minerai"])]
    if len(cours) and manquants:
        log(f"COURS manquants (pas de donnée, pas de KPI) : {', '.join(manquants)} -> data/raw/cours_complementaires.csv")
    return cours.reset_index(drop=True)


# =====================================================================
# SOURCE 3 : IPIS (sites miniers)
# =====================================================================
COL_SITES = ["id_site", "nom", "province", "date_visite", "nb_travailleurs", "acces_saison_seche",
             "acces_saison_humide", "latitude", "longitude", "source"]
COL_LIAISONS = ["id_site", "minerai", "rang"]

MAP_PROVINCES = {
    "south kivu": "Sud-Kivu", "sud kivu": "Sud-Kivu", "sud-kivu": "Sud-Kivu",
    "north kivu": "Nord-Kivu", "nord kivu": "Nord-Kivu", "nord-kivu": "Nord-Kivu",
    "maniema": "Maniema", "tanganyika": "Tanganyika", "lualaba": "Lualaba",
    "haut-katanga": "Haut-Katanga", "haut katanga": "Haut-Katanga", "upper katanga": "Haut-Katanga",
    "kasai": "Kasaï", "kasai-central": "Kasaï", "kasai central": "Kasaï",
} #  Ce dictionnaire permet de remplacer toutes les variantes par une seule écriture officielle.
MAP_MINERAIS = {
    "gold": "or", "or": "or", "cassiterite": "étain", "tin": "étain", "etain": "étain",
    "coltan": "coltan", "tantalum": "coltan", "copper": "cuivre", "cuivre": "cuivre",
    "cobalt": "cobalt", "diamond": "diamant", "diamant": "diamant", "zinc": "zinc",
} 


def lire_csv_souple(source):
    """Lit un CSV (fichier ou lien) en détectant le séparateur ( , ou ; ) et l'encodage (utf-8, sinon latin-1)."""
    try:
        return pd.read_csv(source, sep=None, engine="python", encoding="utf-8-sig")
    except UnicodeDecodeError:
        return pd.read_csv(source, sep=None, engine="python", encoding="latin-1")


def collecter_ipis():
    """DataFrame brut IPIS (lien direct, sinon fichier local) ou None."""
    if C.URL_IPIS:
        try:
            df = lire_csv_souple(C.URL_IPIS)
            if "pcode" not in [str(c).strip().lower() for c in df.columns]:
                raise ValueError("ce lien ne donne pas le CSV IPIS (colonne 'pcode' absente) : c'est probablement une page web")
            C.FICHIER_IPIS_LOCAL.parent.mkdir(parents=True, exist_ok=True)
            df.to_csv(C.FICHIER_IPIS_LOCAL, index=False)              # on met à jour le cache
            (C.RAW / "telechargement_ipis.txt").write_text(
                f"IPIS telecharge le {date.today():%d/%m/%Y}\nURL: {C.URL_IPIS}\nLicence: ODC-BY 1.0\n", encoding="utf-8")
            log("IPIS : source réelle")
            return df
        except Exception as e:
            log(f"IPIS : lien en échec ({type(e).__name__} : {str(e)[:150]})")
    if C.FICHIER_IPIS_LOCAL.exists():
        log("IPIS : repli, fichier local")
        return lire_csv_souple(C.FICHIER_IPIS_LOCAL)
    return None


def nettoyer_ipis(brut):
    df = brut.copy() # crée une copie des données originales
    df.columns = [c.strip().lower() for c in df.columns]
    df = df.rename(columns={"worrks_numb": "workers_numb", "lat": "latitude", "lon": "longitude", "lng": "longitude"})
    for col in ["pcode", "name", "visit_date", "province", "workers_numb", "access_dry", "access_wet",
                "mineral1", "mineral2", "mineral3", "latitude", "longitude"]:
        if col not in df.columns:
            df[col] = np.nan
    df = df.dropna(subset=["pcode"]).copy() # supprime les lignes qui n'ont pas de code d'identification du site.
    df["pcode"] = df["pcode"].astype(str).str.strip() # transforme les codes en texte et supprime les espaces inutiles.
    df["visit_date"] = pd.to_datetime(df["visit_date"], errors="coerce")
    df = df.sort_values("visit_date").drop_duplicates(subset="pcode", keep="last")             # doublons
    df["workers_numb"] = pd.to_numeric(df["workers_numb"], errors="coerce").fillna(0).astype(int)
    if getattr(C, "IPIS_EXCLURE_SITES_VIDES", True):
        exclus = int((df["workers_numb"] <= 0).sum())
        df = df[df["workers_numb"] > 0].copy()
        log(f"IPIS : {exclus} sites sans travailleur (0 ou vide) exclus")
    def normaliser_province(p):     # harmonise les noms des provinces en utilisant MAP_PROVINCES, pour éviter les différences d'écriture.                 
        if pd.isna(p):
            return None
        p = str(p).strip()
        return MAP_PROVINCES.get(C.sans_accent(p), p.title()) if p else None
    df["province"] = df["province"].map(normaliser_province)
    df["visit_date"] = df["visit_date"].dt.strftime("%Y-%m-%d")
    sites = pd.DataFrame({
        "id_site": df["pcode"], "nom": df["name"], "province": df["province"], "date_visite": df["visit_date"],
        "nb_travailleurs": df["workers_numb"], "acces_saison_seche": df["access_dry"],
        "acces_saison_humide": df["access_wet"],
        "latitude": pd.to_numeric(df["latitude"], errors="coerce"),
        "longitude": pd.to_numeric(df["longitude"], errors="coerce"), "source": "ipis"})
    sites = sites.dropna(subset=["province"]) # supprime les sites dont la province est inconnue
    liaisons = []
    for rang, col in enumerate(["mineral1", "mineral2", "mineral3"], start=1): # parcourt les trois colonnes de minerais et attribue un rang à chaque minerai.
        tmp = pd.DataFrame({"id_site": df["pcode"], "minerai": df[col].astype(str).map(
            lambda x: MAP_MINERAIS.get(C.sans_accent(x))), "rang": rang})
        liaisons.append(tmp.dropna(subset=["minerai"]))                  # minerai inconnu ignoré
    liaisons = pd.concat(liaisons).drop_duplicates(subset=["id_site", "minerai"]) # les associations répétées entre un même site et un même minerai sont supprimées.
    liaisons = liaisons[liaisons["id_site"].isin(sites["id_site"])] # supprime les liaisons vers des sites qui ont été exclus (par exemple, ceux sans province).
    return sites.reset_index(drop=True), liaisons.reset_index(drop=True)


def preparer_sites():
    brut = collecter_ipis()
    if brut is None:
        log(f"IPIS : AUCUN FICHIER trouvé à cet endroit exact : {C.FICHIER_IPIS_LOCAL}")
        log("      -> mets le CSV dans ce dossier avec ce nom exact (attention aux extensions cachées : .csv.csv), ou renseigne URL_IPIS")
        return pd.DataFrame(columns=COL_SITES), pd.DataFrame(columns=COL_LIAISONS)
    sites, liaisons = nettoyer_ipis(brut)
    log(f"IPIS : {len(brut)} lignes lues, {len(sites)} sites retenus, {len(liaisons)} liens site-minerai")
    if sites.empty:
        log(f"IPIS : aucun site retenu. Colonnes du fichier : {list(brut.columns)}")
    return sites, liaisons


# =====================================================================
# SOURCE 2 : USGS (production)
# =====================================================================
COL_PROD = ["minerai", "annee", "production_rdc_t", "production_monde_t", "prix_moyen_usd_t", "source"]


def preparer_production(): # Récupère les données de production minière de la RDC et du monde à partir des rapports USGS, puis les nettoyer pour obtenir un DataFrame exploitable.
    if C.USGS_AUTO:                                   # essaie de lire les PDF USGS tout seul
        try:
            import usgs_auto
            usgs_auto.mettre_a_jour()
        except Exception as ex:
            log(f"USGS auto : échec ({type(ex).__name__}) -> on continue avec le fichier manuel")
    if C.FICHIER_USGS_LOCAL.exists():
        df = pd.read_csv(C.FICHIER_USGS_LOCAL)
        df["minerai"] = df["minerai"].map(C.nom_canonique_minerai)
        for col in ["annee", "production_rdc_t", "production_monde_t", "prix_moyen_usd_t"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df["source"] = "usgs"
        df = df.dropna(subset=["minerai", "annee", "production_rdc_t"]).drop_duplicates(subset=["minerai", "annee"], keep="last")
        if len(df):
            log(f"USGS : {len(df)} lignes lues dans {C.FICHIER_USGS_LOCAL.name}")
            return df[COL_PROD]
    log("USGS : aucune donnée. Vérifie CHAPITRES_USGS / USGS_EDITIONS dans config.py ou remplis data/raw/usgs_production.csv.")
    return pd.DataFrame(columns=COL_PROD)


# =====================================================================
# SOURCE 4 : MetalpriceAPI (cours spot)   SOURCE 5 : UN Comtrade (exportations)
# =====================================================================
COLS_SPOT = ["minerai", "date_releve", "prix_usd_t", "source"]
COLS_EXPORT = ["minerai", "annee", "code_hs", "valeur_usd", "volume_kg", "prix_implicite_usd_t", "source"]
CACHE_SPOT = C.RAW / "spot_metalprice.csv"
CACHE_COMTRADE = C.RAW / "comtrade_rdc.csv"


def preparer_spot(cours):
    """Cours spot en USD/t. Niveau 1 : API ; niveau 2 : cache. Sans clé ni cache : tableau vide."""
    jour = date.today().strftime("%Y-%m-%d")
    deja = CACHE_SPOT.exists() and (pd.read_csv(CACHE_SPOT)["date_releve"] == jour).any()
    if C.METALPRICE_API_KEY and deja:                 # offre gratuite : 100 requêtes/mois -> 1 seul appel par jour
        log("MetalpriceAPI : déjà relevé aujourd'hui (cache), pas de nouvel appel")
    elif C.METALPRICE_API_KEY:
        try:
            rep = requests.get(C.URL_METALPRICE, timeout=30, params={"api_key": C.METALPRICE_API_KEY, "base": "USD"})
            donnees = rep.json()
            if "rates" not in donnees:                              # ex. clé invalide, quota dépassé, plan non autorisé
                log(f"  MetalpriceAPI a répondu une erreur : {donnees.get('error', donnees)}")
                raise ValueError("réponse sans 'rates'")
            taux = donnees["rates"]                                 # 1 USD = taux onces de métal
            nouveaux = []
            for nom, sym in C.SYMBOLES_METALPRICE.items():
                if not taux.get(sym):
                    dispo = sorted(k for k in taux if k.startswith("X") and k not in ("XOF", "XAF", "XCD", "XPF", "XDR", "XCG", "XSU", "XUA"))
                    log(f"  symbole {sym} ({nom}) absent. Symboles métaux disponibles chez toi : {', '.join(dispo)}")
                    continue
                prix = (1 / float(taux[sym])) * C.ONCE_TROY_PAR_TONNE   # USD/once -> USD/t
                ref = cours.loc[cours["minerai"] == nom, "cours_usd_t"]
                if len(ref) and not (0.5 <= prix / ref.iloc[-1] <= 2):     # garde-fou : symbole ou unité faux ?
                    log(f"  spot {nom} incohérent avec le dernier cours mensuel : ignoré (vérifie symbole et unité)")
                    continue
                nouveaux.append({"minerai": nom, "date_releve": jour, "prix_usd_t": round(prix, 2), "source": "metalpriceapi"})
            if nouveaux:
                ancien = pd.read_csv(CACHE_SPOT) if CACHE_SPOT.exists() else pd.DataFrame(columns=COLS_SPOT)
                pd.concat([ancien, pd.DataFrame(nouveaux)]).drop_duplicates(["minerai", "date_releve"], keep="last") \
                    .to_csv(CACHE_SPOT, index=False)
                log("MetalpriceAPI : source réelle")
        except Exception as ex:
            log(f"MetalpriceAPI : échec ({type(ex).__name__})")
    else:
        log("MetalpriceAPI : pas de clé dans config.py -> pas de cours spot")
    if CACHE_SPOT.exists():
        return pd.read_csv(CACHE_SPOT)[COLS_SPOT]
    return pd.DataFrame(columns=COLS_SPOT)


def ajouter_prix_implicite(df):
    vol_t = df["volume_kg"] / 1000
    df["prix_implicite_usd_t"] = (df["valeur_usd"] / vol_t).where(vol_t > 0)
    return df


def preparer_exportations():
    """Exportations RDC par minerai et par année. Niveau 1 : API ; niveau 2 : cache. Sans clé ni cache : vide."""
    annees = list(range(date.today().year - 6, date.today().year))
    deja = CACHE_COMTRADE.exists() and date.fromtimestamp(CACHE_COMTRADE.stat().st_mtime) == date.today()
    if C.COMTRADE_API_KEY and deja:                   # économise le quota : 1 seul appel par jour
        log("UN Comtrade : déjà téléchargé aujourd'hui (cache), pas de nouvel appel")
    elif C.COMTRADE_API_KEY:
        lignes = []
        for nom, hs in C.CODES_HS.items():
            try:
                rep = requests.get(C.URL_COMTRADE, timeout=60, headers={"Ocp-Apim-Subscription-Key": C.COMTRADE_API_KEY},
                                   params={"reporterCode": C.CODE_PAYS_RDC, "period": ",".join(map(str, annees)),
                                           "cmdCode": hs, "flowCode": "X", "partnerCode": 0})
                rep.raise_for_status()
                for d in rep.json().get("data", []):
                    lignes.append({"minerai": nom, "annee": int(d["period"]), "code_hs": hs,
                                   "valeur_usd": d.get("primaryValue"), "volume_kg": d.get("netWgt")})
            except Exception as ex:
                log(f"  Comtrade {nom} (HS {hs}) : échec ({type(ex).__name__})")
        if lignes:
            df = pd.DataFrame(lignes)
            df[["valeur_usd", "volume_kg"]] = df[["valeur_usd", "volume_kg"]].apply(pd.to_numeric, errors="coerce")
            df = df.groupby(["minerai", "annee", "code_hs"], as_index=False).agg(
                valeur_usd=("valeur_usd", "sum"), volume_kg=("volume_kg", "sum"))
            ajouter_prix_implicite(df).to_csv(CACHE_COMTRADE, index=False)
            log("UN Comtrade : source réelle")
    else:
        log("UN Comtrade : pas de clé dans config.py -> pas d'exportations")
    if CACHE_COMTRADE.exists():
        df = pd.read_csv(CACHE_COMTRADE)
        df["source"] = "comtrade"
        return df[COLS_EXPORT]
    return pd.DataFrame(columns=COLS_EXPORT)


# =====================================================================
# CHARGEMENT SQLite (idempotent : on peut rejouer sans doublons)
# =====================================================================
def connecter():
    con = sqlite3.connect(C.DB)
    con.execute("PRAGMA foreign_keys = ON")
    return con


def num(x):
    return None if pd.isna(x) else float(x)


def txt(x):
    return None if pd.isna(x) else x


def charger(con, cours, sites, liaisons, production, spot, expo):
    con.executescript(C.SCHEMA_SQL.read_text(encoding="utf-8"))
    # --- minerais et provinces : listes de référence du projet (config.py), pas des données mesurées ---
    sources = cours.groupby("minerai")["source"].first().to_dict() if len(cours) else {}
    for nom, symbole, unite, _ in C.MINERAIS:
        con.execute("""INSERT INTO minerais(nom, symbole, unite_cours, source_cours) VALUES (?,?,?,?)
                       ON CONFLICT(nom) DO UPDATE SET symbole=excluded.symbole,
                       unite_cours=excluded.unite_cours, source_cours=excluded.source_cours""",
                    (nom, symbole, unite, sources.get(nom)))
    id_min = dict(con.execute("SELECT nom, id_minerai FROM minerais"))
    for nom, (lat, lon) in C.PROVINCES.items():
        con.execute("""INSERT INTO provinces(nom, latitude, longitude, cible) VALUES (?,?,?,1)
                       ON CONFLICT(nom) DO UPDATE SET latitude=excluded.latitude,
                       longitude=excluded.longitude, cible=1""", (nom, lat, lon))
    for nom in set(sites["province"]) - set(C.PROVINCES):
        con.execute("INSERT OR IGNORE INTO provinces(nom, cible) VALUES (?,0)", (nom,))
    id_prov = dict(con.execute("SELECT nom, id_province FROM provinces"))
    # --- données ---
    con.executemany("INSERT OR REPLACE INTO cours_mensuels VALUES (?,?,?,?)",
                    [(id_min[r.minerai], r.date_cours, float(r.cours_usd_t), r.source) for r in cours.itertuples()])
    con.executemany("""INSERT INTO sites_miniers(id_site, nom, id_province, date_visite, nb_travailleurs,
                       acces_saison_seche, acces_saison_humide, latitude, longitude, source)
                       VALUES (?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(id_site) DO UPDATE SET nom=excluded.nom, id_province=excluded.id_province,
                       date_visite=excluded.date_visite, nb_travailleurs=excluded.nb_travailleurs,
                       acces_saison_seche=excluded.acces_saison_seche, acces_saison_humide=excluded.acces_saison_humide,
                       latitude=excluded.latitude, longitude=excluded.longitude, source=excluded.source""",
                    [(r.id_site, txt(r.nom), id_prov[r.province], txt(r.date_visite), int(r.nb_travailleurs),
                      txt(r.acces_saison_seche), txt(r.acces_saison_humide), num(r.latitude), num(r.longitude), r.source)
                     for r in sites.itertuples()])
    con.executemany("INSERT OR REPLACE INTO site_minerai VALUES (?,?,?)",
                    [(r.id_site, id_min[r.minerai], int(r.rang)) for r in liaisons.itertuples()])
    con.executemany("INSERT OR REPLACE INTO production_rdc VALUES (?,?,?,?,?,?)",
                    [(id_min[r.minerai], int(r.annee), num(r.production_rdc_t), num(r.production_monde_t),
                      num(r.prix_moyen_usd_t), r.source) for r in production.itertuples()])
    con.executemany("INSERT OR REPLACE INTO prix_spot VALUES (?,?,?,?)",
                    [(id_min[r.minerai], r.date_releve, float(r.prix_usd_t), r.source) for r in spot.itertuples()])
    con.executemany("INSERT OR REPLACE INTO exportations_rdc VALUES (?,?,?,?,?,?,?)",
                    [(id_min[r.minerai], int(r.annee), r.code_hs, num(r.valeur_usd), num(r.volume_kg),
                      num(r.prix_implicite_usd_t), r.source) for r in expo.itertuples()])
    con.commit()
    if len(sites):          # IPIS = photo complète : on remplace les anciens sites
        con.execute("DELETE FROM site_minerai")
        con.execute("DELETE FROM sites_miniers")

TABLES_DONNEES = ["cours_mensuels", "sites_miniers", "site_minerai", "production_rdc", "prix_spot", "exportations_rdc"]


def compter(con):
    return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES_DONNEES}


def main():
    log("=== ETL ===")
    cours = preparer_cours()
    sites, liaisons = preparer_sites()
    production = preparer_production()
    spot = preparer_spot(cours)
    expo = preparer_exportations()
    if len(cours):                                    # extrait filtré RDC (livrable L1)
        extrait = cours[cours["minerai"].isin(C.MINERAIS_CIBLES)]
        extrait.to_csv(C.LIVRABLES / "extrait_source.csv", index=False, encoding="utf-8")
        log(f"extrait_source.csv : {len(extrait)} lignes")
    con = connecter()
    charger(con, cours, sites, liaisons, production, spot, expo)
    avant = compter(con)
    charger(con, cours, sites, liaisons, production, spot, expo)          # REJEU
    apres = compter(con)
    log(f"Lignes chargées : {avant}")
    assert avant == apres, "doublons détectés !"
    vides = [t for t, n in avant.items() if n == 0]
    if vides:
        log(f"TABLES VIDES (source non renseignée) : {', '.join(vides)}")
    if sum(avant.values()):
        log("PREUVE DE REJEU : OK, aucun doublon après 2 chargements")
        (C.LIVRABLES / "preuve_rejeu.txt").write_text(
            f"1er chargement : {avant}\n2e chargement  : {apres}\nIdentiques : {avant == apres}\n", encoding="utf-8")
    con.close()


if __name__ == "__main__":
    main()