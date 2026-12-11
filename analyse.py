"""
analyse.py - KPIs, matrice de décision, valeur des sites, alertes.
Lit observatoire.db, écrit les tables prêtes pour Power BI / Looker Studio :
   kpi_minerais, matrice_decision, indice_base100, valeur_sites
"""
import sqlite3
from datetime import datetime

import numpy as np
import pandas as pd

import config as C
from regle_metier import classer, score_priorite


def lire(con, sql):
    return pd.read_sql(sql, con)


#  KPIs
def calculer_kpis(cours):
    """cours : colonnes nom, date_cours, cours_usd_t. Retourne (kpi, indice_base100)."""
    kpis, indices = [], []
    for nom, g in cours.groupby("nom"):
        s = g.sort_values("date_cours").set_index("date_cours")["cours_usd_t"]
        actuel = s.iloc[-1]
        var12 = (actuel / s.iloc[-13] - 1) * 100 if len(s) > 12 else None          # KPI 1
        var5 = (actuel / s.iloc[-61] - 1) * 100 if len(s) > 60 else None
        rend = np.log(s).diff().dropna().iloc[-12:]
        vol = rend.std() * np.sqrt(12) * 100 if len(rend) >= 6 else None            # KPI 2
        kpis.append({"minerai": nom, "date_ref": s.index[-1], "cours_actuel_usd_t": actuel,
                     "var_12m_pct": var12, "var_5ans_pct": var5, "volatilite_pct": vol,
                     "ecart_historique_pct": (actuel / s.mean() - 1) * 100})                 # KPI 3
        derniers = s.iloc[-61:]                                                     # 5 ans
        idx = pd.DataFrame({"minerai": nom, "date_cours": derniers.index,
                            "indice_base100": derniers.values / derniers.iloc[0] * 100})
        indices.append(idx)
    return pd.DataFrame(kpis), pd.concat(indices, ignore_index=True)


#  KPIs 3, 4, 5 (spot, concentration, exportations)
def enrichir_kpis(con, kpi, densite):
    # KPI 3 (suite) : cours spot le plus récent vs dernier cours mensuel
    spot = lire(con, """SELECT m.nom AS minerai, s.prix_usd_t AS cours_spot_usd_t FROM prix_spot s
                        JOIN minerais m USING(id_minerai)
                        WHERE s.date_releve = (SELECT MAX(date_releve) FROM prix_spot x WHERE x.id_minerai = s.id_minerai)""")
    kpi = kpi.merge(spot, on="minerai", how="left")
    kpi["ecart_spot_pct"] = (kpi["cours_spot_usd_t"] / kpi["cours_actuel_usd_t"] - 1) * 100
    # KPI 4 : concentration des sites (indice de Herfindahl, 0 à 1) + part de la RDC dans la production mondiale (USGS)
    conc = []
    for m, g in densite.groupby("minerai"):
        parts = g["nb_sites"] / g["nb_sites"].sum()
        conc.append({"minerai": m, "hhi_sites": float((parts ** 2).sum()),
                     "province_dominante": g.loc[g["nb_sites"].idxmax(), "province"],
                     "part_province_dominante_pct": float(parts.max() * 100)})
    cols_conc = ["minerai", "hhi_sites", "province_dominante", "part_province_dominante_pct"]
    kpi = kpi.merge(pd.DataFrame(conc, columns=cols_conc), on="minerai", how="left")
    prod = lire(con, """SELECT m.nom AS minerai, p.annee AS annee_production,
                        p.production_rdc_t, p.production_rdc_t * 100.0 / p.production_monde_t AS part_rdc_monde_pct
                        FROM production_rdc p JOIN minerais m USING(id_minerai)
                        WHERE p.annee = (SELECT MAX(annee) FROM production_rdc x WHERE x.id_minerai = p.id_minerai)""")
    kpi = kpi.merge(prod, on="minerai", how="left")
    # KPI 3 : valeur brute estimée de la production (USD) = production RDC (USGS, dernière année) x cours actuel
    kpi["valeur_brute_production_usd"] = kpi["production_rdc_t"] * kpi["cours_actuel_usd_t"]
    # KPI 5 : exportations de la dernière année (valeur, volume, prix implicite)
    expo = lire(con, """SELECT m.nom AS minerai, e.annee AS annee_export, e.valeur_usd AS export_valeur_usd,
                        e.volume_kg / 1000.0 AS export_volume_t, e.prix_implicite_usd_t
                        FROM exportations_rdc e JOIN minerais m USING(id_minerai)
                        WHERE e.annee = (SELECT MAX(annee) FROM exportations_rdc x WHERE x.id_minerai = e.id_minerai)""")
    kpi = kpi.merge(expo, on="minerai", how="left")
    kpi["ecart_prix_implicite_pct"] = (kpi["prix_implicite_usd_t"] / kpi["cours_actuel_usd_t"] - 1) * 100
    return kpi


