"""onglet_ontologie.py - Onglet "Ontologie et graphe" de l'interface Streamlit.

Pour l'analyste : explorer les definitions (ontologie), retrouver la source d'un
chiffre (graphe de connaissance), lire le resultat du controleur, tester les regles.
Lecture seule : ne modifie ni la base, ni les analyses, ni le moteur.

Usage dans app.py (3 lignes) :
    import onglet_ontologie
    tab_note, tab_preuve, tab_onto = st.tabs([..., "Ontologie et graphe"])
    with tab_onto: onglet_ontologie.afficher(BASE, ticker)
"""
import importlib.util
import json
import os
import re
import sqlite3

import streamlit as st
import streamlit.components.v1 as components

# Identifiants SEC (CIK) des societes de la table de scripts/fetch_xbrl.py, pour le lien
CIK = {"SAN.MC": "891478", "SAN.PA": "1121404", "TTE.PA": "879764",
       "ASML.AS": "937966", "SIE.DE": "724173"}

# Les 3 regles de ontologie/regles.py et les concepts qu'elles verifient
REGLES = {
    "meme_devise": ["cours", "bvps"],
    "pb_plausible": ["cours", "bvps"],
    "equation_fonds_propres": ["fonds_propres_totaux", "fonds_propres_part_groupe",
                               "interets_minoritaires"],
}
PALETTE = ["#2ca02c", "#1f77b4", "#9467bd", "#8c564b", "#17becf", "#bcbd22"]


# ------------------------------------------------------------------ lecture
def _lire_concepts(base):
    with open(os.path.join(base, "ontologie", "concepts.json"), encoding="utf-8") as f:
        return json.load(f)["concepts"]


def _lire_graphe(base):
    chemin = os.path.join(base, "data", "graphe.db")
    if not os.path.isfile(chemin):
        return None, None
    con = sqlite3.connect(chemin)
    con.execute("PRAGMA query_only = 1")
    noeuds = {i: (t, n, json.loads(p or "{}"))
              for i, t, n, p in con.execute("SELECT id, type, nom, props FROM nodes")}
    liens = list(con.execute("SELECT src, dst, type FROM edges"))
    con.close()
    return noeuds, liens


