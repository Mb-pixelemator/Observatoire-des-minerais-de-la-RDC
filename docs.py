"""
docs.py - Génère les livrables "papier" : schema.png (MCD), architecture_flux.png, fiche_cadrage.pdf.
Usage : python docs.py
"""
from datetime import date

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import config as C


# ----------------------------------------------------------------- schema.png (MCD / schéma relationnel)
TABLES = {
    "minerais": (7.0, 7.6, ["PK id_minerai", "nom (unique)", "symbole", "unite_cours", "source_cours"]),
    "cours_mensuels": (0.4, 7.6, ["PK,FK id_minerai", "PK date_cours", "cours_usd_t", "source"]),
    "prix_spot": (0.4, 3.6, ["PK,FK id_minerai", "PK date_releve", "prix_usd_t", "source"]),
    "production_rdc": (13.6, 7.6, ["PK,FK id_minerai", "PK annee", "production_rdc_t", "production_monde_t",
                                   "prix_moyen_usd_t", "source"]),
    "exportations_rdc": (13.6, 3.4, ["PK,FK id_minerai", "PK annee", "code_hs", "valeur_usd", "volume_kg",
                                     "prix_implicite_usd_t", "source"]),
    "site_minerai": (7.0, 4.1, ["PK,FK id_site", "PK,FK id_minerai", "rang"]),
    "sites_miniers": (7.0, -1.0, ["PK id_site (pcode)", "nom", "FK id_province", "date_visite", "nb_travailleurs",
                                  "acces_saison_seche / humide", "latitude, longitude", "source"]),
    "provinces": (13.6, -0.16, ["PK id_province", "nom (unique)", "latitude, longitude", "cible"]),
}
LARGEUR = 4.4


def boite(ax, nom, x, y, lignes):
    h = 1.0 + 0.42 * len(lignes)
    ax.add_patch(FancyBboxPatch((x, y), LARGEUR, h, boxstyle="round,pad=0.02", fc="#fdfdfd", ec="#1f3b5c", lw=1.6))
    ax.add_patch(FancyBboxPatch((x, y + h - 0.6), LARGEUR, 0.6, boxstyle="round,pad=0.02", fc="#1f3b5c", ec="#1f3b5c"))
    ax.text(x + LARGEUR / 2, y + h - 0.3, nom, ha="center", va="center", color="white", fontsize=11, weight="bold")
    for i, l in enumerate(lignes):
        ax.text(x + 0.15, y + h - 1.05 - 0.42 * i, l, fontsize=8.5, va="center",
                weight="bold" if l.startswith("PK") else "normal")
    return (x, y, LARGEUR, h)


def lien(ax, p1, p2, c1, c2):
    ax.annotate("", xy=p2, xytext=p1, arrowprops=dict(arrowstyle="-", color="#b5532a", lw=1.8))
    for (px, py), c in ((p1, c1), (p2, c2)):
        t = 0.12 if (px, py) == p1 else 0.88
        ax.text(p1[0] + (p2[0] - p1[0]) * t + 0.15, p1[1] + (p2[1] - p1[1]) * t + 0.15, c,
                color="#b5532a", fontsize=10, weight="bold")


def schema_png():
    fig, ax = plt.subplots(figsize=(16, 12.5))
    ax.set_xlim(0, 18.4); ax.set_ylim(-1.5, 13.2); ax.axis("off")
    b = {n: boite(ax, n, *v) for n, v in TABLES.items()}
    pt = lambda n, cote: {"g": (b[n][0], b[n][1] + b[n][3] / 2), "d": (b[n][0] + b[n][2], b[n][1] + b[n][3] / 2),
                          "h": (b[n][0] + b[n][2] / 2, b[n][1] + b[n][3]), "b": (b[n][0] + b[n][2] / 2, b[n][1])}[cote]
    mx, my, mw, mh = b["minerais"]
    lien(ax, pt("minerais", "g"), pt("cours_mensuels", "d"), "1", "N")
    lien(ax, pt("minerais", "d"), pt("production_rdc", "g"), "1", "N")
    lien(ax, (mx, my + 0.4), pt("prix_spot", "d"), "1", "N")
    lien(ax, (mx + mw, my + 0.4), pt("exportations_rdc", "g"), "1", "N")
    lien(ax, pt("minerais", "b"), pt("site_minerai", "h"), "1", "N")
    lien(ax, pt("site_minerai", "b"), pt("sites_miniers", "h"), "N", "1")
    lien(ax, pt("provinces", "g"), pt("sites_miniers", "d"), "1", "N")
    ax.text(9.2, 12.8, "MCD / schéma relationnel - observatoire.db (SQLite)", ha="center", fontsize=15, weight="bold", color="#1f3b5c")
    ax.text(9.2, 12.3, "PK = clé primaire, FK = clé étrangère.  1 -- N : un minerai a plusieurs cours, relevés spot, exportations ; "
            "site_minerai gère la relation N-N sites / minerais.", ha="center", fontsize=9)
    fig.savefig(C.LIVRABLES / "schema.png", dpi=130, bbox_inches="tight")
    plt.close(fig)


