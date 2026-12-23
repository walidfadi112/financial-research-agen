"""
agent_orchestre.py - L'AGENT ORCHESTRE TOUT LE PARCOURS (boucle ReAct + tool calling).

    python scripts\\agent.py SAN.MC                  (agent.py appelle ce module)
    python scripts\\agent.py SAN.MC --sans-collecte  reutilise le dernier releve
    python scripts\\agent.py SAN.MC --sans-note      pas de redaction

Le LLM recoit UN objectif ("Valorise SAN.MC et publie une note verifiee") et la
liste des outils : collecter_donnees, lire_donnees_marche, consulter_graphe,
calculer_residu, enregistrer_analyse, controler_analyse, rediger_note.
C'est LUI qui choisit l'ordre et qui decide quand il a fini.

LE CODE GARDE LE DERNIER MOT (le LLM ne peut pas contourner) :
  1. seuls ces outils existent ; le ticker est impose par le code
  2. ordre minimal impose : pas de calcul avant la lecture des donnees, pas
     d'enregistrement avant un calcul accepte, pas de controle avant
     l'enregistrement, pas de note sans controle VALIDE
  3. BVPS et ROE sont injectes depuis les donnees (le LLM ne les tape jamais)
  4. bornes des hypotheses (rf, beta, erp, g) verifiees par le code
  5. l'analyse enregistree est construite par le CODE depuis le calcul du moteur
  6. le controleur independant refait tous les calculs ; la note n'a que des
     chiffres inseres par le code
  7. au plus MAX_TOURS tours ; si l'agent n'aboutit pas, rien n'est publie
"""
import os
import sys
import json
import requests

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
sys.path.insert(0, os.path.join(BASE, "harness"))

from tools import appeler
from scratchpad import Scratchpad
from fingerprint import fingerprint
from graphe_tools import metriques_absentes
from redacteur import rediger
import agent_react
from agent_react import (BORNES, MODELE, SEUIL_VERDICT, JournalExterne,
                         lire_arguments, poser_au_llm, resume)

CLES = ["rf", "beta", "erp", "g"]
MAX_TOURS = 14
MAX_RELANCES = 3
OUTILS = ["collecter_donnees", "lire_donnees_marche", "consulter_graphe",
          "calculer_residu", "enregistrer_analyse", "controler_analyse", "rediger_note"]

SYSTEME = (
    "Tu es un analyste financier senior et tu diriges toute l'analyse avec les outils fournis. "
    "Procedure : "
    "1) collecter_donnees (si elle est disponible). "
    "2) lire_donnees_marche. "
    "3) consulter_graphe : pour savoir quelles donnees officielles manquent (facultatif). "
    "4) choisis 4 hypotheses en decimal : rf (taux sans risque), beta, erp (prime de risque), "
    "g (croissance terminale). Bornes : rf entre 0.01 et 0.05 ; beta entre 0.5 et 1.8 ; "
    "erp entre 0.04 et 0.07 ; g entre 0.01 et 0.04. Appelle calculer_residu avec ces 4 "
    "hypotheses seulement. Si le moteur refuse, lis la raison, corrige et recommence. "
    "5) enregistrer_analyse. "
    "6) controler_analyse. Si le verdict est REFUSE, lis les ecarts, corrige tes hypotheses, "
    "refais calculer_residu, enregistrer_analyse puis controler_analyse (2 corrections au plus). "
    "7) rediger_note, seulement si le controle est VALIDE. "
    "8) quand tout est termine, reponds en 2 phrases maximum, sans appeler d'outil. "
    "Tu n'ecris jamais de valeur par action toi-meme. "
    "IMPORTANT : tu AGIS en appelant les outils. Ne decris jamais tes intentions dans un texte "
    "avant d'avoir appele l'outil."
)


def _fn(nom, description, proprietes=None):
    proprietes = proprietes or {}
    return {"type": "function", "function": {
        "name": nom, "description": description,
        "parameters": {"type": "object", "properties": proprietes,
                       "required": list(proprietes)}}}