def _lire_json(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _charger_regles(base):
    """Charge ontologie/regles.py par son chemin (les vraies regles du controleur)."""
    spec = importlib.util.spec_from_file_location(
        "regles_ontologie", os.path.join(base, "ontologie", "regles.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _dependances(concepts):
    """Un concept dont la formule cite un autre : (de, vers)."""
    deps = []
    for nom, c in concepts.items():
        formule = c.get("formule") or ""
        for autre in concepts:
            if autre != nom and re.search(r"\b" + re.escape(autre) + r"\b", formule):
                deps.append((autre, nom))
    return deps


# ------------------------------------------------------------------ la carte
PAGE_CARTE = r"""<!doctype html><html><head><meta charset="utf-8">
<script src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script>
<style>body{margin:0;font-family:Arial,sans-serif} #c{height:__H__px;border:1px solid #ddd}
#m{padding:20px;color:#a33;font-size:14px}</style></head><body>
<div id="c"></div><div id="m"></div>
<script>
const NODES = __NODES__, EDGES = __EDGES__, SEL = __SEL__;
if (typeof vis === "undefined") {
  document.getElementById("m").textContent =
    "Bibliotheque d'affichage indisponible (connexion internet requise). Utilisez la liste a droite.";
} else {
  const net = new vis.Network(document.getElementById("c"),
    {nodes: new vis.DataSet(NODES), edges: new vis.DataSet(EDGES)},
    {physics: {stabilization: {iterations: 200}, barnesHut: {springLength: 120}},
     interaction: {hover: true, dragNodes: true, zoomView: true}});
  if (SEL) { net.once("stabilized", () => net.selectNodes([SEL])); }
}
</script></body></html>"""


def _json_sur(objet):
    """JSON a inserer dans une balise <script> : jamais de fermeture de balise."""
    return json.dumps(objet).replace("</", "<\\/")


def _carte(concepts, selection, hauteur=520):
    natures = sorted({c.get("nature") for c in concepts.values()}, key=str)
    noeuds = [{"id": "c:" + k, "label": c.get("libelle", k), "shape": "box",
               "color": PALETTE[natures.index(c.get("nature")) % len(PALETTE)],
               "font": {"color": "#ffffff", "size": 14}} for k, c in concepts.items()]
    noeuds += [{"id": "r:" + r, "label": "REGLE\n" + r, "shape": "diamond", "size": 22,
                "color": "#ff7f0e", "font": {"size": 12}} for r in REGLES]
    liens = [{"from": "c:" + a, "to": "c:" + b, "arrows": "to", "label": "formule"}
             for a, b in _dependances(concepts)]
    for r, cibles in REGLES.items():
        for k in cibles:
            if k in concepts:
                liens.append({"from": "r:" + r, "to": "c:" + k, "dashes": True,
                              "color": {"color": "#ff7f0e"}})
    html = (PAGE_CARTE.replace("__H__", str(hauteur - 10))
            .replace("__NODES__", _json_sur(noeuds)).replace("__EDGES__", _json_sur(liens))
            .replace("__SEL__", _json_sur("c:" + selection if selection else None)))
    return html


# ------------------------------------------------------------------ utilitaires
def _afficher_html(html, hauteur):
    """st.iframe dans les versions recentes de Streamlit, components.html sinon."""
    if hasattr(st, "iframe"):
        st.iframe(html, height=hauteur)
    else:
        components.html(html, height=hauteur)


def _cle_periode(periode):
    chiffres = re.sub(r"\D", "", str(periode))
    return chiffres.ljust(8, "9")            # FY2025 -> 20259999 (fin d'exercice)


def _millions(valeur, unite):
    if valeur is None:
        return "n/d"
    if unite in (None, "", "decimal"):
        return f"{valeur:,.4g}".replace(",", " ")
    return f"{valeur / 1e6:,.0f}".replace(",", " ") + f" M {unite}"


def _decrire_depot(noeud):
    """Formulaire, date de depot et numero d'un noeud 'document'."""
    t, nom, props = noeud
    m = re.search(r"/([^/]+)/" + re.escape(nom) + r"/depose-le-(\S+)", props.get("source", ""))
    return (m.group(1) if m else "?"), (m.group(2) if m else "?")


def _lien_sec(ticker, accession):
    cik = CIK.get(ticker)
    if not cik:
        return None
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/"


def _statut(verdict):
    texte = f"**{verdict['regle']}** : {verdict['statut']} - {verdict['detail']}"
    if verdict["statut"] == "OK":
        st.success(texte)
    elif verdict["statut"] == "ALERTE":
        st.warning(texte)
    else:
        st.info(texte)


# ------------------------------------------------------------------ l'onglet
def afficher(base, ticker):
    try:
        concepts = _lire_concepts(base)
    except (OSError, ValueError, KeyError):
        st.info("Fichier ontologie/concepts.json introuvable.")
        return
    noeuds, liens = _lire_graphe(base)
    analyse = _lire_json(os.path.join(base, "data", f"{ticker.replace('.', '_')}_analyse.json")) or {}
    controle = analyse.get("controle") or {}
    deps = _dependances(concepts)

    st.caption("Ontologie = les définitions de la maison et leurs règles. Graphe = les chiffres "
               "officiels avec leur document source. Cet onglet est en lecture seule.")

    # ---- 1. La carte et l'explorateur de concepts
    st.subheader("1. Les définitions (ontologie)")
    cartes, detail = st.columns([3, 2])
    with detail:
        cles = list(concepts)
        choix = st.selectbox("Concept", cles, format_func=lambda k: concepts[k].get("libelle", k))
        c = concepts[choix]
        st.markdown(f"**{c.get('libelle', choix)}**")
        if c.get("definition"):
            st.write(c["definition"])
        st.markdown(f"- Nature : **{c.get('nature')}**  \n- Période : **{c.get('periode')}**  \n"
                    f"- Unité : **{c.get('unite')}**")
        if c.get("formule"):
            st.markdown(f"- Formule : `{c['formule']}`")
        src = c.get("sources") or {}
        if src.get("xbrl"):
            st.markdown("Balises XBRL officielles :")
            st.code("\n".join(src["xbrl"]), language=None)
        if src.get("yahoo"):
            st.markdown(f"Champ Yahoo : `{src['yahoo']}`")
        entre = [concepts[v].get("libelle", v) for u, v in deps if u == choix]
        depend = [concepts[u].get("libelle", u) for u, v in deps if v == choix]
        if depend:
            st.markdown("Calculé à partir de : " + ", ".join(depend))
        if entre:
            st.markdown("Entre dans le calcul de : " + ", ".join(entre))
        regles_liees = [r for r, cibles in REGLES.items() if choix in cibles]
        if regles_liees:
            st.markdown("Règles de contrôle : " + ", ".join(f"`{r}`" for r in regles_liees))
    with cartes:
        _afficher_html(_carte(concepts, choix), 520)
        st.caption("Boîtes = concepts, losanges = règles, flèche = entre dans la formule. "
                   "On peut déplacer les éléments et zoomer.")

    # ---- 2. Retrouver la source d'un chiffre
    st.subheader("2. Retrouver la source d'un chiffre (graphe)")
    if noeuds is None:
        st.info("Base réglementaire absente (data/graphe.db).")
    else:
        ent = [i for i, v in noeuds.items() if v[0] == "entreprise" and v[1] == ticker]
        faits = []
        if ent:
            faits = [d for s, d, t in liens if s == ent[0] and t == "DECLARE"]
        par_metrique = {}
        for f in faits:
            par_metrique.setdefault(noeuds[f][2].get("metrique"), []).append(f)
        if not par_metrique:
            st.info(f"Aucun fait officiel dans le graphe pour {ticker}.")
        else:
            a, b = st.columns(2)
            noms = sorted(par_metrique)
            metrique = a.selectbox("Chiffre", noms,
                                   index=noms.index("resultat_net") if "resultat_net" in noms else 0)
            liste = sorted(par_metrique[metrique],
                           key=lambda f: _cle_periode(noeuds[f][2].get("periode")), reverse=True)
            periodes = [noeuds[f][2].get("periode") for f in liste]
            periode = b.selectbox("Période", periodes)
            fait = liste[periodes.index(periode)]
            p = noeuds[fait][2]
            st.metric(f"{metrique} ({periode})", _millions(p.get("valeur"), p.get("unite")))
            concept = [k for k, v in concepts.items()
                       if k == metrique or v.get("nom_graphe") == metrique]
            if concept:
                st.caption(f"Définition : {concepts[concept[0]].get('libelle')} - "
                           f"{concepts[concept[0]].get('definition') or concepts[concept[0]].get('formule') or ''}")
            lignes = []
            for s, d, t in liens:
                if s == fait and t == "PROVIENT_DE":
                    formulaire, depose = _decrire_depot(noeuds[d])
                    recents = [noeuds[x][1] for s2, x, t2 in liens if s2 == d and t2 == "CORRIGE"]
                    lignes.append({"Formulaire": formulaire, "Déposé le": depose,
                                   "Numéro": noeuds[d][1],
                                   "Dépôt plus récent": ", ".join(dict.fromkeys(recents)) or "-",
                                   "Lien SEC": _lien_sec(ticker, noeuds[d][1])})
            lignes.sort(key=lambda x: x["Déposé le"], reverse=True)
            st.markdown("**Documents officiels qui déclarent ce chiffre** "
                        "(ceux dont le numéro apparaît dans le graphe) :")
            st.dataframe(lignes, hide_index=True, column_config={
                "Lien SEC": st.column_config.LinkColumn("Lien SEC", display_text="ouvrir")})
            st.caption("Un dépôt plus récent est un document ultérieur qui reprend les mêmes "
                       "chiffres (arête CORRIGE du graphe). Les liens SEC sont construits à "
                       "partir du numéro de dépôt.")

    # ---- 3. Le résultat du contrôleur
    st.subheader("3. Ce que le contrôleur a vu")
    cr = controle.get("croisement_sources") or {}
    if not cr:
        st.info("Aucun résultat de contrôle pour cette entreprise : lancez l'analyse complète.")
    else:
        x, y, z, w = st.columns(4)
        x.metric("Verdict du contrôle", str(controle.get("verdict", "n/d")))
        y.metric("ROE marché (Yahoo)", f"{cr.get('roe_marche', 0) * 100:.2f} %")
        z.metric("ROE officiel (XBRL)", f"{cr.get('roe_xbrl', 0) * 100:.2f} %",
                 f"{cr.get('ecart_roe_pts', 0):+.2f} pt")
        w.metric("Valeur avec ROE officiel", f"{cr.get('valeur_avec_roe_xbrl', 0):.2f}")
        st.caption(f"Statut du croisement : {cr.get('statut')} (seuil ROE : "
                   f"{(cr.get('seuils') or {}).get('roe_pts')} pt). "
                   f"{cr.get('definitions', '')}")
        diffs = (cr.get("explication") or {}).get("differences") or []
        if diffs:
            st.markdown("**Pourquoi les deux ROE diffèrent (définitions)**")
            st.dataframe([{"Axe": d.get("axe"), "Yahoo": str(d.get("a")),
                           "Officiel": str(d.get("b"))} for d in diffs], hide_index=True)
        dep = cr.get("depot") or {}
        if dep:
            st.caption(f"Source officielle : {dep.get('formulaire')} n° {dep.get('accession')}, "
                       f"déposé le {dep.get('depose_le')}.")
    for verdict in controle.get("regles_ontologie") or []:
        _statut(verdict)

    # ---- 4. Bac à sable des règles
    st.subheader("4. Tester une règle")
    st.caption("Mêmes règles que le contrôleur (ontologie/regles.py). Changez les valeurs "
               "pour voir quand une alerte se déclenche.")
    try:
        regles = _charger_regles(base)
    except Exception:
        st.info("Règles introuvables (ontologie/regles.py).")
        return
    prix = float(analyse.get("prix_marche") or 10.0)
    bvps = float(analyse.get("bvps") or 8.0)
    r1, r2, r3 = st.tabs(["Même devise", "P/B plausible", "Équation des fonds propres"])
    with r1:
        d1 = st.selectbox("Devise du cours", ["EUR", "USD", "GBP"], key="dev_cours")
        d2 = st.selectbox("Devise des comptes", ["EUR", "USD", "GBP"], key="dev_comptes")
        _statut(regles.regle_meme_devise(
            {"devise": d1, "devise_brute": d1, "valeur": prix},
            {"devise": d2, "valeur": bvps}))
    with r2:
        cours = st.number_input("Cours", value=prix, min_value=0.0, key="pb_cours")
        valeur_comptable = st.number_input("Valeur comptable par action", value=bvps,
                                           min_value=0.0, key="pb_bvps")
        _statut(regles.regle_pb_plausible(
            {"devise": "EUR", "devise_brute": "EUR", "valeur": cours},
            {"devise": "EUR", "valeur": valeur_comptable}))
    with r3:
        st.caption("Valeurs d'exemple (Santander, en millions d'euros) : modifiez-les.")
        totaux = st.number_input("Fonds propres totaux (M)", value=112748.0, key="eq_t")
        part = st.number_input("Part du groupe (M)", value=103170.0, key="eq_p")
        minor = st.number_input("Intérêts minoritaires (M)", value=9578.0, key="eq_m")
        _statut(regles.regle_equation_fonds_propres(totaux, part, minor))
