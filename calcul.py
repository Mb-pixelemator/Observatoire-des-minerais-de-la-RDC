import csv
import json
import sqlite3
import sys # Donne accès à certaines fonctionnalités liées à l'interpréteur Python.
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer # Ces deux éléments permettent de créer un petit serveur web en Python.
from urllib.parse import parse_qs, urlparse # Ces fonctions permettent d'analyser une URL

import config as C
from regle_metier import classer


def decision(minerai, province):
    """Retourne un dict JSON-izable. Ne plante jamais : en cas d'entrée invalide, statut = erreur."""
    m, p = C.nom_canonique_minerai(minerai), C.nom_canonique_province(province)
    if m not in C.MINERAIS_CIBLES or p is None:
        return {"statut": "erreur", "message": f"entrée inconnue : {minerai} / {province}"}
    con = sqlite3.connect(C.DB)
    try:
        ligne = con.execute("""SELECT var_12m_pct, volatilite_pct, nb_sites, decision, raison, score_priorite, potentiel_index
                               FROM matrice_decision WHERE minerai=? AND province=?""", (m, p)).fetchone()
        cours = con.execute("SELECT cours_actuel_usd_t, date_ref FROM kpi_minerais WHERE minerai=?", (m,)).fetchone()
    except sqlite3.Error:
        return {"statut": "erreur", "message": "base vide : lance d'abord python main.py"}
    finally:
        con.close()
    if ligne is None or cours is None:
        return {"statut": "erreur", "message": f"pas de donnée pour {m} / {p} : base vide ou cours manquant"}
    var12, vol, nb, dec, raison, score, pot = ligne
    arrondi = lambda x, n=1: None if x is None else round(x, n)
    return {"statut": "ok", "date": datetime.now().strftime("%Y-%m-%d %H:%M"), "minerai": m, "province": p,
            "decision": dec, "raison": raison, "score_priorite": score, "potentiel_index": None if pot is None else round(pot, 1), "var_12m_pct": arrondi(var12), "volatilite_pct": arrondi(vol),
            "nb_sites": nb, "cours_usd_t": round(cours[0], 2), "date_cours": cours[1]}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/decision":
            sortie = decision(q.get("minerai", ""), q.get("province", ""))
            sortie.setdefault("date", datetime.now().strftime("%Y-%m-%d %H:%M"))
            sortie.setdefault("minerai", q.get("minerai", ""))
            sortie.setdefault("province", q.get("province", ""))
        elif url.path == "/rafraichir":
            import etl, analyse
            etl.main()
            pret = analyse.main()
            sortie = {"statut": "ok" if pret else "erreur",
                      "message": "base et matrice mises à jour" if pret else "aucune donnée : renseigne les sources dans config.py"}
        else:
            sortie = {"statut": "erreur", "message": "route inconnue"}
        corps = json.dumps(sortie, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(corps)


def simuler():
    """5 entrées de test (dont 1 invalide) -> journal_execution.csv (date, entrée, résultat, statut)."""
    entrees = [("cuivre", "Lualaba"), ("cobalt", "Haut-Katanga"), ("or", "Sud-Kivu"),
               ("coltan", "Nord-Kivu"), ("rubis", "Maniema")]
    chemin = C.LIVRABLES / "journal_execution.csv"
    nouveau = not chemin.exists()
    with open(chemin, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if nouveau:
            w.writerow(["date", "entree", "resultat", "statut"])
        for m, p in entrees:
            r = decision(m, p)
            w.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), f"{m} x {p}",
                        r.get("decision", r.get("message")), r["statut"]])
            print(m, p, "->", r.get("decision", r.get("message")))
    print("Journal :", chemin)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["serveur"]:
        print("API sur http://localhost:8000/decision?minerai=cuivre&province=Lualaba  (Ctrl+C pour arrêter)")
        HTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
    elif args[:1] == ["simuler"]:
        simuler()
    elif len(args) == 2:
        print(json.dumps(decision(*args), ensure_ascii=False, indent=2))
    else:
        print(__doc__)
