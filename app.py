"""
Interface de démonstration — PoC.
Deux vues : « Note d'analyse » (l'analyste) et « Preuve technique » (le contrôle).

Règle de cette interface : elle lit des fichiers au format CONNU et affiche ce
qui a été vérifié. Si un fichier manque ou ne correspond pas à l'analyse, elle
le DIT au lieu de deviner.

Lancer : streamlit run app.py
"""
import glob
import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime

import streamlit as st

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE, "harness"))
from redacteur import rendre_note  # noqa: E402  (note vérifiée : même calcul, aucun chiffre du LLM)
import onglet_ontologie  # noqa: E402  (onglet Ontologie et graphe)

TICKERS = ["SAN.MC"]

ETAPES = {
    "run_debut": "Démarrage de l'analyse",
    "collecte": "Collecte des données de marché (yfinance)",
    "releve_existant": "Réutilisation du dernier relevé de marché",
    "collecte_echec": "Collecte impossible : analyse arrêtée",
    "donnees": "Lecture du prix, du ROE et de la valeur comptable",
    "donnees_manquantes": "Données manquantes : analyse arrêtée",
    "graphe_absents": "Consultation de la base réglementaire",
    "llm_hypotheses": "Hypothèses proposées par le modèle",
    "moteur_refus": "Hypothèse refusée par le moteur (économiquement invalide)",
    "mediane_hypotheses": "Proposition retenue (valeur médiane)",
    "moteur_accepte": "Valorisation calculée par le moteur",
    "alerte_humaine": "Alerte : aucune hypothèse acceptable, revue humaine requise",
    "llm_injoignable": "Modèle local injoignable : analyse arrêtée",
    "analyse_ecrite": "Analyse enregistrée",
    "controleur_valide": "Contrôle indépendant : calculs et sources vérifiés",
    "controleur_refuse": "Contrôle indépendant : écart détecté, analyse refusée",
    "redaction_debut": "Rédaction de la note",
    "redaction_verification": "Vérification du texte du modèle (aucun chiffre autorisé)",
    "redaction_secours": "Texte de secours écrit par le code",
    "redaction_echec": "Note refusée",
    "redaction_annulee": "Note non rédigée (analyse refusée)",
    "redaction_fin": "Note rédigée et vérifiée",
    "run_fin": "Fin de l'analyse",
    "react_llm": "Agent ReAct : le modèle raisonne et choisit un outil",
    "react_outil": "Agent ReAct : appel d'outil",
    "react_relance": "Agent ReAct : relancé (il n'avait appelé aucun outil)",
    "react_arret": "Agent ReAct : arrêt, aucun calcul valide",
}

HYPOTHESES = {
    "rf": ("Taux sans risque", "Proposé par le modèle — en production : taux "
           "souverain à 10 ans observé à date"),
    "beta": ("Bêta", "Proposé par le modèle — en production : régression sur "
             "2 ans de rendements hebdomadaires"),
    "erp": ("Prime de risque actions", "Proposée par le modèle — convention de "
            "place à calibrer"),
    "g": ("Croissance perpétuelle", "Proposée par le modèle — bornée par les "
          "garde-fous du moteur"),
}

st.set_page_config(page_title="Analyse vérifiable", layout="wide")


# ------------------------------------------------------------------ formats
def fr(x, dec=2):
    return f"{float(x):.{dec}f}".replace(".", ",")


def pct(x, dec=2):
    return f"{float(x) * 100:.{dec}f} %".replace(".", ",")


def date_fr(iso, heure=True):
    try:
        d = datetime.fromisoformat(str(iso)[:19])
        return d.strftime("%d/%m/%Y à %H:%M" if heure else "%d/%m/%Y")
    except ValueError:
        return "date inconnue"


