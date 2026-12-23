import os
import sys
import json
import math
import datetime
import yfinance as yf

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ontologie"))
from ontologie import charger as charger_ontologie, lire_yahoo  # noqa: E402

# Chemin absolu : le script marche quel que soit le dossier d'ou on le lance.
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def propre(valeur):
    """
    Vérifie qu'une valeur est utilisable.
    Renvoie la valeur, ou None si elle est absente/aberrante (NaN, inf).
    Jamais de zéro inventé.
    """
    if valeur is None:
        return None
    if isinstance(valeur, (int, float)):
        if math.isnan(valeur) or math.isinf(valeur):
            return None
    return valeur


def un_chiffre_source(metrique, valeur, unite, periode, source):
    """LE CONTRAT : un chiffre = valeur + unité + période + source + date."""
    valeur = propre(valeur)
    if valeur is None:
        return None
    return {
        "metrique": metrique,
        "valeur": round(valeur, 4) if isinstance(valeur, (int, float)) else valeur,
        "unite": unite,
        "periode": periode,
        "source": source,
        "collecte_le": datetime.datetime.now().isoformat(timespec="seconds"),
    }


def collecter(ticker):
    t = yf.Ticker(ticker)

    # ---- 1. DONNÉES DE MARCHÉ (fraîches : prix, capitalisation)
    rapide = t.fast_info
    info = t.info

    marche = [
        un_chiffre_source("prix", getattr(rapide, "last_price", None),
                          info.get("currency"), "spot", f"yfinance:{ticker}"),
        un_chiffre_source("capitalisation", getattr(rapide, "market_cap", None),
                          info.get("currency"), "spot", f"yfinance:{ticker}"),
        un_chiffre_source("volume", getattr(rapide, "last_volume", None),
                          "actions", "spot", f"yfinance:{ticker}"),
    ]

    # ---- 2. FONDAMENTAUX (des états financiers agrégés par Yahoo)
    fondamentaux = [
        un_chiffre_source("ROE", info.get("returnOnEquity"),
                          "decimal (0.10 = 10%)", "12 derniers mois", f"yfinance:{ticker}"),
        un_chiffre_source("PER", info.get("trailingPE"),
                          "fois", "12 derniers mois", f"yfinance:{ticker}"),
        un_chiffre_source("PB", info.get("priceToBook"),
                          "fois", "dernier bilan", f"yfinance:{ticker}"),
        un_chiffre_source("EBITDA", info.get("ebitda"),
                          info.get("financialCurrency"), "12 derniers mois", f"yfinance:{ticker}"),
        un_chiffre_source("dette_totale", info.get("totalDebt"),
                          info.get("financialCurrency"), "dernier bilan", f"yfinance:{ticker}"),
        un_chiffre_source("cash_total", info.get("totalCash"),
                          info.get("financialCurrency"), "dernier bilan", f"yfinance:{ticker}"),
        un_chiffre_source("revenus", info.get("totalRevenue"),
                          info.get("financialCurrency"), "12 derniers mois", f"yfinance:{ticker}"),
        un_chiffre_source("valeur_comptable_par_action", info.get("bookValue"),
                          info.get("financialCurrency"), "dernier bilan", f"yfinance:{ticker}"),
    ]

    marche = [c for c in marche if c is not None]
    fondamentaux = [c for c in fondamentaux if c is not None]

    sortie = {
        "ticker": ticker,
        "entreprise": info.get("longName"),
        "devise_cotation": info.get("currency"),
        "devise_reporting": info.get("financialCurrency"),
        "marche": marche,
        "fondamentaux": fondamentaux,
        "avertissement": "yfinance : donnees retardees ~15 min, usage PoC uniquement",
        # Étape 3 : les mêmes données, rangées sous les concepts de l'ontologie
        "concepts": lire_yahoo(info, charger_ontologie(), ticker),
    }

    nom_fichier = os.path.join(BASE, "data", f"{ticker.replace('.', '_')}.json")
    with open(nom_fichier, "w", encoding="utf-8") as f:
        json.dump(sortie, f, ensure_ascii=False, indent=2)

    if not any(c["metrique"] == "prix" for c in marche):
        raise ValueError(f"aucun prix recu de yfinance pour {ticker}")
    print(f"OK {sortie['entreprise']} : {len(marche)} marche + {len(fondamentaux)} fondamentaux -> {nom_fichier}")
    return sortie


if __name__ == "__main__":
    # python scripts\fetch_data.py            -> les 6 entreprises
    # python scripts\fetch_data.py SAN.MC     -> une seule
    tickers = sys.argv[1:] or ["BNP.PA", "SAN.PA", "TTE.PA", "ASML.AS", "SIE.DE", "SAN.MC"]
    for t in tickers:
        collecter(t)