"""
Controleur critique (brique H3, 100% deterministe) — verifie un rapport AVANT publication.

Philosophie : on ne fait CONFIANCE a personne, pas meme au calculateur.
Pour chaque nombre du rapport, on RECALCULE independemment depuis les inputs
et on compare. Tout ecart -> signale. Un seul ecart -> refus de valider.

Verifie : coherence interne du calcul (V1-V4), concordance avec le releve
de marche (V5 prix, V6 ROE, V7 BVPS) -> un seul ecart = REFUSE.
Puis CROISEMENT DES SOURCES (non bloquant) : le ROE et le BVPS de yfinance
sont confrontes aux comptes reglementaires XBRL du graphe (data/graphe.db).
Une verification doit etre independante des donnees que le calcul a vues.
"""
import os
import re
import json
import sys
import sqlite3
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'ontologie'))
import datetime

TOLERANCE = 0.01   # 1% : couvre les arrondis a 4 decimales, attrape les vraies erreurs
SEUIL_ROE_PTS = 0.5      # croisement : ecart de ROE toléré (points de %)
SEUIL_BVPS_PCT = 2.0     # croisement : ecart de BVPS toléré (%)
AGE_MAX_JOURS = 550      # comptes plus vieux : croisement non verifiable


def charger(chemin):
    """Lit un fichier JSON. Leve une erreur explicite s'il est absent."""
    with open(chemin, "r", encoding="utf-8") as f:
        return json.load(f)


def presque_egal(a, b, tolerance=TOLERANCE):
    """
    Compare deux nombres avec tolerance relative.
    Ex : presque_egal(13.19, 13.191, 0.01) -> True (arrondi)
         presque_egal(13.19, 13.91, 0.01) -> False (vraie erreur)
    Gere le cas b == 0 (on compare alors en valeur absolue).
    """
    if a is None or b is None:
        return False
    if b == 0:
        return abs(a - b) < 1e-9
    return abs(a - b) / abs(b) <= tolerance


def controler(ticker):
    BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    analyse = charger(os.path.join(BASE, "data", f"{ticker.replace('.', '_')}_analyse.json"))
    sources = charger(os.path.join(BASE, "data", f"{ticker.replace('.', '_')}.json"))

    # ---- on repart DES INPUTS, pas du rapport
    bvps = analyse["bvps"]
    roe = analyse["roe"]
    rf, beta, erp, g = analyse["rf"], analyse["beta"], analyse["erp"], analyse["g"]

    # prix tel qu'il est dans la SOURCE (yfinance)
    prix_source = next((c["valeur"] for c in sources.get("marche", [])
                        if c["metrique"] == "prix"), None)

    checks = []

    # V1 : coherence du cout des fonds propres
    coe_recalcule = rf + beta * erp
    checks.append(("V1 CoE = rf + beta*erp",
                   presque_egal(analyse["cout_des_fonds_propres"], coe_recalcule),
                   f"rapport={analyse['cout_des_fonds_propres']} recalcule={coe_recalcule}"))

    # V2 : coherence du spread
    spread_recalcule = roe - coe_recalcule
    checks.append(("V2 spread = ROE - CoE",
                   presque_egal(analyse["spread_excedent"], spread_recalcule),
                   f"rapport={analyse['spread_excedent']} recalcule={spread_recalcule}"))

    # V3 : le calcul central — la ou une erreur de code ferait le plus mal
    pb_recalcule = 1 + spread_recalcule / (coe_recalcule - g)
    checks.append(("V3 P/B juste = 1 + spread/(CoE-g)",
                   presque_egal(analyse["pb_juste"], pb_recalcule),
                   f"rapport={analyse['pb_juste']} recalcule={round(pb_recalcule, 4)}"))

    # V4 : la valeur par action
    valeur_recalculee = bvps * pb_recalcule
    checks.append(("V4 valeur = BVPS x P/B juste",
                   presque_egal(analyse["valeur_par_action"], valeur_recalculee),
                   f"rapport={analyse['valeur_par_action']} recalcule={round(valeur_recalculee, 2)}"))

    # V5 : le prix cite correspond-il a la source ? (le "mal recopie")
    if "prix_marche" in analyse:
        checks.append(("V5 prix marché = source",
                       presque_egal(analyse["prix_marche"], prix_source),
                       f"rapport={analyse['prix_marche']} source={prix_source}"))

    # V6 / V7 : le ROE et le BVPS du calcul sont-ils ceux du releve ?
    # (attrape une analyse faite sur un ancien releve ou des donnees melangees)
    fond = {c["metrique"]: c["valeur"] for c in sources.get("fondamentaux", [])}
    checks.append(("V6 ROE = source",
                   presque_egal(roe, fond.get("ROE")),
                   f"rapport={roe} source={fond.get('ROE')}"))
    checks.append(("V7 BVPS = source",
                   presque_egal(bvps, fond.get("valeur_comptable_par_action")),
                   f"rapport={bvps} source={fond.get('valeur_comptable_par_action')}"))

    # ---- le verdict
    ecarts = [c for c in checks if not c[1]]
    rapport = {
        "ticker": ticker,
        "controles_effectues": len(checks),
        "ecarts_detectes": len(ecarts),
        "details": [
            {"controle": nom, "statut": "OK" if ok else "ECART", "detail": detail}
            for nom, ok, detail in checks
        ],
        "verdict": "VALIDÉ" if not ecarts else "REFUSÉ",
        # non bloquant : deux sources, deux definitions -> a expliquer par l'analyste
        "croisement_sources": croiser_avec_xbrl(
            ticker, roe, bvps, sources, coe_recalcule, g),
        # non bloquant : les règles de données de l'ontologie (étape 4)
        "regles_ontologie": appliquer_regles(ticker, sources),
    }
    return rapport