def schemas():
    nombre = {"type": "number"}
    return [
        _fn("collecter_donnees", "Telecharge les donnees de marche de l'entreprise (yfinance)."),
        _fn("lire_donnees_marche", "Lit le ROE, la valeur comptable par action (BVPS) et le cours."),
        _fn("consulter_graphe", "Liste les donnees officielles (SEC) absentes du graphe de connaissance."),
        _fn("calculer_residu", "Valorise une banque par P/B justifie (revenu residuel). Refuse avec "
            "la raison si les hypotheses sont economiquement inacceptables.",
            {"rf": nombre, "beta": nombre, "erp": nombre, "g": nombre}),
        _fn("enregistrer_analyse", "Enregistre l'analyse a partir du dernier calcul accepte."),
        _fn("controler_analyse", "Controleur independant : refait tous les calculs. VALIDE ou REFUSE."),
        _fn("rediger_note", "Redige la note de l'analyste. Refuse tant que le controle n'est pas VALIDE."),
    ]


def ok(res):
    return {"ok": True, "resultat": res}


def ko(raison):
    return {"ok": False, "erreur": raison}


def outil(nom, **arguments):
    rep = appeler(nom, arguments)
    if not rep["ok"]:
        raise ValueError(rep["erreur"])
    return rep["resultat"]


def date_releve(ticker):
    chemin = os.path.join(BASE, "data", f"{ticker.replace('.', '_')}.json")
    with open(chemin, encoding="utf-8") as f:
        donnees = json.load(f)
    for c in donnees.get("marche", []):
        if c.get("metrique") == "prix":
            return c.get("collecte_le")
    return None


def chemin_analyse(ticker):
    return os.path.join(BASE, "data", f"{ticker.replace('.', '_')}_analyse.json")


def ecrire_analyse(etat):
    with open(chemin_analyse(etat["ticker"]), "w", encoding="utf-8") as f:
        json.dump(etat["analyse"], f, ensure_ascii=False, indent=2)


