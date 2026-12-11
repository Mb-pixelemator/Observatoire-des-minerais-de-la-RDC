"""
regle_metier.py - Score de priorité (/100) et matrice de décision minerai x province.
Sorties : "Prioritaire" / "À étudier" / "Non prioritaire" + la raison (pour l'expliquer au directeur).
"""
import config as C
from config import SEUILS, POIDS_SCORE


def limiter(x, bas=0.0, haut=100.0):
    return max(bas, min(haut, x))


# ---------------------------------------------------------------- KPI 5 : score de priorité /100
def score_priorite(var_12m, volatilite, potentiel_index, nb_sites, minerai_present):
    """
    4 ingrédients de 0 à 100, pondérés par config.POIDS_SCORE :
      tendance  : variation 12 mois (-20 % -> 0 point, +20 % -> 100)
      potentiel : potentiel_index (0-100) calculé dans analyse.py
      risque    : 100 - volatilité/60 x 100
      densité   : 100 si nb de sites entre sites_min et sites_max, moins si vide ou saturé
    Minerai absent -> 0. Cours manquant (variation ou volatilité inconnue) -> None : pas de score sans donnée.
    Potentiel inconnu -> 50 (neutre).
    """
    if not minerai_present:
        return 0.0
    if var_12m is None or volatilite is None:
        return None
    tendance = limiter((var_12m - C.TENDANCE_MIN) / (C.TENDANCE_MAX - C.TENDANCE_MIN) * 100)
    risque = limiter(100 - volatilite / C.VOL_MAX_SCORE * 100)
    potentiel = 50.0 if potentiel_index is None else limiter(potentiel_index)
    if nb_sites is None:
        densite = 50.0
    elif nb_sites < SEUILS["sites_min"]:
        densite = 20.0
    elif nb_sites <= SEUILS["sites_max"]:
        densite = 100.0
    else:
        densite = 40.0
    score = (POIDS_SCORE["tendance"] * tendance + POIDS_SCORE["potentiel"] * potentiel
             + POIDS_SCORE["risque"] * risque + POIDS_SCORE["densite"] * densite)
    return round(score, 1)


# ---------------------------------------------------------------- Matrice de décision (if / elif)
def classer(var_12m, var_5ans, volatilite, nb_sites, minerai_present):
    """Retourne (décision, raison)."""
    # 1) Pas de minerai dans la province -> inutile d'aller plus loin
    if not minerai_present:
        return "Non prioritaire", "minerai non présent dans la province"
    # 2) Pas assez de données -> on ne tranche pas
    if var_12m is None or volatilite is None:
        return "À étudier", "données insuffisantes"
    # 3) Cours en baisse -> on évite
    if var_12m <= SEUILS["baisse_12m"]:
        return "Non prioritaire", f"cours en baisse ({var_12m:.1f}% sur 12 mois)"
    # 4) Les conditions du feu vert
    tendance_ok = var_12m >= SEUILS["hausse_12m"] and (var_5ans is None or var_5ans > 0)
    vol_ok = volatilite <= SEUILS["vol_max"]
    densite_ok = nb_sites is None or SEUILS["sites_min"] <= nb_sites <= SEUILS["sites_max"]
    if tendance_ok and vol_ok and densite_ok:
        return "Prioritaire", "tendance haussière, volatilité maîtrisée, densité de sites correcte"
    # 5) Sinon : à étudier, en disant ce qui bloque
    raisons = []
    if not tendance_ok:
        raisons.append("tendance pas assez haussière")
    if not vol_ok:
        raisons.append(f"volatilité élevée ({volatilite:.0f}%)")
    if not densite_ok:
        raisons.append("zone non prouvée (0 site)" if nb_sites < SEUILS["sites_min"] else "zone saturée")
    return "À étudier", " ; ".join(raisons)


def tester():
    """3 cas limites demandés par le brief + des tests de plus. Les bornes viennent de config.SEUILS :
    si tu changes un seuil dans config.py, les tests suivent."""
    # Cas 1 : exactement sur les seuils hauts (hausse, volatilité, sites_max) -> Prioritaire (bornes incluses)
    assert classer(SEUILS["hausse_12m"], 10, SEUILS["vol_max"], SEUILS["sites_max"], True)[0] == "Prioritaire"
    # Cas 2 : exactement sur le seuil de baisse -> Non prioritaire
    assert classer(SEUILS["baisse_12m"], 10, 20, 10, True)[0] == "Non prioritaire"
    # Cas 3 : données manquantes -> À étudier (jamais de plantage)
    assert classer(None, None, None, None, True)[0] == "À étudier"
    # Bonus : zone saturée (sites_max + 1) et zone vide (0 site) -> À étudier
    assert classer(10, 10, 20, SEUILS["sites_max"] + 1, True)[0] == "À étudier"
    assert classer(10, 10, 20, SEUILS["sites_min"] - 1, True)[0] == "À étudier"
    # Bonus : le score reste dans 0-100 ; minerai absent = 0 ; pas de cours = pas de score
    assert 0 <= score_priorite(500, -50, 100, 10, True) <= 100
    assert score_priorite(10, 20, 80, 10, False) == 0
    assert score_priorite(None, None, 80, 10, True) is None
    print("regle_metier.py : 8 tests réussis")


if __name__ == "__main__":
    tester()