# --------------------------------------------------------------------------
# CROISEMENT DES SOURCES : yfinance  <->  comptes reglementaires XBRL (SEC)
# --------------------------------------------------------------------------
def _fait(con, ticker, metrique, periode):
    """(valeur, [documents]) d'un fait du graphe, ou None s'il n'existe pas."""
    row = con.execute("SELECT id, props FROM nodes WHERE type='fait' AND nom=?",
                      (f"{ticker}|{metrique}|{periode}",)).fetchone()
    if row is None:
        return None
    docs = [json.loads(p or "{}").get("source", nom) for nom, p in con.execute(
        "SELECT d.nom, d.props FROM edges e JOIN nodes d ON d.id = e.dst "
        "WHERE e.src = ? AND e.type = 'PROVIENT_DE'", (row[0],))]
    return json.loads(row[1])["valeur"], docs


def _depot_annuel(sources_docs):
    """Parmi les sources d'un fait, le rapport annuel (20-F) le plus recent :
    'SEC-EDGAR:SAN.MC/ifrs-full:Equity/20-F/0000891478-26-000030/depose-le-2026-02-27'."""
    trouves = []
    for s in sources_docs:
        m = re.search(r"/(20-F|10-K)/([0-9-]+)/depose-le-(\d{4}-\d{2}-\d{2})", s)
        if m:
            trouves.append({"formulaire": m.group(1), "accession": m.group(2),
                            "depose_le": m.group(3)})
    return max(trouves, key=lambda d: d["depose_le"]) if trouves else None


def appliquer_regles(ticker, sources):
    """Règles 4 à 6 sur les données de ce run. Les trois composantes des fonds
    propres viennent du graphe, au dernier 31 décembre disponible."""
    import regles
    BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    con = sqlite3.connect(os.path.join(BASE, "data", "graphe.db"))
    try:
        for a in range(datetime.date.today().year, datetime.date.today().year - 4, -1):
            composantes = [_fait(con, ticker, m, f"au {a}-12-31") for m in
                           ("fonds_propres", "fonds_propres_part_groupe", "interets_minoritaires")]
            if composantes[0]:
                break
    finally:
        con.close()
    valeurs = tuple(c[0] if c else None for c in composantes)
    return regles.appliquer(sources.get("concepts", {}), valeurs)


