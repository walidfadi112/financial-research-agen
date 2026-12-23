"""
Residual-income (justified-P/B) — l'ancre de valorisation des banques.

    V = BVPS x [1 + (ROE - CoE)/(CoE - g)]   (Gordon residuel a etage unique)

Pourquoi cette methode pour une banque (plutot qu'un DCF ou un DDM) :
1. Coherence ROE : elle fusionne book, earnings et ROE en UN nombre —
   les comparables P/B et P/E pris separement divergent quand le ROE
   d'une banque s'ecarte de ses pairs.
2. Insensible aux rachats d'actions : ancree sur le book dur et le spread
   ROE-CoE, pas sur des dividendes projetes (un DDM sous-evalue une banque
   qui remunere via des buybacks).
3. Bearish when earned : ROE < CoE -> valeur < book. C'est la lecture juste
   pour un sous-performeur chronique, pas un artefact a corriger vers le consensus.

g = croissance nominale long terme (~3%, PIB nominal), PAS ROE x (1-payout) :
   un ROE eleve peut rendre (CoE - g) <= 0 et faire exploser la perpétuite.

Source : Damodaran, "Investment Valuation" 3e ed., chap. 19 ; cadre CFA RI.
Adapte du moteur FinRobot V2 (AI4Finance) pour ce pipeline.
"""
import os
import json
import sys
import datetime

MIN_GORDON_SPREAD = 0.02   # plancher : sous 2% de spread, le multiplicateur explose


def _valeur_ri(bvps, roe, coe, g):
    """Valeur RI pour UN roe, ou NaN si la franchise vaut <= 0 (on refuse,
    jamais de prix par action negatif)."""
    v = bvps * (1 + (roe - coe) / (coe - g))
    return v if v > 0 else float("nan")


def calculer_residu(bvps, roe, rf=0.025, beta=1.0, erp=0.065, g=0.03,
                    forward_roe=None):
    """
    Justified-P/B residuel. CoE calcule par CAPM : CoE = rf + beta x erp.

    Garantie : leve ValueError avec raison explicite plutot que de rendre
    une valeur douteuse (spread trop faible, valeur <= 0, inputs manquants).
    """
    if bvps is None or bvps <= 0:
        raise ValueError(f"book_value_par_action invalide ({bvps}) ; "
                         "utiliser la valorisation relative a la place.")
    if roe is None:
        raise ValueError("ROE manquant (None).")

    coe = rf + beta * erp
    if coe - g < MIN_GORDON_SPREAD:
        raise ValueError(
            f"spread CoE-g = {coe - g:.1%} < plancher {MIN_GORDON_SPREAD:.0%} : "
            "la perpétuite exploserait -> methode non applicable, "
            "utiliser la valorisation relative.")

    spread_excedent = roe - coe
    pb_juste = 1 + spread_excedent / (coe - g)
    valeur = bvps * pb_juste
    if valeur <= 0:
        raise ValueError(
            f"valeur residuelle {valeur:.2f} <= 0 (ROE {roe:.1%} tres inferieur "
            f"au CoE {coe:.1%}) -> la franchise detruit de la valeur ; "
            "utiliser la valorisation relative.")

    resultat = {
        "methode": "residual_income",
        "bvps": bvps,
        "roe": roe,
        "rf": rf, "beta": beta, "erp": erp,
        "cout_des_fonds_propres": coe,
        "g": g,
        "spread_excedent": spread_excedent,
        "pb_juste": round(pb_juste, 4),
        "valeur_par_action": round(valeur, 2),
        "calcule_le": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    if forward_roe is not None:
        fv = _valeur_ri(bvps, forward_roe, coe, g)
        if fv == fv:                      # NaN check (NaN != NaN)
            resultat["forward_roe"] = forward_roe
            resultat["forward_valeur"] = round(fv, 2)
    return resultat


def lire_donnees(ticker):
    BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    chemin = os.path.join(BASE, "data", f"{ticker.replace('.', '_')}.json")
    with open(chemin, "r", encoding="utf-8") as f:
        donnees = json.load(f)
    extrait = {}
    for c in donnees.get("fondamentaux", []):
        if c["metrique"] == "ROE":
            extrait["roe"] = c["valeur"]
        elif c["metrique"] == "valeur_comptable_par_action":
            extrait["bvps"] = c["valeur"]
    prix = next((c["valeur"] for c in donnees.get("marche", [])
                 if c["metrique"] == "prix"), None)
    return extrait, prix


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else "SAN.MC"
    rf   = float(sys.argv[2]) if len(sys.argv) > 2 else 0.025
    beta = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
    erp  = float(sys.argv[4]) if len(sys.argv) > 4 else 0.065
    g    = float(sys.argv[5]) if len(sys.argv) > 5 else 0.03

    donnees, prix = lire_donnees(ticker)

    manquants = [k for k in ("bvps", "roe") if donnees.get(k) is None]
    if manquants:
        print(f"DONNEES MANQUANTES pour {ticker} : {manquants}. "
              f"Verifie data/{ticker.replace('.', '_')}.json")
        sys.exit(1)

    try:
        r = calculer_residu(donnees["bvps"], donnees["roe"],
                            rf=rf, beta=beta, erp=erp, g=g)
    except ValueError as e:
        print(f"REFUS DU MOTEUR (c'est voulu, la garantie a joue) : {e}")
        sys.exit(1)

    if prix and donnees["bvps"]:
        r["prix_marche"] = prix
        r["pb_marche"] = round(prix / donnees["bvps"], 4)
        ecart = (r["valeur_par_action"] - prix) / prix * 100
        r["ecart_pct"] = round(ecart, 2)
        r["verdict"] = ("sous-evaluée" if ecart > 5 else
                        "surévaluée" if ecart < -5 else "juste prix")

    BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    chemin_analyse = os.path.join(BASE, "data",
                                  f"{ticker.replace('.', '_')}_analyse.json")
    with open(chemin_analyse, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)

    print(json.dumps(r, ensure_ascii=False, indent=2))