# ----------------------------------------------------------------- architecture_flux.png
def architecture_png():
    fig, ax = plt.subplots(figsize=(15, 5.6))
    ax.set_xlim(0, 15); ax.set_ylim(0, 5.6); ax.axis("off")
    etapes = [
        (0.2, "1. Déclencheur", "n8n : Schedule\nmensuel (nouveaux cours)", "#2e7d32", "NO-CODE"),
        (3.2, "2. Rafraîchir + calculer", "HTTP -> calcul.py\n/rafraichir puis /decision\n(règle métier)", "#1f3b5c", "PYTHON"),
        (6.2, "3. Transformer", "n8n : nœud IF\n(decision = Prioritaire)", "#2e7d32", "NO-CODE"),
        (9.2, "4. Stocker", "Google Sheets :\n1 ligne par décision", "#2e7d32", "NO-CODE"),
        (12.2, "5. Notifier", "E-mail / Slack :\nalerte au directeur", "#2e7d32", "NO-CODE"),
    ]
    for x, titre, texte, coul, tag in etapes:
        ax.add_patch(FancyBboxPatch((x, 2.2), 2.6, 2.3, boxstyle="round,pad=0.05", fc="white", ec=coul, lw=2.5))
        ax.text(x + 1.3, 4.15, titre, ha="center", weight="bold", fontsize=10, color=coul)
        ax.text(x + 1.3, 3.3, texte, ha="center", va="center", fontsize=9)
        ax.text(x + 1.3, 2.45, tag, ha="center", fontsize=9, weight="bold", color="white",
                bbox=dict(boxstyle="round", fc=coul, ec=coul))
    for i in range(4):
        ax.annotate("", xy=(etapes[i + 1][0], 3.35), xytext=(etapes[i][0] + 2.6, 3.35),
                    arrowprops=dict(arrowstyle="->", lw=2, color="#444"))
    ax.add_patch(FancyBboxPatch((3.2, 0.3), 2.6, 1.1, boxstyle="round,pad=0.05", fc="#eef3f8", ec="#1f3b5c", lw=2))
    ax.text(4.5, 0.85, "observatoire.db (SQLite)\nlue / écrite par Python", ha="center", va="center", fontsize=9)
    ax.annotate("", xy=(4.5, 1.4), xytext=(4.5, 2.2), arrowprops=dict(arrowstyle="<->", lw=1.8, color="#1f3b5c"))
    ax.add_patch(FancyBboxPatch((9.2, 0.3), 5.6, 1.1, boxstyle="round,pad=0.05", fc="#fff6e5", ec="#b5532a", lw=2))
    ax.text(12.0, 0.85, "Power BI / Looker Studio lit la base (ou le Sheet) - page 'Décision'", ha="center", va="center", fontsize=9)
    ax.text(7.5, 5.3, "Architecture du flux - Observatoire minerais RDC", ha="center", fontsize=14, weight="bold", color="#1f3b5c")
    fig.savefig(C.LIVRABLES / "architecture_flux.png", dpi=130, bbox_inches="tight")
    plt.close(fig)


# ----------------------------------------------------------------- fiche_cadrage.pdf (1 page)
def lire_telechargement():
    f = C.RAW / "telechargement.txt"
    if f.exists():
        return f.read_text(encoding="utf-8").replace("\n", " - ")
    return "Pink Sheet : pas encore téléchargé (cache absent) - À COMPLÉTER avec la date réelle."