# ---------------------------------------------------------------- KPI 4 : potentiel minier
def repartir_valeur(con, kpi):
    """
    Aucune hypothèse inventée : on répartit la valeur brute NATIONALE de chaque minerai (KPI 3 = production USGS x cours)
    entre les sites IPIS, au prorata de leurs travailleurs (un site à 2 minerais partage ses travailleurs en 2).
        valeur d'un site pour un minerai = valeur brute du minerai x travailleurs du site / travailleurs IPIS du minerai
    Potentiel d'une case province x minerai = somme des valeurs de ses sites ; potentiel_index (0-100) = rang percentile.
    LIMITE à citer : IPIS ne couvre que l'est de la RDC, donc la répartition attribue toute la valeur nationale aux sites de l'est.
    Retourne (potentiel par case, valeur par site).
    """
    cols_pot = ["minerai", "province", "potentiel_t_an", "potentiel_usd_an", "potentiel_index"]
    cols_sites = ["id_site", "nom", "province", "minerai", "nb_travailleurs", "valeur_estimee_usd", "rang_valeur"]
    s = lire(con, """SELECT s.id_site, s.nom, p.nom AS province, m.nom AS minerai, s.nb_travailleurs
                     FROM sites_miniers s JOIN provinces p ON p.id_province = s.id_province
                     JOIN site_minerai sm ON sm.id_site = s.id_site JOIN minerais m ON m.id_minerai = sm.id_minerai""")
    if s.empty:
        return pd.DataFrame(columns=cols_pot), pd.DataFrame(columns=cols_sites)
    s["part_trav"] = s["nb_travailleurs"] / s.groupby("id_site")["minerai"].transform("count")
    s["part_du_minerai"] = s["part_trav"] / s.groupby("minerai")["part_trav"].transform("sum")
    k = kpi.set_index("minerai")
    s["valeur_usd"] = s["part_du_minerai"] * s["minerai"].map(k["valeur_brute_production_usd"])
    s["tonnes"] = s["part_du_minerai"] * s["minerai"].map(k["production_rdc_t"])
    somme = lambda x: x.sum(min_count=1)                      # tout vide -> reste vide (et non 0)
    g = s.groupby(["minerai", "province"], as_index=False).agg(
        potentiel_t_an=("tonnes", somme), potentiel_usd_an=("valeur_usd", somme))
    g["potentiel_index"] = g["potentiel_usd_an"].rank(pct=True) * 100
    sites = s[s["valeur_usd"].notna()].groupby(["id_site", "nom", "province"], as_index=False).agg(
        valeur_estimee_usd=("valeur_usd", "sum"), nb_travailleurs=("nb_travailleurs", "first"),
        minerai=("minerai", lambda x: ", ".join(sorted(set(x)))))
    sites = sites.sort_values("valeur_estimee_usd", ascending=False)
    sites["rang_valeur"] = range(1, len(sites) + 1)
    return g[cols_pot], sites[cols_sites]


