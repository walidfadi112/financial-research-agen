"""
harness/evaluate.py v1.1 — AUTO-EVALUATION A 3 STATUTS.

Statuts d'un controle :
- OK                    : le controle passe
- DONNEES_INSUFFISANTES : impossible a verifier (donnee absente) — PAS une anomalie
- ECART                 : verification faite, les sources divergent -> vrai signal
- ERREUR_SOURCE         : fichier introuvable -> probleme d'infrastructure

Un trou dans les donnees n'est pas une mauvaise analyse.
"""
import os
import sys
import json

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "scripts"))
from controler import controler

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEUIL_ECART_SOURCES = 0.25


def charger(chemin):
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def dernier_fy(xbrl, metrique):
    """Valeur la plus recente d'une metrique (flux FYxxxx ou bilan au YYYY-12-31)."""
    faits = [c for c in xbrl["chiffres"] if c["metrique"] == metrique]
    if not faits:
        return None
    annuels = [c for c in faits
               if c["periode"].startswith("FY")
               or c["periode"].endswith("-12-31")]
    cibles = annuels if annuels else faits
    cibles.sort(key=lambda c: c["periode"])
    return cibles[-1]["valeur"]


def evaluer(ticker):
    checks = []

    # --- 1. coherence interne
    try:
        c = controler(ticker)
        checks.append({
            "controle": "coherence_interne (controler.py)",
            "statut": "OK" if c["verdict"] == "VALIDÉ" else "ECART",
            "detail": f"{c['controles_effectues']} controles, {c['ecarts_detectes']} ecarts",
        })
    except FileNotFoundError as e:
        checks.append({"controle": "coherence_interne",
                       "statut": "ERREUR_SOURCE",
                       "detail": f"fichier introuvable : {e}"})

    # --- 2. concordance croisee des sources
    chemin_xbrl = os.path.join(BASE, "data", f"{ticker.replace('.', '_')}_xbrl.json")
    chemin_analyse = os.path.join(BASE, "data", f"{ticker.replace('.', '_')}_analyse.json")

    for chemin in (chemin_xbrl, chemin_analyse):
        if not os.path.exists(chemin):
            checks.append({"controle": "concordance_sources",
                           "statut": "ERREUR_SOURCE",
                           "detail": f"fichier introuvable : {chemin}"})
            break
    else:
        xbrl = charger(chemin_xbrl)
        analyse = charger(chemin_analyse)
        resultat_net = dernier_fy(xbrl, "resultat_net")
        fonds_propres = dernier_fy(xbrl, "fonds_propres")

        if not resultat_net or not fonds_propres:
            checks.append({"controle": "concordance_sources",
                           "statut": "DONNEES_INSUFFISANTES",
                           "detail": "resultat_net ou fonds_propres absents du XBRL"})
        else:
            roe_xbrl = resultat_net / fonds_propres
            ecart = abs(roe_xbrl - analyse["roe"]) / abs(analyse["roe"])
            checks.append({
                "controle": "concordance_sources (ROE yfinance vs ROE XBRL)",
                "statut": "OK" if ecart <= SEUIL_ECART_SOURCES else "ECART",
                "detail": (f"ROE analyse={analyse['roe']:.1%} "
                           f"ROE_XBRL={roe_xbrl:.1%} ecart={ecart:.0%}"),
            })

    nb_erreurs = sum(1 for c2 in checks if c2["statut"] in ("ECART", "ERREUR_SOURCE"))
    nb_insuffisants = sum(1 for c2 in checks if c2["statut"] == "DONNEES_INSUFFISANTES")
    return {
        "ticker": ticker,
        "checks": checks,
        "nb_erreurs": nb_erreurs,
        "nb_donnees_insuffisantes": nb_insuffisants,
        "verdict_global": "ANALYSE FIABLE" if nb_erreurs == 0
                          else "RESERVES : verifier avant publication",
    }


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else "SAN.MC"
    print(json.dumps(evaluer(ticker), ensure_ascii=False, indent=2))