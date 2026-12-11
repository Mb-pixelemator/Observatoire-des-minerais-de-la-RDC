"""
main.py - me servira pour lancer le projet de A à Z : tests + ETL + analyse + documents (fiche, MCD, architecture)
   python main.py            -> tests + ETL + analyse + documents (fiche, MCD, architecture)
   python main.py --bonus    -> ajoute la prévision Scikit-learn (cuivre et cobalt)
"""
import sys

import analyse
import calcul
import docs
import etl
import regle_metier

if __name__ == "__main__":
    regle_metier.tester()
    etl.main()
    pret = analyse.main()
    docs.main()
    if pret:
        calcul.simuler()
        if "--bonus" in sys.argv:
            import modele
            modele.main("cuivre")
            modele.main("cobalt")
    print("\nTerminé. Livrables dans le dossier livrables/ ; base : observatoire.db")
