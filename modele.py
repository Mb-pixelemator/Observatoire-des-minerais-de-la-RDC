"""
modele.py (BONUS) - Prévision du cours à 3 mois : régression vs moyenne mobile vs "rien ne change".
Usage : python modele.py [cuivre|cobalt]
"""
import sqlite3
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

import config as C

H = 3  # horizon en mois


def main(minerai="cuivre"):
    con = sqlite3.connect(C.DB)
    s = pd.read_sql("""SELECT c.date_cours, c.cours_usd_t FROM cours_mensuels c JOIN minerais m USING(id_minerai)
                       WHERE m.nom = ? ORDER BY c.date_cours""", con, params=(minerai,),
                    index_col="date_cours")["cours_usd_t"]
    con.close()
    if len(s) < 48:
        print(f"Modèle {minerai} : pas assez de cours en base ({len(s)} mois ; 48 minimum). Lance d'abord python main.py avec tes sources.")
        return
    df = pd.DataFrame({"prix": s})
    for k in (1, 3, 6, 12):
        df[f"ret{k}"] = s.pct_change(k)                          # variations passées
    df["ecart_ma6"] = s / s.rolling(6).mean() - 1                # écart à la moyenne mobile 6 mois
    df["vol6"] = s.pct_change().rolling(6).std()
    df["cible"] = s.shift(-H)                                    # prix dans 3 mois
    df["ma3"] = s.rolling(3).mean()                              # prévision "moyenne mobile 3 mois"
    df = df.dropna()
    X = df[["ret1", "ret3", "ret6", "ret12", "ecart_ma6", "vol6"]]
    y = df["cible"] / df["prix"] - 1                             # on prédit le rendement à 3 mois
    # Découpage CHRONOLOGIQUE (jamais aléatoire sur une série temporelle) + trou de 3 mois anti-fuite
    coupe = int(len(df) * 0.8)
    Xa, ya = X.iloc[:coupe - H], y.iloc[:coupe - H]
    Xt, yt, test = X.iloc[coupe:], y.iloc[coupe:], df.iloc[coupe:]
    modele = make_pipeline(StandardScaler(), Ridge(alpha=1.0)).fit(Xa, ya)
    prev_reg = test["prix"] * (1 + modele.predict(Xt))
    prev_ma = test["ma3"]
    prev_naif = test["prix"]
    reel = test["cible"]
    mae = lambda p: float(np.mean(np.abs(p - reel)))
    mape = lambda p: float(np.mean(np.abs(p - reel) / reel) * 100)
    sens = lambda p: float(np.mean(np.sign(p - test["prix"]) == np.sign(reel - test["prix"])) * 100)
    # la règle métier ne prédit qu un SENS : hausse si variation 12 mois >= 5 %
    sens_regle = float(np.mean((test["ret12"] >= 0.05) == (reel > test["prix"])) * 100)
    print(f"\n=== Prévision {minerai} à {H} mois (test = {len(test)} mois) ===")
    print(f"{'modèle':<22}{'MAE (USD/t)':>14}{'MAPE %':>10}{'bon sens %':>12}")
    print(f"{'Régression Ridge':<22}{mae(prev_reg):>14,.0f}{mape(prev_reg):>10.1f}{sens(prev_reg):>12.0f}")
    print(f"{'Moyenne mobile 3m':<22}{mae(prev_ma):>14,.0f}{mape(prev_ma):>10.1f}{sens(prev_ma):>12.0f}")
    print(f"{'Naïf (rien ne change)':<22}{mae(prev_naif):>14,.0f}{mape(prev_naif):>10.1f}{'-':>12}")
    print(f"{'Règle métier (sens)':<22}{'-':>14}{'-':>10}{sens_regle:>12.0f}")
    plt.figure(figsize=(9, 4))
    plt.plot(reel.index, reel.values, label="réel (prix à +3 mois)", lw=2)
    plt.plot(prev_reg.index, prev_reg.values, "--", label="régression")
    plt.plot(prev_ma.index, prev_ma.values, ":", label="moyenne mobile 3m")
    plt.title(f"Prévision {minerai} à 3 mois (jeu de test)"); plt.legend(); plt.tight_layout()
    sortie = C.LIVRABLES / f"prevision_{minerai}.png"
    plt.savefig(sortie, dpi=130)
    print("Graphique :", sortie)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "cuivre")
