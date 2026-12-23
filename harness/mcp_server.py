"""
mcp_server.py - expose les outils du projet au standard MCP.

Les outils sont declares explicitement : leurs signatures typees
deviennent les schemas MCP. La logique reste dans scripts/ ;
on appelle le registre via appeler() et le graphe via graphe_tools.
"""
import os
import sys
import json

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "harness"))
sys.path.insert(0, os.path.join(BASE, "scripts"))

from tools import appeler
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("financial-research-engine")


@mcp.tool()
def lire_donnees_marche(ticker: str) -> str:
    """Lit les donnees marche et fondamentaux d'une entreprise."""
    r = appeler("lire_donnees_marche", {"ticker": ticker})
    return json.dumps(r, ensure_ascii=False)


@mcp.tool()
def calculer_residu(bvps: float, roe: float, rf: float = 0.025,
                    beta: float = 1.0, erp: float = 0.065,
                    g: float = 0.03) -> str:
    """Valorise une banque par justified P/B (residual income).
    Refuse avec explication si les hypotheses sont economiquement
    inacceptables (spread trop faible, valeur negative)."""
    r = appeler("calculer_residu", {
        "bvps": bvps, "roe": roe, "rf": rf,
        "beta": beta, "erp": erp, "g": g})
    return json.dumps(r, ensure_ascii=False)


@mcp.tool()
def controler_analyse(ticker: str) -> str:
    """Verifie une analyse : recalcule chaque nombre depuis les
    inputs et le compare a la source. Renvoie VALIDE ou REFUSE
    avec les ecarts detailles."""
    r = appeler("controler_analyse", {"ticker": ticker})
    return json.dumps(r, ensure_ascii=False)


@mcp.tool()
def interroger_graphe(type_question: str, ticker: str = "", metrique: str = "") -> str:
    """Interroge le Knowledge Graph (graphe.db).
    type_question : 'faits' (ticker + metrique optionnel),
    'corriges' (chaine des depots corriges), 'absents' (metriques manquantes)."""
    import graphe_tools as gt
    if type_question == "faits":
        return json.dumps(gt.faits_entreprise(ticker, metrique or None),
                          ensure_ascii=False)
    if type_question == "corriges":
        return json.dumps(gt.documents_corriges(), ensure_ascii=False)
    if type_question == "absents":
        return json.dumps(gt.metriques_absentes(ticker), ensure_ascii=False)
    return json.dumps({"erreur":
        "type inconnu. Types : faits, corriges, absents"})


@mcp.resource("alpha://marche/{ticker}")
def marche(ticker: str) -> str:
    """Les donnees marche d'une entreprise (JSON brut)."""
    chemin = os.path.join(BASE, "data", f"{ticker.replace('.', '_')}.json")
    with open(chemin, encoding="utf-8") as f:
        return f.read()


if __name__ == "__main__":
    mcp.run()