def fiche_pdf():
    st = getSampleStyleSheet()
    n = ParagraphStyle("n", parent=st["Normal"], fontSize=8.6, leading=11)
    h = ParagraphStyle("h", parent=st["Heading3"], fontSize=10.5, spaceBefore=5, spaceAfter=2, textColor=colors.HexColor("#1f3b5c"))
    t = ParagraphStyle("t", parent=st["Title"], fontSize=15, spaceAfter=2)
    doc = SimpleDocTemplate(str(C.LIVRABLES / "fiche_cadrage.pdf"), pagesize=A4,
                            leftMargin=1.6 * cm, rightMargin=1.6 * cm, topMargin=1.3 * cm, bottomMargin=1.1 * cm)
    P = lambda x, s=n: Paragraph(x, s)
    kpi = [[P("<b>KPI</b>"), P("<b>Formule</b>"), P("<b>Source / table</b>")],
           [P("1. Cours actuel du minerai (USD/t)"), P("dernier cours mensuel converti en USD/t (or : USD/once x 32 150,7466) ; contrôlé par le cours spot"), P("Pink Sheet (cours_mensuels), MetalpriceAPI (prix_spot)")],
           [P("2. Variation du cours sur 12 mois (%)"), P("(cours_t / cours_t-12 - 1) x 100"), P("cours_mensuels")],
           [P("3. Valeur brute estimée de la production (USD)"), P("production RDC de la dernière année (t) x cours actuel (USD/t) ; recoupée avec la valeur exportée"), P("USGS (production_rdc), UN Comtrade (exportations_rdc)")],
           [P("4. Potentiel minier par province x minerai"), P("valeur brute nationale du minerai (KPI 3) répartie entre les sites IPIS au prorata des travailleurs (un site à 2 minerais partage ses travailleurs), sommée par province ; indice 0-100 = rang percentile"), P("IPIS (sites_miniers, site_minerai)")],
           [P("5. Score de priorité province x minerai (/100)"), P(f"tendance ({C.POIDS_SCORE['tendance']*100:.0f}) + potentiel ({C.POIDS_SCORE['potentiel']*100:.0f}) + faible volatilité ({C.POIDS_SCORE['risque']*100:.0f}) + densité de sites correcte ({C.POIDS_SCORE['densite']*100:.0f})"), P("calculé dans matrice_decision")]]
    tab = Table(kpi, colWidths=[3.8 * cm, 8.4 * cm, 5.6 * cm])
    tab.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dde6f0")),
                             ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    S = C.SEUILS
    el = [
        P("Fiche de cadrage - Observatoire des minerais de la RDC", t),
        P(f"Projet Kadea Mines - Data Analyst - {date.today():%d/%m/%Y}", n),
        P("1. Question décisionnelle", h),
        P("Quel minerai porte le plus de valeur aujourd'hui (cuivre, cobalt, étain, or, coltan, zinc, diamant) et, pour un nouveau site, "
          "quelle combinaison <b>province x minerai</b> prioriser (Lualaba, Haut-Katanga, Sud-Kivu, Nord-Kivu, Maniema, Tanganyika, Kasaï) ?"),
        P("2. Les 5 KPIs", h), tab,
        P("3. Source réelle", h),
        P("<b>World Bank Pink Sheet</b> (feuille « Monthly Prices », cours mensuels depuis 1960 : cuivre, étain, zinc, nickel, or), licence CC BY 4.0. "
          "Complétée par USGS (production RDC cobalt, tantale, diamant, étain), IPIS Open Data (sites artisanaux de l'est, ODC-BY 1.0), "
          "MetalpriceAPI (cours spot or, cuivre, étain, clé gratuite) et UN Comtrade (exportations RDC par code HS, clé gratuite). "
          f"<b>Téléchargement :</b> {lire_telechargement()}"),
        P("4. Source de repli hors-ligne (2 niveaux)", h),
        P("(1) source réelle en ligne ; (2) cache local <font face='Courier'>data/raw/</font> (dernier fichier téléchargé) ; "
          "aucune donnée n'est inventée : sans source ni cache, la table reste vide et le script le signale. "
          "Réponse à « Et si la source ne répond pas ? » : l'observatoire continue de tourner avec le dernier fichier en cache, et la date du dernier téléchargement est tracée."),
        P("5. Règle métier (matrice de décision)", h),
        P(f"<b>Non prioritaire</b> : minerai absent de la province, ou cours en baisse (variation 12 mois &lt;= {S['baisse_12m']:.0f} %). "
          f"<b>Prioritaire</b> : variation 12 mois &gt;= {S['hausse_12m']:.0f} %, tendance 5 ans positive, volatilité &lt;= {S['vol_max']:.0f} %, "
          f"et {S['sites_min']} à {S['sites_max']} sites existants (zone prouvée mais non saturée). <b>À étudier</b> : tous les autres cas (la raison est affichée). Volatilité, tendance 5 ans, écart spot et prix implicite Comtrade sont des indicateurs de soutien de la règle."),
        P("6. Base de données et limites", h),
        P("SQLite, 8 tables : minerais, cours_mensuels, prix_spot, provinces, sites_miniers, site_minerai, production_rdc, exportations_rdc (voir schema.png). Chargement idempotent (upsert), rejeu prouvé par COUNT. "
          "<b>Limites :</b> le Pink Sheet ne contient ni cobalt, ni coltan, ni diamant (leurs cours viennent d'un fichier fourni à part, sinon pas de KPI) ; IPIS ne couvre que l'est de la RDC (densité "
          "« non mesurée » au Katanga et au Kasaï) ; les prix implicites Comtrade portent sur des minerais ou concentrés (codes HS), donc ne sont pas comparables au cours du métal raffiné ; la valeur d'un site est une répartition de la valeur nationale au prorata des travailleurs IPIS (IPIS ne couvre que l'est) ; le contexte minerai x province "
          "est simplifié et à valider (Code minier 2018, Gécamines et partenaires)."),
    ]
    doc.build(el)


def main():
    schema_png(); architecture_png(); fiche_pdf()
    print("Livrables générés : schema.png, architecture_flux.png, fiche_cadrage.pdf")


if __name__ == "__main__":
    main()