# ---------------------------------------------------------------- Matrice
def construire_matrice(kpi, densite, potentiel):
    """densite : minerai, province, nb_sites. Une ligne par minerai x province (7 x 7)."""
    k = kpi.set_index("minerai")
    total_prov = densite.groupby("province")["nb_sites"].sum()
    lignes = []
    for prov in C.PROVINCES:
        for m in C.MINERAIS_CIBLES:
            n = densite[(densite.minerai == m) & (densite.province == prov)]["nb_sites"]
            nb = int(n.iloc[0]) if len(n) else 0
            couverte = prov in C.PROVINCES_COUVERTES_IPIS
            nb_regle = nb if couverte else None                  # hors zone IPIS : non mesuré
            present = (m in C.MINERAIS_PAR_PROVINCE[prov]) or nb > 0
            nan = lambda x: None if pd.isna(x) else float(x)
            if m in k.index:
                r = k.loc[m]
                v12, v5, vol = nan(r.var_12m_pct), nan(r.var_5ans_pct), nan(r.volatilite_pct)
            else:                                                 # aucun cours pour ce minerai
                v12 = v5 = vol = None
            decision, raison = classer(v12, v5, vol, nb_regle, present)
            pot = potentiel[(potentiel.minerai == m) & (potentiel.province == prov)]
            if not couverte:                                      # province hors zone IPIS : potentiel non mesuré
                p_t = p_usd = p_idx = None
            elif len(pot):
                p_t, p_usd, p_idx = (float(pot.iloc[0][c]) for c in ["potentiel_t_an", "potentiel_usd_an", "potentiel_index"])
            else:
                p_t = p_usd = p_idx = 0.0
            score = score_priorite(v12, vol, p_idx, nb_regle, present)   # KPI 5
            spec = nb / total_prov[prov] * 100 if couverte and total_prov.get(prov, 0) > 0 else None   # KPI 4
            lignes.append({"minerai": m, "province": prov, "var_12m_pct": v12,
                           "volatilite_pct": vol, "nb_sites": nb_regle, "specialisation_pct": spec,
                           "potentiel_t_an": p_t, "potentiel_usd_an": p_usd, "potentiel_index": p_idx,
                           "score_priorite": score, "decision": decision, "raison": raison})
    return pd.DataFrame(lignes)


# ---------------------------------------------------------------- Alertes
def alertes(kpi, matrice, ancienne):
    msgs = []
    for r in kpi.itertuples():
        if r.var_12m_pct is not None and abs(r.var_12m_pct) >= 15:
            msgs.append(f"COURS : {r.minerai} {r.var_12m_pct:+.1f}% sur 12 mois")
        if pd.notna(getattr(r, "ecart_spot_pct", None)) and abs(r.ecart_spot_pct) >= 10:
            msgs.append(f"SPOT : {r.minerai} {r.ecart_spot_pct:+.1f}% vs dernier cours mensuel")
        if r.volatilite_pct is not None and r.volatilite_pct > 50:
            msgs.append(f"VOLATILITÉ : {r.minerai} à {r.volatilite_pct:.0f}% annualisée")
    if ancienne is not None:
        fusion = matrice.merge(ancienne, on=["minerai", "province"])
        for r in fusion[fusion.decision != fusion.decision_avant].itertuples():
            msgs.append(f"CHANGEMENT : {r.minerai} x {r.province} : {r.decision_avant} -> {r.decision}")
    return msgs or ["Aucune alerte ce mois-ci."]


# ---------------------------------------------------------------- Requêtes pour verification rapide dans sqlite3
REQUETE_GROUP_BY = """
SELECT p.nom AS province, COUNT(*) AS nb_sites, SUM(s.nb_travailleurs) AS travailleurs
FROM sites_miniers s JOIN provinces p ON p.id_province = s.id_province
GROUP BY p.nom ORDER BY nb_sites DESC;
"""
REQUETE_JOIN = """
SELECT p.nom AS province, m.nom AS minerai, COUNT(*) AS nb_sites
FROM sites_miniers s
JOIN provinces p     ON p.id_province = s.id_province
JOIN site_minerai sm ON sm.id_site = s.id_site
JOIN minerais m      ON m.id_minerai = sm.id_minerai
GROUP BY p.nom, m.nom ORDER BY nb_sites DESC LIMIT 10;
"""