# ------------------------------------------------------------ les outils (avec preconditions)
def executer_outil(nom, args, etat, journal):
    t = etat["ticker"]
    if nom not in OUTILS:
        return ko(f"outil non autorise : '{nom}'. Autorises : {OUTILS}")

    if nom == "collecter_donnees":
        if not etat["collecte_demandee"]:
            return ko("collecte desactivee pour ce run : le dernier releve est deja charge. "
                      "Passe a lire_donnees_marche.")
        if etat["collecte_faite"]:
            return ko("collecte deja faite.")
        try:
            from fetch_data import collecter          # yfinance seulement si besoin
            collecter(t)
        except Exception as e:
            journal.journaliser("collecte_echec", {"erreur": str(e)})
            etat["arret"] = f"collecte impossible ({e}). Relancer avec --sans-collecte."
            return ko(f"collecte impossible : {e}")
        etat["collecte_faite"] = True
        etat["releve_le"] = date_releve(t)
        journal.journaliser("collecte", {"source": "yfinance", "releve_le": etat["releve_le"]})
        return ok({"releve_le": etat["releve_le"]})

    if nom == "lire_donnees_marche":
        if not etat["collecte_faite"]:
            return ko("appelle d'abord collecter_donnees.")
        d = outil("lire_donnees_marche", ticker=t)
        manquants = [k for k in ("roe", "bvps", "prix") if d.get(k) is None]
        if manquants:
            journal.journaliser("donnees_manquantes", {"manquants": manquants})
            etat["arret"] = f"donnees manquantes {manquants} pour {t}."
            return ko(f"donnees manquantes : {manquants}")
        etat["donnees"] = d
        journal.journaliser("donnees", {"roe": d["roe"], "bvps": d["bvps"], "prix": d["prix"]})
        return ok(d)

    if nom == "consulter_graphe":
        absentes = metriques_absentes(t) or []
        journal.journaliser("graphe_absents", {"absentes": absentes})
        return ok({"metriques_absentes": absentes})

    if nom == "calculer_residu":
        rep = agent_react.executer_outil("calculer_residu", args, etat)   # bornes, donnees imposees
        if rep["ok"]:
            etat["analyse_a_jour"] = False
            etat["controle"] = None
            journal.journaliser("moteur_accepte", {"valeur": rep["resultat"]["valeur_par_action"],
                                                   "acceptees": 1, "refusees": 0, "mode": "react"})
        return rep

    if nom == "enregistrer_analyse":
        if "calcul" not in etat:
            return ko("aucun calcul accepte : appelle d'abord calculer_residu.")
        d = etat["donnees"]
        calc = etat["calcul"]
        hypo = {k: calc["arguments"][k] for k in CLES}
        r = dict(calc["resultat"])
        valeur = r["valeur_par_action"]
        prix = d["prix"]
        ecart = round((valeur - prix) / prix * 100, 2)
        r.update({"valeurs_propositions": [valeur], "valeur_min": valeur, "valeur_max": valeur,
                  "n_propositions": 1, "hypotheses_mediane": hypo, "ecart_pct": ecart,
                  "verdict": ("sous-évaluée" if ecart > 10 else
                              "surévaluée" if ecart < -10 else "juste prix"),
                  "prix_marche": prix, "releve_le": etat["releve_le"],
                  "modele": MODELE, "mode": "react", "orchestrateur": True})
        r["empreinte"] = fingerprint({"ticker": t, "bvps": d["bvps"], "roe": d["roe"],
                                      "prix": prix, "releve_le": etat["releve_le"],
                                      "hypotheses": hypo, "n_propositions": 1, "mode": "react"})
        etat["analyse"] = r
        ecrire_analyse(etat)
        etat["analyse_a_jour"] = True
        etat["controle"] = None
        journal.journaliser("analyse_ecrite", {"chemin": chemin_analyse(t)})
        return ok({"valeur_par_action": valeur, "ecart_pct": ecart, "verdict": r["verdict"]})

    if nom == "controler_analyse":
        if not etat.get("analyse_a_jour"):
            return ko("aucune analyse a jour : appelle enregistrer_analyse apres calculer_residu.")
        try:
            c = outil("controler_analyse", ticker=t)
        except ValueError as e:
            c = {"verdict": "REFUSÉ", "erreur": str(e), "details": []}
        etat["analyse"]["controle"] = c
        ecrire_analyse(etat)
        etat["controle"] = c
        valide = c.get("verdict") == "VALIDÉ"
        journal.journaliser("controleur_valide" if valide else "controleur_refuse",
                            {"ecarts": c.get("ecarts_detectes"),
                             "croisement": (c.get("croisement_sources") or {}).get("statut")})
        ecarts = [{"controle": d["controle"], "detail": d["detail"]}
                  for d in c.get("details", []) if d.get("statut") != "OK"]
        return ok({"verdict": "VALIDE" if valide else "REFUSE",
                   "controles": c.get("controles_effectues"),
                   "ecarts": c.get("ecarts_detectes"), "details_des_ecarts": ecarts,
                   "erreur": c.get("erreur")})

    if nom == "rediger_note":
        if not etat["note_demandee"]:
            return ko("note non demandee pour ce run : ne l'appelle pas.")
        if etat.get("note_ecrite"):
            return ko("note deja ecrite.")
        c = etat.get("controle")
        if not etat.get("analyse_a_jour") or not c:
            return ko("appelle d'abord controler_analyse sur l'analyse enregistree.")
        if c.get("verdict") != "VALIDÉ":
            return ko("controle REFUSE : aucune note ne peut etre redigee.")
        rediger(t, journal)
        etat["note_ecrite"] = True
        return ok({"note": "ecrite et verifiee par le code"})


def restant(etat):
    """Ce qu'il reste a faire pour que le run soit complet (liste de noms d'outils)."""
    r = []
    if not etat["collecte_faite"]:
        r.append("collecter_donnees")
    if not etat.get("donnees"):
        r.append("lire_donnees_marche")
    if "calcul" not in etat:
        r.append("calculer_residu")
    if not etat.get("analyse_a_jour"):
        r.append("enregistrer_analyse")
    if not etat.get("controle"):
        r.append("controler_analyse")
    elif etat["controle"].get("verdict") == "VALIDÉ" and etat["note_demandee"] \
            and not etat.get("note_ecrite"):
        r.append("rediger_note")
    return r