def lire_json(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def fichier(ticker, suffixe):
    return os.path.join(BASE, "data", f"{ticker.replace('.', '_')}{suffixe}")


def journal_analyse(ticker, termine=True):
    """Le journal d'analyse le plus récent ('run_debut' en 1re ligne).
    termine=True : seulement un run allé jusqu'au bout ('analyse_ecrite'),
    c'est-à-dire celui qui a produit l'analyse affichée."""
    candidats = []
    for c in glob.glob(os.path.join(BASE, "scratchpad", f"{ticker}_*.jsonl")):
        try:
            with open(c, encoding="utf-8") as f:
                contenu = f.read()
        except OSError:
            continue
        if contenu.startswith('{"t"') and '"run_debut"' in contenu.split("\n", 1)[0] \
                and (not termine or '"analyse_ecrite"' in contenu):
            candidats.append(c)
    return max(candidats, key=os.path.getmtime) if candidats else None


def lire_journal(chemin, debut=0):
    if not chemin:
        return [], 0
    with open(chemin, encoding="utf-8") as f:
        lignes = f.readlines()
    evenements = []
    for l in lignes[debut:]:
        try:
            evenements.append(json.loads(l))
        except json.JSONDecodeError:
            continue
    return evenements, len(lignes)


def etape(ev):
    return ETAPES.get(ev.get("type", ""), ev.get("type", "").replace("_", " "))


def duree(evenements):
    try:
        t0 = datetime.fromisoformat(evenements[0]["t"])
        t1 = datetime.fromisoformat(evenements[-1]["t"])
        s = int((t1 - t0).total_seconds())
        return f"{s // 60} min {s % 60:02d} s"
    except (KeyError, ValueError, IndexError):
        return None


def resume_outil(c):
    """Une ligne lisible pour un appel d'outil de l'agent ReAct."""
    args = ", ".join(f"{k}={v}" for k, v in (c.get("arguments") or {}).items()
                     if k in ("rf", "beta", "erp", "g", "ticker"))
    rep = c.get("reponse") or {}
    issue = "accepté" if c.get("ok") else f"REFUSÉ par le code : {rep.get('erreur', '')}"
    return f"tour {c.get('tour')} — {c.get('nom')}({args}) → {issue}"


def afficher_evenement(zone, numero, ev, repete=1):
    texte = f"Étape {numero} — {ev.get('t', '')[11:19]} — {etape(ev)}"
    if repete > 1:
        texte += f" (× {repete})"
    if ev.get("type") == "react_outil" and isinstance(ev.get("contenu"), dict):
        c = ev["contenu"]
        (zone.success if c.get("ok") else zone.error)(f"{texte} : {resume_outil(c)}")
        return
    if ev.get("type") == "react_llm" and isinstance(ev.get("contenu"), dict):
        noms = [(a.get("function") or {}).get("name") for a in ev["contenu"].get("appels") or []]
        zone.write(f"{texte} : tour {ev['contenu'].get('tour')} — "
                   + (f"décide d'appeler {', '.join(n for n in noms if n)}" if noms
                      else "répond en texte, sans appeler d'outil"))
        return
    if "refus" in ev.get("type", "") or "echec" in ev.get("type", ""):
        zone.error(f"{texte} : {ev.get('contenu', '')}")
    elif ev.get("type") in ("controleur_valide", "redaction_fin"):
        zone.success(texte)
    else:
        zone.write(texte)


# ---------------------------------------------------------------- barre latérale
st.sidebar.title("Paramètres")
ticker = st.sidebar.selectbox("Entreprise analysée", TICKERS)
sans_collecte = st.sidebar.checkbox("Réutiliser le dernier relevé de marché",
                                    help="Sans connexion à yfinance.")
lancer = st.sidebar.button("Lancer l'analyse complète", type="primary")
st.sidebar.divider()
st.sidebar.caption("Collecte → hypothèses du modèle → calcul → contrôle "
                   "indépendant → note. Chaque étape peut arrêter la chaîne.")

st.title(f"{ticker} — Analyse vérifiable")
st.caption("Le système collecte, calcule et vérifie. L'analyste décide.")

# ================================================== EXÉCUTION EN DIRECT
if lancer:
    with st.container(border=True):
        commande = [sys.executable, os.path.join(BASE, "scripts", "agent.py"), ticker]
        if sans_collecte:
            commande.append("--sans-collecte")
        statut = st.status("Analyse en cours…", expanded=True)
        sortie = []
        proc = subprocess.Popen(commande, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, cwd=BASE)
        chemin_j, lu, numero = None, 0, 0
        avant = journal_analyse(ticker, termine=False)
        for ligne in proc.stdout:
            sortie.append(ligne)
            courant = journal_analyse(ticker, termine=False)
            if courant and courant != avant:
                if courant != chemin_j:
                    chemin_j, lu = courant, 0
                nouveaux, lu = lire_journal(chemin_j, lu)
                for ev in nouveaux:
                    numero += 1
                    afficher_evenement(statut, numero, ev)
        proc.wait()
        statut.update(label="Analyse terminée" if proc.returncode == 0
                      else "Analyse arrêtée (voir le journal)",
                      state="complete" if proc.returncode == 0 else "error")
        with st.expander("Sortie technique", expanded=False):
            st.code("".join(sortie[-40:]))

# ---------------------------------------------------------------- chargement
analyse = lire_json(fichier(ticker, "_analyse.json"))
source = lire_json(fichier(ticker, ".json")) or {}
controle = (analyse or {}).get("controle") or {}
croisement = controle.get("croisement_sources") or {}

tab_note, tab_preuve, tab_onto = st.tabs(["Note d'analyse", "Preuve technique", "Ontologie et graphe"])

# ################################################################## VUE ANALYSTE
def vue_analyste():
    if analyse is None:
        st.info("Aucune analyse pour cette entreprise. Lancez l'analyse complète.")
        return

    if not controle:
        st.info("Cette analyse vient de l'ancienne version du pipeline (aucun "
                "contrôle enregistré) : relancez l'analyse complète.")
    elif controle.get("verdict") != "VALIDÉ":
        st.error("Cette analyse a été refusée par le contrôleur indépendant : "
                 "elle n'est pas publiable. Détail dans l'onglet « Preuve technique ».")

    # ------------------------------------------------ Décision
    with st.container(border=True):
        st.subheader("Décision")
        a = analyse
        c1, c2, c3 = st.columns(3)
        c1.metric(f"Cours (relevé du {date_fr(a.get('releve_le'), heure=False)})",
                  f"{fr(a['prix_marche'])} EUR")
        c2.metric("Valeur estimée", f"{fr(a['valeur_par_action'])} EUR")
        c3.metric("Potentiel", f"{a['ecart_pct']:+.1f} %".replace(".", ","))
        libelles = {"sous-évaluée": (st.success, "titre sous-évalué"),
                    "surévaluée": (st.error, "titre surévalué")}
        cle = ("sous-évaluée" if "sous" in a["verdict"] else
               "surévaluée" if "sur" in a["verdict"] else a["verdict"])
        afficher, texte = libelles.get(cle, (st.warning, "titre à son juste prix"))
        afficher(f"Verdict : {texte}")
        st.caption("Mode : agent ReAct (le modèle a choisi ses outils, le code a "
                   "borné et vérifié chaque appel)" if a.get("mode") == "react"
                   else "Mode : workflow fixe (le code enchaîne les étapes)")
        st.caption("Seuils provisoires : sous-évaluée au-delà de +10 %, "
                   "surévaluée en deçà de −10 % (à calibrer).")
        st.markdown(
            f"**Calcul** : P/B justifié = (ROE − g) / (COE − g) = "
            f"({pct(a['roe'])} − {pct(a['g'])}) / ({pct(a['cout_des_fonds_propres'])} "
            f"− {pct(a['g'])}) = **{fr(a['pb_juste'])}** ; "
            f"{fr(a['pb_juste'])} × {fr(a['bvps'])} EUR = **{fr(a['valeur_par_action'])} EUR**")

        # Fraîcheur : l'analyse a-t-elle utilisé le relevé actuel ?
        prix_actuel = next((c["valeur"] for c in source.get("marche", [])
                            if c["metrique"] == "prix"), None)
        releve_actuel = next((c.get("collecte_le") for c in source.get("marche", [])
                              if c["metrique"] == "prix"), None)
        if releve_actuel and releve_actuel != a.get("releve_le"):
            st.warning(f"Un relevé plus récent existe ({date_fr(releve_actuel)}, "
                       f"cours {fr(prix_actuel)} EUR) : relancez l'analyse.")
        elif a.get("releve_le") and \
                (datetime.now() - datetime.fromisoformat(a["releve_le"])).days >= 1:
            st.warning("Le relevé de marché a plus d'un jour : relancez l'analyse "
                       "avec collecte pour un cours à jour.")

    # ------------------------------------------------ Croisement des sources
    if croisement.get("statut") in ("CONCORDANT", "ECART"):
        with st.container(border=True):
            st.subheader("Croisement des sources")
            x = croisement
            st.dataframe([
                {"Chiffre": "ROE", "yfinance (12 mois)": pct(x["roe_marche"]),
                 f"Comptes réglementaires {x['exercice']}": pct(x["roe_xbrl"]),
                 "Écart": f"{fr(x['ecart_roe_pts'])} pt"},
                {"Chiffre": "Valeur comptable par action", "yfinance (12 mois)":
                 f"{fr(x['bvps_marche'], 3)} EUR",
                 f"Comptes réglementaires {x['exercice']}":
                 f"{fr(x['bvps_xbrl'], 3)} EUR" if x.get("bvps_xbrl") else "n/d",
                 "Écart": f"{fr(x['ecart_bvps_pct'])} %"
                 if x.get("ecart_bvps_pct") is not None else "n/d"},
            ], hide_index=True)
            if x["statut"] == "ECART":
                st.warning(f"Les deux sources divergent. Avec le ROE réglementaire, la "
                           f"valeur serait de **{fr(x['valeur_avec_roe_xbrl'])} EUR** au "
                           f"lieu de {fr(analyse['valeur_par_action'])} EUR : à arbitrer "
                           f"par l'analyste.")
            else:
                st.success("Les deux sources concordent.")
            expl = x.get("explication") or {}
            if expl.get("phrases"):
                with st.expander("Pourquoi cet écart ? (explication par les définitions)"):
                    for phrase in expl["phrases"]:
                        st.markdown(f"- {phrase}")
                    st.dataframe([{"Point de définition": d["axe"],
                                   "yfinance": str(d["a"]),
                                   "Comptes réglementaires": str(d["b"])}
                                  for d in expl.get("differences", [])], hide_index=True)
            elif expl.get("erreur"):
                st.caption(expl["erreur"])
            depot = x.get("depot") or {}
            st.caption(f"{x['definitions']} Dépôt SEC {depot.get('formulaire', '')} "
                       f"{depot.get('accession', '')} du {depot.get('depose_le', '')}.")
    elif croisement:
        st.info(f"Croisement des sources non vérifiable : {croisement.get('raison')}.")

    # ------------------------------------------------ Note
    with st.container(border=True):
        st.subheader("Note d'analyse")
        ok, info, note_md = rendre_note(ticker)
        if ok:
            st.caption(f"Texte : {info}. Chaque chiffre provient de ce calcul.")
            st.markdown(note_md)
        else:
            st.warning(f"Note non affichée : {info}. Une note n'est montrée que si "
                       f"elle appartient à ce calcul validé.")

    # ------------------------------------------------ Hypothèses
    with st.container(border=True):
        st.subheader("Hypothèses de valorisation")
        h = analyse.get("hypotheses_mediane", {})
        st.dataframe([{"Hypothèse": HYPOTHESES[k][0],
                       "Valeur": fr(v) if k == "beta" else pct(v),
                       "Origine": HYPOTHESES[k][1]}
                      for k, v in h.items() if k in HYPOTHESES], hide_index=True)
        if analyse.get("mode") == "react":
            st.caption(f"Coût des fonds propres = taux sans risque + bêta × prime = "
                       f"{pct(analyse['cout_des_fonds_propres'])}. Ces hypothèses ont été "
                       f"choisies par l'agent lui-même, après lecture des données ; le code "
                       f"a imposé les bornes. Le détail des appels est dans « Preuve "
                       f"technique », rubrique « Trace de l'agent ».")
        else:
            st.caption(f"Coût des fonds propres = taux sans risque + bêta × prime = "
                       f"{pct(analyse['cout_des_fonds_propres'])}. Le modèle fait "
                       f"{analyse.get('n_propositions', 3)} propositions ; la proposition "
                       f"de valeur médiane est retenue.")
        distribution = 1 - analyse["g"] / analyse["roe"]
        st.markdown(f"**Contrôle métier** — g = ROE × taux de rétention : avec ROE "
                    f"{pct(analyse['roe'])} et g {pct(analyse['g'])}, le modèle "
                    f"suppose une distribution de **{pct(distribution, 1)}** du "
                    f"résultat, à confronter au taux réel de la banque.")

    # ------------------------------------------------ Sensibilité
    with st.container(border=True):
        st.subheader("Sensibilité de la valeur")
        k0, r0, g, b = (analyse["cout_des_fonds_propres"], analyse["roe"],
                        analyse["g"], analyse["bvps"])
        grille = []
        for r in (r0 - 0.01, r0, r0 + 0.01):
            ligne = {"ROE": pct(r)}
            for k in (k0 - 0.005, k0, k0 + 0.005):
                ligne[f"COE {pct(k)}"] = (fr(b * (r - g) / (k - g)) if k - g >= 0.02
                                          else "refusé")
            grille.append(ligne)
        st.dataframe(grille, hide_index=True)
        st.caption("Valeur par action (EUR) pour un coût des fonds propres à "
                   "±50 points de base et un ROE à ±1 point.")


with tab_note:
    vue_analyste()

# ################################################################## VUE TECHNIQUE
with tab_preuve:
    chemin_j = journal_analyse(ticker)
    evenements, _ = lire_journal(chemin_j)
    evaluation = (lire_json(os.path.join(
        BASE, "benchmark", f"eval_agent_{ticker.replace('.', '_')}.json")) or {}).get("stats")
    duel = lire_json(os.path.join(BASE, "benchmark", "resultats_duel.json"))
    systeme = lire_json(os.path.join(BASE, "benchmark", "resultats_systeme.json"))

    # ------------------------------------------------ Synthèse
    with st.container(border=True):
        st.subheader("Synthèse")
        kpis = [("Contrôles réussis", f"{controle.get('controles_effectues', 0) - controle.get('ecarts_detectes', 0)}"
                 f" / {controle.get('controles_effectues', 0)}")] if controle else []
        if analyse:
            kpis.append(("Mode", "Agent ReAct" if analyse.get("mode") == "react"
                         else "Workflow fixe"))
        if evenements and duree(evenements):
            kpis.append(("Durée de l'analyse", duree(evenements)))
        if evaluation:
            kpis.append(("Stabilité du verdict", f"{evaluation['stabilite_verdict_pct']:.0f} %"))
        if systeme:
            kpis.append(("Benchmark", f"{systeme['justes']} / {systeme['questions']}"))
        for col, (lib, val) in zip(st.columns(max(len(kpis), 1)), kpis):
            col.metric(lib, val)

    # ------------------------------------------------ Contrôleur
    if controle:
        with st.container(border=True):
            st.subheader("Contrôle indépendant")
            st.dataframe([{"Contrôle": d["controle"], "Statut": d["statut"],
                           "Détail": d["detail"]} for d in controle.get("details", [])],
                         hide_index=True)
            st.caption("Le contrôleur repart des données et des hypothèses, refait "
                       "chaque calcul et compare au relevé de marché. Un seul écart "
                       "suffit à refuser l'analyse.")
        regles = controle.get("regles_ontologie") or []
        if regles:
            with st.container(border=True):
                st.subheader("Règles de cohérence des données")
                st.dataframe([{"Règle": r["regle"], "Statut": r["statut"],
                               "Détail": r["detail"]} for r in regles], hide_index=True)
                st.caption("Non bloquant : une ALERTE signale une incohérence à "
                           "examiner, NON_VERIFIABLE signifie qu'une donnée manque.")

    # ------------------------------------------------ Trace de l'agent ReAct
    appels_react = [e for e in evenements if e.get("type") == "react_outil"
                    and isinstance(e.get("contenu"), dict)]
    if appels_react:
        with st.container(border=True):
            st.subheader("Trace de l'agent (ReAct)")
            st.dataframe([{
                "Tour": c["contenu"].get("tour"),
                "Outil choisi par le modèle": c["contenu"].get("nom"),
                "Arguments": ", ".join(f"{k}={v}" for k, v in
                                       (c["contenu"].get("arguments") or {}).items()),
                "Décision du code": "accepté" if c["contenu"].get("ok") else
                    "refusé : " + str((c["contenu"].get("reponse") or {}).get("erreur", "")),
            } for c in appels_react], hide_index=True)
            relances = sum(1 for e in evenements if e.get("type") == "react_relance")
            st.caption("L'agent enchaîne lui-même les étapes (collecte, lecture, calcul, "
                       "enregistrement, contrôle, note). Le code n'autorise que ces outils, "
                       "impose l'ordre minimal (pas de note sans contrôle VALIDÉ), les bornes "
                       "des hypothèses et les données réelles ; le contrôleur indépendant "
                       "refait le calcul." + (f" Relances nécessaires : {relances}." if relances else ""))

    # ------------------------------------------------ Journal
    with st.container(border=True):
        st.subheader("Journal d'exécution")
        if not evenements:
            st.info("Aucun journal pour cette entreprise.")
        else:
            i, numero = 0, 0
            while i < len(evenements):
                n = 1
                while i + n < len(evenements) and \
                        evenements[i + n].get("type") == evenements[i].get("type") \
                        and not str(evenements[i].get("type")).startswith("react_"):
                    n += 1
                numero += 1
                afficher_evenement(st, numero, evenements[i], n)
                i += n
            st.caption("Journal horodaté, écrit en ajout seul au moment de chaque étape.")
            with st.expander("Journal brut (JSON)", expanded=False):
                st.json(evenements)

    # ------------------------------------------------ Propositions
    if analyse:
        with st.container(border=True):
            st.subheader("Hypothèses retenues et reproductibilité")
            vals = analyse.get("valeurs_propositions") or []
            if analyse.get("mode") == "react":
                st.markdown(f"**Valeur retenue** : **{fr(analyse['valeur_par_action'])} EUR**, "
                            f"obtenue avec le jeu d'hypothèses choisi par l'agent lors de ce "
                            f"lancement. L'agent choisit ses hypothèses : la valeur peut varier "
                            f"d'un lancement à l'autre (voir « Suivi de la qualité »).")
            elif vals:
                st.markdown(f"**Valeurs des propositions acceptées** : "
                            f"{', '.join(fr(v) for v in vals)} EUR — valeur retenue "
                            f"(médiane) : **{fr(analyse['valeur_par_action'])} EUR**.")
            st.markdown(f"**Identifiant de calcul** : `{analyse.get('empreinte')}` "
                        f"— mêmes données et mêmes hypothèses, même identifiant.")
            with st.expander("Analyse brute (JSON)", expanded=False):
                st.json(analyse)

    # ------------------------------------------------ Qualité
    with st.container(border=True):
        st.subheader("Suivi de la qualité")
        if evaluation:
            e1, e2, e3 = st.columns(3)
            e1.metric("Exécutions complètes", f"{evaluation['completes']} / {evaluation['runs']}")
            e2.metric("Stabilité du verdict", f"{evaluation['stabilite_verdict_pct']:.0f} %")
            e3.metric("Plage des valeurs", f"{fr(evaluation['valeur_min'])} – "
                                           f"{fr(evaluation['valeur_max'])} EUR")
            bornes_beta = ""
            if evaluation.get("beta_min") is not None:
                bornes_beta = (f" Bêta choisis par l'agent : {fr(evaluation['beta_min'])} à "
                               f"{fr(evaluation['beta_max'])}.")
            st.caption(f"{evaluation['runs']} exécutions sur les mêmes données : "
                       f"mesure la stabilité du jugement du modèle.{bornes_beta} "
                       f"Pour actualiser : python benchmark\\evaluer_agent.py {ticker} 5")
        else:
            st.info("Aucune évaluation. Lancez : python benchmark\\evaluer_agent.py "
                    f"{ticker} 5")
        if duel and systeme:
            st.markdown("**Benchmark questions-réponses (données réglementaires)**")
            d1, d2, d3 = st.columns(3)
            d1.metric("Questions", systeme["questions"])
            d2.metric("Système (base + code)", f"{systeme['justes']} / {systeme['questions']}")
            d3.metric("Modèle seul", f"{duel['bonnes_reponses']} / {duel['questions_evaluees']}")
            st.caption(f"Le modèle seul donne le bon ordre de grandeur dans "
                       f"{fr(duel['ordre_grandeur_pct'], 1)} % des cas, mais 0 réponse "
                       f"exacte. Le système répond par lecture de la base, sans LLM : ce "
                       f"test mesure l'exactitude des données, pas le raisonnement, et "
                       f"ses questions sont générées depuis la même base.")

    # ------------------------------------------------ Base réglementaire
    with st.container(border=True):
        st.subheader("Base réglementaire (XBRL, SEC)")
        db = os.path.join(BASE, "data", "graphe.db")
        if not os.path.isfile(db):
            st.info("Base réglementaire absente.")
        else:
            con = sqlite3.connect(db)
            faits = []
            for nom, props in con.execute(
                    "SELECT nom, props FROM nodes WHERE type='fait' AND nom LIKE ?",
                    (f"{ticker}|%",)):
                p = json.loads(props or "{}")
                faits.append({"Métrique": p.get("metrique"), "Période": p.get("periode"),
                              "Valeur (M EUR)": fr(p.get("valeur", 0) / 1e6, 0)})
            depots = set()
            for (props,) in con.execute("SELECT props FROM nodes WHERE type='document'"):
                m = re.search(rf"{re.escape(ticker)}/[^/]+/([^/]+)/([0-9-]+)/depose-le-(\S+)",
                              json.loads(props or "{}").get("source", ""))
                if m:
                    depots.add((m.group(3), m.group(1), m.group(2)))
            con.close()

            def cle_periode(f):
                chiffres = re.sub(r"\D", "", str(f["Période"]))
                return chiffres.ljust(8, "9")      # FY2025 -> 20259999 (fin d'exercice)
            faits.sort(key=cle_periode, reverse=True)
            st.dataframe(faits[:20], hide_index=True)
            st.markdown("**Derniers dépôts** : " + " ; ".join(
                f"{f} {a} du {d}" for d, f, a in sorted(depots, reverse=True)[:5]))
            st.caption("Faits importés sans intervention humaine. Ils servent au "
                       "croisement des sources (contrôleur) et au benchmark.")

with tab_onto:
    onglet_ontologie.afficher(BASE, ticker)
