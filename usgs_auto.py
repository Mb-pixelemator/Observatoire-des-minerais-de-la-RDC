"""
usgs_auto.py - Remplit data/raw/usgs_production.csv à partir des PDF USGS (Mineral Commodity Summaries).
Pour chaque édition (config.USGS_EDITIONS) et chaque minerai : télécharge le PDF, cherche "World Mine Production",
lit les lignes "Congo (Kinshasa)" et "World total", convertit en tonnes.
Chaque édition donne 2 années ; si une année est dans plusieurs éditions, la plus récente (valeur révisée) gagne.
Lancer seul : python usgs_auto.py
Si un PDF est introuvable ou illisible : le couple minerai/édition est sauté.
"""
import io
import re

import pandas as pd
import requests
from pypdf import PdfReader

import config as C

# (texte cherché dans l'unité du PDF, facteur de conversion vers les tonnes) - l'ordre compte
# 1 carat = 0,2 g = 0,0000002 t
FACTEURS = [("million carats", 0.2), ("thousand carats", 0.0002), ("carats", 0.0000002),
            ("million metric tons", 1e6), ("thousand metric tons", 1e3), ("kilograms", 0.001),
            ("metric tons", 1.0)]
COLONNES = ["minerai", "annee", "production_rdc_t", "production_monde_t", "prix_moyen_usd_t", "origine", "edition"]


ECHECS = []                                       # PDF introuvables ou illisibles (résumé affiché à la fin)


def dire(msg):
    print(f"[USGS auto] {msg}")


def echec(msg):
    ECHECS.append(msg)


def lire_pdf(minerai, chapitre, edition):
    """Texte du PDF. Édition la plus récente : toujours retéléchargée ; éditions anciennes : cache si présent."""
    cache = C.RAW / f"usgs_{chapitre}_{edition}.pdf"
    recent = edition == max(C.USGS_EDITIONS)
    if recent or not cache.exists():
        try:
            rep = requests.get(C.URL_USGS_PDF.format(annee=edition, chapitre=chapitre), headers=C.HEADERS, timeout=60)
            rep.raise_for_status()
            cache.write_bytes(rep.content)
        except Exception as ex:
            if not cache.exists():
                echec(f"{minerai} {edition} : PDF introuvable ({type(ex).__name__})")
                return None
    try:
        return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(cache.read_bytes())).pages)
    except Exception as ex:
        echec(f"{minerai} {edition} : PDF illisible ({type(ex).__name__})")
        return None


def facteur_unite(texte):
    """Cherche 'Data in ... unless otherwise noted' et retourne le facteur vers les tonnes (None si inconnu)."""
    m = re.search(r"Data in (.*?) unless otherwise noted", re.sub(r"\s+", " ", texte), re.I)
    if not m:
        return None, None
    phrase = m.group(1).lower()
    for mot, f in FACTEURS:
        if mot in phrase:
            return f, phrase
    return None, phrase


def nombres_apres(libelle, bloc):
    """Nombres écrits après un libellé de ligne. Retire un éventuel numéro de note collé au libellé."""
    m = re.search(libelle + r"(\d{0,2})([^\n]*)", bloc)
    if not m:
        return None
    jetons = re.findall(r"\d[\d,]*", m.group(2))
    if m.group(1) == "" and len(jetons) >= 4:        # note séparée par un espace : 1er nombre en trop
        jetons = jetons[1:]
    return [int(j.replace(",", "")) for j in jetons]


def extraire(minerai, edition, texte):
    """Retourne la liste de lignes (dicts) ou None."""
    facteur, phrase = facteur_unite(texte)
    if facteur is None:
        echec(f"{minerai} {edition} : unité non reconnue ({phrase})")
        return None
    i = texte.lower().find("world mine production")
    if i < 0:
        echec(f"{minerai} {edition} : tableau 'World Mine Production' introuvable")
        return None
    bloc = re.sub(r"[ \t]+", " ", texte[i:])
    ent = re.search(r"\b(20\d\d) ?e? (20\d\d) ?e?", bloc)
    rdc = nombres_apres(r"Congo \(Kinshasa\)", bloc)
    monde = nombres_apres(r"World total[^\d\n]*?", bloc)
    if not ent or not rdc or len(rdc) < 2:
        echec(f"{minerai} {edition} : ligne Congo (Kinshasa) introuvable (ou pas de production)")
        return None
    lignes = []
    for k, annee in enumerate([int(ent.group(1)), int(ent.group(2))]):
        lignes.append({"minerai": minerai, "annee": annee, "production_rdc_t": rdc[k] * facteur,
                       "production_monde_t": monde[k] * facteur if monde and len(monde) > k else None,
                       "prix_moyen_usd_t": None, "origine": "auto", "edition": edition})
    return lignes


def mettre_a_jour():
    """Ajoute/rafraîchit les lignes 'auto' dans usgs_production.csv ; tes lignes manuelles gardent la priorité."""
    ECHECS.clear()
    retenu = {}                                          # (minerai, année) -> ligne ; éditions lues de la plus ancienne à la plus récente
    for edition in sorted(C.USGS_EDITIONS):
        for minerai, chapitre in C.CHAPITRES_USGS.items():
            texte = lire_pdf(minerai, chapitre, edition)
            for ligne in (extraire(minerai, edition, texte) if texte else None) or []:
                retenu[(minerai, ligne["annee"])] = ligne      # la plus récente écrase
    if ECHECS:
        dire(f"{len(ECHECS)} couples minerai/édition non lus, par exemple : " + " | ".join(ECHECS[:3]))
    if not retenu:
        dire("rien d'extrait automatiquement")
        return 0
    # Récapitulatif à VÉRIFIER contre les PDF
    dire("--- Valeurs retenues (à comparer avec les PDF) ---")
    for (minerai, annee), l in sorted(retenu.items()):
        monde = l["production_monde_t"]
        alerte = "  <-- RDC > monde : VÉRIFIE l'unité dans le PDF" if monde is not None and l["production_rdc_t"] > monde else ""
        dire(f"{minerai:8} {annee} (édition {l['edition']}) : RDC = {l['production_rdc_t']:>14,.1f} t | monde = "
             f"{'?' if monde is None else format(monde, ',.0f')} t{alerte}")
    fichier = C.FICHIER_USGS_LOCAL
    manuel = pd.DataFrame(columns=COLONNES)
    if fichier.exists():
        anc = pd.read_csv(fichier)
        for col in ("origine", "edition"):
            if col not in anc.columns:
                anc[col] = None
        anc["minerai"] = anc["minerai"].map(C.nom_canonique_minerai)
        manuel = anc[anc["origine"] != "auto"].dropna(subset=["minerai", "annee", "production_rdc_t"])
    cles = set(zip(manuel["minerai"], manuel["annee"]))
    nouv = pd.DataFrame([l for k, l in retenu.items() if k not in cles], columns=COLONNES)
    pd.concat([manuel, nouv], ignore_index=True)[COLONNES].to_csv(fichier, index=False, encoding="utf-8")
    dire(f"{len(nouv)} lignes automatiques écrites dans {fichier.name} ({len(manuel)} lignes manuelles conservées)")
    return len(nouv)


if __name__ == "__main__":
    mettre_a_jour()
