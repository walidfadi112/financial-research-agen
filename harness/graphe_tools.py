"""
harness/graphe_tools.py - interroger le Knowledge Graph.

Outils DETERMINISTES (SQL) pour l'agent et les clients MCP.
Aucun LLM ici : la question -> la requete -> le sous-graphe source.
Version 1 : requetes parametrees fixes (fiabilite d'abord).
"""
import os
import json
import sqlite3

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(BASE, "data", "graphe.db")


def ouvrir():
    return sqlite3.connect(DB)


def faits_entreprise(ticker, metrique=None, limite=50):
    """Les faits d'une entreprise (option : une metrique), avec documents."""
    con = ouvrir()
    if metrique:
        filtre = "AND f.nom LIKE ?"
        params = (f"{ticker}|{metrique}|%",)
    else:
        filtre = ""
        params = ()
    rows = con.execute(f"""
        SELECT f.nom, json_extract(f.props,'$.valeur'),
               json_extract(f.props,'$.unite'), d.nom
        FROM nodes f
        JOIN nodes e ON e.id = (SELECT id FROM nodes WHERE type='entreprise' AND nom=?)
        JOIN edges ed ON ed.src = e.id AND ed.dst = f.id AND ed.type='DECLARE'
        LEFT JOIN edges ep ON ep.src = f.id AND ep.type='PROVIENT_DE'
        LEFT JOIN nodes d ON d.id = ep.dst
        WHERE f.type='fait' {filtre}
        ORDER BY f.nom LIMIT ?
    """, (ticker,) + params + (limite,)).fetchall()
    con.close()
    return [{"fait": r[0], "valeur": r[1], "unite": r[2],
             "document": r[3]} for r in rows]


def documents_corriges(limite=20):
    """La chaine CORRIGE : quel depot corrige quel depot."""
    con = ouvrir()
    rows = con.execute("""
        SELECT DISTINCT a.nom, b.nom FROM edges x
        JOIN nodes a ON a.id = x.src
        JOIN nodes b ON b.id = x.dst
        WHERE x.type='CORRIGE' LIMIT ?
    """, (limite,)).fetchall()
    con.close()
    return [{"ancien": a, "corrige_par": b} for a, b in rows]


def metriques_absentes(ticker):
    """Les metriques absentes d'une entreprise (trous documentes)."""
    con = ouvrir()
    row = con.execute(
        "SELECT props FROM nodes WHERE type='entreprise' AND nom=?",
        (ticker,)).fetchone()
    con.close()
    if not row:
        return None
    return json.loads(row[0]).get("absentes", [])


def demo():
    print("1. FAITS SANTANDER (metrique 'fonds_propres') :")
    for f in faits_entreprise("SAN.MC", "fonds_propres", 4):
        print(f"   {f['fait']} = {f['valeur']} {f['unite']} <- {f['document']}")
    print("\n2. CORRIGES (5 premiers) :")
    for c in documents_corriges(5):
        print(f"   {c['ancien']} --CORRIGE--> {c['corrige_par']}")
    print("\n3. ABSENTES SAN.PA :", metriques_absentes("SAN.PA"))


if __name__ == "__main__":
    demo()