def main():
    print("=== ANALYSE ===")
    con = sqlite3.connect(C.DB)
    cours = lire(con, "SELECT m.nom, c.date_cours, c.cours_usd_t FROM cours_mensuels c JOIN minerais m USING(id_minerai)")
    if cours.empty:
        print("Aucun cours dans la base : renseigne les sources dans config.py puis relance python main.py.")
        con.close()
        return False
    kpi, indice = calculer_kpis(cours)
    densite = lire(con, """SELECT m.nom AS minerai, p.nom AS province, COUNT(*) AS nb_sites
                           FROM sites_miniers s JOIN provinces p ON p.id_province = s.id_province
                           JOIN site_minerai sm ON sm.id_site = s.id_site JOIN minerais m ON m.id_minerai = sm.id_minerai
                           GROUP BY m.nom, p.nom""")
    kpi = enrichir_kpis(con, kpi, densite)
    potentiel, valeurs = repartir_valeur(con, kpi)
    matrice = construire_matrice(kpi, densite, potentiel)
    try:   # décisions du lancement précédent (pour détecter les changements)
        ancienne = lire(con, "SELECT minerai, province, decision AS decision_avant FROM matrice_decision")
    except Exception:
        ancienne = None                       # premier lancement
    msgs = alertes(kpi, matrice, ancienne)

    kpi.to_sql("kpi_minerais", con, if_exists="replace", index=False)
    matrice.to_sql("matrice_decision", con, if_exists="replace", index=False)
    indice.to_sql("indice_base100", con, if_exists="replace", index=False)
    valeurs.to_sql("valeur_sites", con, if_exists="replace", index=False)

    pd.set_option("display.width", 160, "display.max_columns", 20)
    print("\n-- KPIs par minerai --")
    print("(KPI 1 cours actuel, KPI 2 variation 12 mois, KPI 3 valeur brute de la production ; le reste = indicateurs de soutien)")
    print(kpi[["minerai", "cours_actuel_usd_t", "var_12m_pct", "valeur_brute_production_usd", "volatilite_pct",
               "ecart_historique_pct", "ecart_spot_pct", "prix_implicite_usd_t"]].round(1).to_string(index=False))
    print("\n-- Matrice de décision (lignes = minerais, colonnes = provinces) --")
    grille = matrice.pivot(index="minerai", columns="province", values="decision").reindex(C.MINERAIS_CIBLES)[list(C.PROVINCES)]
    print(grille.to_string())
    print("\n-- KPI 5 : top 10 des cases province x minerai par score de priorité (/100) --")
    print(matrice.sort_values("score_priorite", ascending=False).head(10)[
        ["province", "minerai", "score_priorite", "potentiel_index", "decision"]].round(1).to_string(index=False))
    print("\n-- Top 5 sites par valeur estimée (valeur brute du minerai répartie au prorata des travailleurs IPIS) --")
    print(valeurs.head(5)[["id_site", "nom", "province", "minerai", "nb_travailleurs", "valeur_estimee_usd"]].round(0).to_string(index=False))
    print("\n-- Requête GROUP BY (sites par province) --")
    print(lire(con, REQUETE_GROUP_BY).to_string(index=False))
    print("\n-- Requête JOIN (province x minerai) --")
    print(lire(con, REQUETE_JOIN).to_string(index=False))
    print("\n-- Alertes --")
    for m in msgs:
        print(" *", m)
    (C.LIVRABLES / "alertes.txt").write_text(f"Alertes du {datetime.now():%d/%m/%Y}\n" + "\n".join(msgs), encoding="utf-8")
    matrice.to_csv(C.LIVRABLES / "matrice_decision.csv", index=False, encoding="utf-8")
    con.commit()
    con.close()
    return True


if __name__ == "__main__":
    main()