def boucle(ticker, journal, collecte, note):
    etat = {"ticker": ticker, "collecte_demandee": collecte, "collecte_faite": not collecte,
            "note_demandee": note}
    if not collecte:
        etat["releve_le"] = date_releve(ticker)
        journal.journaliser("releve_existant", {"source": "yfinance", "releve_le": etat["releve_le"]})
    pad = JournalExterne(journal)
    sch = schemas()
    demande = f"Valorise {ticker} et publie une note verifiee."
    if not collecte:
        demande += " La collecte est desactivee : le dernier releve est deja charge, ne l'appelle pas."
    if not note:
        demande += " La note n'est pas demandee : n'appelle pas rediger_note."
    messages = [{"role": "system", "content": SYSTEME}, {"role": "user", "content": demande}]
    relances = 0
    for tour in range(1, MAX_TOURS + 1):
        msg = poser_au_llm(messages, sch)
        appels = msg.get("tool_calls") or []
        texte = (msg.get("content") or "").strip()
        pad.ecrire("llm", {"tour": tour, "texte": texte, "appels": appels})
        if texte and appels:
            print(f"[tour {tour}] PENSEE       {texte[:200]}")
        if not appels:
            manque = restant(etat)
            refuse = etat.get("controle") and etat["controle"].get("verdict") != "VALIDÉ"
            if not manque or refuse or etat.get("arret"):
                return etat, texte, tour
            if relances < MAX_RELANCES:
                relances += 1
                print(f"[tour {tour}] RELANCE      il reste : {manque} ({relances}/{MAX_RELANCES})")
                pad.ecrire("relance", {"tour": tour, "texte": texte, "reste": manque})
                messages.append({"role": "assistant", "content": texte})
                messages.append({"role": "user", "content":
                    f"Le parcours n'est pas termine. Il reste : {manque}. "
                    "Appelle MAINTENANT l'outil suivant. Ne reponds pas par du texte."})
                continue
            return etat, texte, tour
        messages.append({"role": "assistant", "content": texte, "tool_calls": appels})
        for a in appels:
            nom = (a.get("function") or {}).get("name")
            args = lire_arguments(a)
            print(f"[tour {tour}] ACTION       {nom}({json.dumps(args, ensure_ascii=True)})")
            rep = executer_outil(nom, args, etat, journal)
            print(f"[tour {tour}] OBSERVATION  {resume(rep)}")
            pad.ecrire("outil", {"tour": tour, "nom": nom, "arguments": args,
                                 "ok": rep["ok"], "reponse": rep})
            messages.append({"role": "tool", "tool_name": nom,
                             "content": json.dumps(rep, ensure_ascii=False, default=str)})
        if etat.get("arret"):
            return etat, None, tour
    return etat, None, MAX_TOURS


def executer(ticker, collecte=True, rediger_note=True):
    journal = Scratchpad(ticker)
    journal.journaliser("run_debut", {"ticker": ticker, "modele": MODELE, "collecte": collecte,
                                      "mode": "react", "orchestrateur": True})
    try:
        etat, _texte, tours = boucle(ticker, journal, collecte, rediger_note)
    except requests.RequestException as e:
        journal.journaliser("llm_injoignable", {"erreur": str(e)[:200]})
        print("ARRET : le modele local est injoignable (lancer Ollama : ollama serve).")
        return None
    except RuntimeError as e:
        journal.journaliser("llm_injoignable", {"erreur": str(e)[:200]})
        print(f"ARRET : {e}")
        return None
    if etat.get("arret"):
        print(f"ARRET : {etat['arret']}")
        return None
    manque = restant(etat)
    controle = etat.get("controle")
    complet = bool(etat.get("analyse_a_jour") and controle)
    if not complet:
        journal.journaliser("alerte_humaine", {"raison": "parcours incomplet", "reste": manque,
                                               "tours": tours})
        print(f"ALERTE HUMAINE : l'agent n'a pas termine le parcours (reste : {manque}). "
              "Rien n'est publie.")
        return None
    resultat = etat["analyse"]
    if controle.get("verdict") != "VALIDÉ":
        journal.journaliser("redaction_annulee", {"raison": "controle refuse"})
        print("ANALYSE REFUSEE PAR LE CONTROLEUR : aucune note publiee.")
    elif rediger_note and not etat.get("note_ecrite"):
        journal.journaliser("alerte_humaine", {"raison": "note non redigee par l'agent",
                                               "reste": ["rediger_note"]})
        print("NOTE NON REDIGEE : l'agent n'a pas appele rediger_note.")
    journal.journaliser("run_fin", {"verdict_final": resultat["verdict"],
                                    "valeur": resultat["valeur_par_action"], "tours": tours})
    return resultat