def croiser_avec_xbrl(ticker, roe, bvps, sources, coe, g):
    """ROE et BVPS recalcules depuis les comptes XBRL, compares a yfinance.
    ROE_xbrl  = resultat net de l'exercice / moyenne des fonds propres (debut, fin)
    BVPS_xbrl = fonds propres de fin d'exercice / nombre d'actions
                (nombre d'actions = capitalisation / prix, releve de marche)."""
    BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    chemin_db = os.path.join(BASE, "data", "graphe.db")
    if not os.path.isfile(chemin_db):
        return {"statut": "NON_VERIFIABLE", "raison": "base reglementaire absente"}
    con = sqlite3.connect(chemin_db)
    try:
        annee = datetime.date.today().year
        trouve = None
        for a in range(annee, annee - 4, -1):      # dernier exercice complet disponible
            fin = _fait(con, ticker, "fonds_propres", f"au {a}-12-31")
            debut = _fait(con, ticker, "fonds_propres", f"au {a - 1}-12-31")
            rn = _fait(con, ticker, "resultat_net", f"FY{a}")
            if fin and debut and rn:
                trouve = (a, fin, debut, rn)
                break
    finally:
        con.close()
    if trouve is None:
        return {"statut": "NON_VERIFIABLE",
                "raison": "aucun exercice complet (fonds propres + resultat) dans la base"}

    a, fin, debut, rn = trouve
    age = (datetime.date.today() - datetime.date(a, 12, 31)).days
    if age > AGE_MAX_JOURS:
        return {"statut": "NON_VERIFIABLE", "exercice": a,
                "raison": f"comptes de {a} trop anciens ({age} jours)"}

    roe_xbrl = rn[0] / ((fin[0] + debut[0]) / 2)
    marche = {c["metrique"]: c["valeur"] for c in sources.get("marche", [])}
    bvps_xbrl = None
    if marche.get("capitalisation") and marche.get("prix"):
        actions = marche["capitalisation"] / marche["prix"]
        bvps_xbrl = fin[0] / actions

    # Convention unique : écart = officiel (audité) − marché
    ecart_roe = (roe_xbrl - roe) * 100                       # en points
    ecart_bvps = ((bvps_xbrl - bvps) / bvps_xbrl * 100) if bvps_xbrl else None
    concordant = abs(ecart_roe) <= SEUIL_ROE_PTS and (
        ecart_bvps is None or abs(ecart_bvps) <= SEUIL_BVPS_PCT)
    valeur_xbrl = bvps * (roe_xbrl - g) / (coe - g) if coe > g else None

    return {
        "statut": "CONCORDANT" if concordant else "ECART",
        "exercice": a,
        "roe_marche": round(roe, 4), "roe_xbrl": round(roe_xbrl, 4),
        "ecart_roe_pts": round(ecart_roe, 2),
        "bvps_marche": round(bvps, 3),
        "bvps_xbrl": round(bvps_xbrl, 3) if bvps_xbrl else None,
        "ecart_bvps_pct": round(ecart_bvps, 2) if ecart_bvps is not None else None,
        "valeur_avec_roe_xbrl": round(valeur_xbrl, 2) if valeur_xbrl else None,
        "depot": _depot_annuel(fin[1] + rn[1]),
        "definitions": ("XBRL : resultat de l'exercice / fonds propres totaux moyens "
                        "(y compris interets minoritaires) ; yfinance : 12 derniers mois, "
                        "calcul Yahoo. Un ecart est a expliquer par l'analyste."),
        "seuils": {"roe_pts": SEUIL_ROE_PTS, "bvps_pct": SEUIL_BVPS_PCT},
        "explication": _expliquer(roe, rn[0], debut[0], fin[0]),
    }


def _expliquer(roe, resultat_net, fp_debut, fp_fin):
    """Étape 5 : l'ontologie explique l'écart. Non bloquant : si l'ontologie
    manque, le croisement reste valable, et la raison est écrite en clair."""
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "ontologie"))
        from ontologie import charger
        from expliquer import expliquer_ecart_roe
        return expliquer_ecart_roe(charger(), roe, resultat_net, fp_debut, fp_fin)
    except Exception as erreur:          # noqa: BLE001 — on journalise, on ne masque pas
        return {"erreur": f"explication indisponible : {erreur}"}


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else "SAN.MC"
    resultat = controler(ticker)
    print(json.dumps(resultat, ensure_ascii=False, indent=2))
    sys.exit(0 if resultat["verdict"] == "VALIDÉ" else 1)