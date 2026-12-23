"""
scripts/graphe.py - le GRAPHE DE CONNAISSANCES (Knowledge Graph).

Construit DEPUIS les faits XBRL sourcés (le contrat) — aucun LLM.
Noeuds : entreprise, fait, document (depot SEC), periode.
Aretes : DECLARE, PROVIENT_DE, A_PERIODE, CORRIGE.
Stockage : data/graphe.db (SQLite, 2 tables + index).

Usage :
  python scripts/graphe.py build      -> construit le graphe
  python scripts/graphe.py exemples   -> requetes de demonstration
"""
import os
import re
import json
import sqlite3

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOSSIER_DATA = os.path.join(BASE, "data")
DB = os.path.join(DOSSIER_DATA, "graphe.db")


def ouvrir():
    con = sqlite3.connect(DB)
    con.execute("PRAGMA foreign_keys = ON")
    return con


def creer_schema(con):
    con.executescript("""
    DROP TABLE IF EXISTS edges;
    DROP TABLE IF EXISTS nodes;
    CREATE TABLE nodes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        type TEXT NOT NULL,            -- entreprise | fait | document | periode
        nom TEXT NOT NULL,             -- cle lisible (unique par type)
        props TEXT NOT NULL DEFAULT '{}'  -- JSON : valeur, unite, date...
    );
    CREATE UNIQUE INDEX idx_nodes ON nodes(type, nom);
    CREATE TABLE edges (
        src INTEGER NOT NULL REFERENCES nodes(id),
        dst INTEGER NOT NULL REFERENCES nodes(id),
        type TEXT NOT NULL,            -- DECLARE | PROVIENT_DE | A_PERIODE | CORRIGE
        props TEXT NOT NULL DEFAULT '{}'
    );
    CREATE INDEX idx_edges_src ON edges(src);
    CREATE INDEX idx_edges_dst ON edges(dst);
    """)


def noeud(con, type_, nom, props=None):
    """Recupere ou cree un noeud ; renvoie son id."""
    row = con.execute(
        "SELECT id FROM nodes WHERE type=? AND nom=?",
        (type_, nom)).fetchone()
    if row:
        return row[0]
    cur = con.execute(
        "INSERT INTO nodes(type, nom, props) VALUES (?,?,?)",
        (type_, nom, json.dumps(props or {}, ensure_ascii=False)))
    return cur.lastrowid


def arete(con, src, dst, type_, props=None):
    con.execute(
        "INSERT OR IGNORE INTO edges(src, dst, type, props) VALUES (?,?,?,?)",
        (src, dst, type_, json.dumps(props or {}, ensure_ascii=False)))


def construire():
    con = ouvrir()
    creer_schema(con)
    total_faits = 0

    for nom_fichier in sorted(os.listdir(DOSSIER_DATA)):
        if not nom_fichier.endswith("_xbrl.json"):
            continue
        with open(os.path.join(DOSSIER_DATA, nom_fichier),
                   encoding="utf-8") as f:
            dossier = json.load(f)
        ticker = dossier["ticker"]
        id_ent = noeud(con, "entreprise", ticker,
                       {"absentes": dossier.get("metriques_absentes", [])})
        
        # --- les faits (bruts, pour detecter les CORRIGE) ---
        par_cle = {}
        for c in dossier["chiffres"]:
            cle = (c["metrique"], c["periode"])
            par_cle.setdefault(cle, []).append(c)

        for (metrique, periode), decls in par_cle.items():
            # le fait retenu = depot le plus recent (comme le benchmark)
            decls.sort(key=lambda c: c["source"].split("depose-le-")[-1])
            retenu = decls[-1]
            nom_fait = f"{ticker}|{metrique}|{periode}"
            id_fait = noeud(con, "fait", nom_fait, {
                "metrique": metrique, "periode": periode,
                "valeur": retenu["valeur"], "unite": retenu["unite"]})
            arete(con, id_ent, id_fait, "DECLARE")
            id_per = noeud(con, "periode", periode)
            arete(con, id_fait, id_per, "A_PERIODE")

            for c in decls:
                # document = accn extrait de la source
                accn = c_accn(c)
                id_doc = noeud(con, "document", accn,
                               {"source": c["source"]})
                arete(con, id_fait, id_doc, "PROVIENT_DE")
            # aretes CORRIGE : depot ancien -> depot recent
            for avant, apres in zip(decls, decls[1:]):
                a1 = c_accn(avant); a2 = c_accn(apres)
                if a1 == a2:          # meme document : pas une correction
                    continue
                arete(con, noeud(con, "document", a1),
                           noeud(con, "document", a2), "CORRIGE")
            total_faits += 1

    con.commit()
    n = con.execute("SELECT count(*) FROM nodes").fetchone()[0]
    e = con.execute("SELECT count(*) FROM edges").fetchone()[0]
    con.close()
    print(f"GRAPHE CONSTRUIT : {total_faits} faits, {n} noeuds, {e} aretes -> {DB}")


# Numero de depot SEC (accession number) : 10 chiffres - 2 chiffres - 6 chiffres.
ACCESSION = re.compile(r"\d{10}-\d{2}-\d{6}")


def c_accn(c):
    """Le numero du document, lu par sa forme et non par sa position.
    (Couper sur '/' cassait sur le formulaire '20-F/A', qui contient un '/'.)"""
    trouve = ACCESSION.search(c["source"])
    return trouve.group(0) if trouve else c["source"]


def exemples():
    con = ouvrir()
    print("=" * 70)
    print("EXEMPLE 1 - les fonds propres de Santander, avec leur document :")
    q = """
    SELECT f.nom, json_extract(f.props,'$.valeur'), d.nom
    FROM nodes f
    JOIN edges ep ON ep.src = f.id AND ep.type = 'PROVIENT_DE'
    JOIN nodes d ON d.id = ep.dst
    WHERE f.type='fait' AND f.nom LIKE 'SAN.MC|fonds_propres|%'
    ORDER BY f.nom
    """
    for nom, val, doc in con.execute(q).fetchall()[:6]:
        print(f"   {nom} = {val}  <- {doc}")

    print()
    print("EXEMPLE 2 - les documents qui ont ete CORRIGES :")
    q2 = """
    SELECT a.nom, b.nom FROM edges e
    JOIN nodes a ON a.id = e.src
    JOIN nodes b ON b.id = e.dst
    WHERE e.type = 'CORRIGE' LIMIT 8
    """
    for a, b in con.execute(q2).fetchall():
        print(f"   {a}  --CORRIGE-->  {b}")

    print()
    print("EXEMPLE 3 - combien de faits par entreprise :")
    q3 = """
    SELECT e.nom, count(*) FROM edges x
    JOIN nodes e ON e.id = x.src
    WHERE x.type='DECLARE' GROUP BY e.nom
    """
    for nom, n in con.execute(q3).fetchall():
        print(f"   {nom} : {n} faits")
    con.close()


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "exemples":
        exemples()
    else:
        construire()