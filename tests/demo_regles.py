"""
tests/demo_regles.py — montre les règles de cohérence (étape 4) sur 4 cas.

Lance : python tests\\demo_regles.py   (aucun réseau, aucun LLM)
"""
import os
import sys
import json
import sqlite3

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "ontologie"))
from ontologie import charger, lire_yahoo  # noqa: E402
from regles import appliquer  # noqa: E402

ONTOLOGIE = charger()
GRAPHE = sqlite3.connect(f"file:{os.path.join(BASE, 'data', 'graphe.db')}?mode=ro", uri=True)


def fonds_propres(ticker, date):
    """(totaux, part du groupe, minoritaires) lus dans le graphe, None si absent."""
    def lire(metrique):
        ligne = GRAPHE.execute("SELECT json_extract(props,'$.valeur') FROM nodes WHERE nom=?",
                               (f"{ticker}|{metrique}|au {date}",)).fetchone()
        return ligne[0] if ligne else None
    return lire("fonds_propres"), lire("fonds_propres_part_groupe"), lire("interets_minoritaires")


def concepts_yahoo(fichier):
    with open(os.path.join(BASE, "data", fichier), encoding="utf-8") as f:
        return json.load(f)["concepts"]


def montrer(titre, verdicts):
    print(f"\n{titre}")
    for v in verdicts:
        print(f"   {v['statut']:<15} {v['regle']:<24} {v['detail']}")


if __name__ == "__main__":
    montrer("TEST 1 — Santander (données réelles)",
            appliquer(concepts_yahoo("SAN_MC.json"), fonds_propres("SAN.MC", "2025-12-31")))

    montrer("TEST 2 — TotalEnergies (données réelles)",
            appliquer(concepts_yahoo("TTE_PA.json"), fonds_propres("TTE.PA", "2025-12-31")))

    londres = {"currency": "GBp", "financialCurrency": "GBP", "currentPrice": 512.0, "bookValue": 4.50}
    montrer("TEST 3 — banque londonienne INVENTÉE (cours en pence)",
            appliquer(lire_yahoo(londres, ONTOLOGIE, "TEST.L")))

    totaux, part_groupe, _ = fonds_propres("TTE.PA", "2025-12-31")
    montrer("TEST 4 — erreur glissée exprès : minoritaires mis à zéro",
            appliquer(concepts_yahoo("TTE_PA.json"), (totaux, part_groupe, 0)))
