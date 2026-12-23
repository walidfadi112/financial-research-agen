"""
agent_react.py - AGENT AUTONOME : boucle ReAct + tool calling (Ollama).

    python scripts\\agent_react.py SAN.MC

Difference avec agent.py (workflow fixe) : ici le LLM DECIDE LUI-MEME quel outil
appeler, dans quel ordre et quand s'arreter. Boucle ReAct :
    raisonner -> agir (appel d'outil) -> observer le resultat -> recommencer.

GARDE-FOUS GARDES EN CODE (le LLM n'a jamais le dernier mot) :
  1. seuls 2 outils sont proposes (lecture + calcul) : aucune ecriture possible
  2. au plus MAX_TOURS tours
  3. le ticker, le BVPS et le ROE sont IMPOSES par le code : le LLM ne tape
     aucun chiffre de donnee
  4. les bornes des hypotheses (rf, beta, erp, g) sont verifiees par le code
  5. recalcul independant a la fin ; tous les chiffres affiches viennent du moteur

Ne modifie ni data/, ni agent.py. Ecrit seulement scratchpad/REACT_*.jsonl.
"""
import os
import sys
import json
import datetime
import requests

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except AttributeError:
    pass

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
sys.path.insert(0, os.path.join(BASE, "harness"))

from tools import REGISTRE, appeler          # le registre d'outils (harness/tools.py)
from calculer import calculer_residu         # pour le recalcul independant

URL_OLLAMA = "http://localhost:11434/api/chat"
MODELE = "qwen2.5:7b"
MAX_TOURS = 6
MAX_RELANCES = 2          # relances si le LLM decrit au lieu d'appeler l'outil
OUTILS_AUTORISES = ["lire_donnees_marche", "calculer_residu"]
TYPES_JSON = {"str": "string", "float": "number", "int": "integer"}
BORNES = {"rf": (0.01, 0.05), "beta": (0.5, 1.8), "erp": (0.04, 0.07), "g": (0.01, 0.04)}
SEUIL_VERDICT = 10.0        # meme seuil que agent.py (en %)

SYSTEME = (
    "Tu es un analyste financier senior. Tu valorises une banque avec les outils fournis. "
    "Procedure : "
    "1) appelle lire_donnees_marche pour le ticker demande. "
    "2) choisis 4 hypotheses en decimal : rf (taux sans risque), beta, erp (prime de risque), "
    "g (croissance terminale). Bornes : rf entre 0.01 et 0.05 ; beta entre 0.5 et 1.8 ; "
    "erp entre 0.04 et 0.07 ; g entre 0.01 et 0.04. "
    "3) appelle calculer_residu avec ces hypotheses (bvps et roe : les valeurs lues). "
    "4) si le moteur refuse, lis la raison, corrige tes hypotheses et recommence. "
    "5) quand le calcul est accepte, reponds en 2 phrases maximum pour justifier tes "
    "hypotheses, sans appeler d'autre outil. Tu n'ecris jamais de valeur par action toi-meme. "
    "IMPORTANT : tu AGIS en appelant les outils. Ne decris jamais tes hypotheses dans un "
    "texte avant d'avoir appele calculer_residu."
)

MESSAGE_RELANCE = (
    "Le moteur n'a encore accepte aucun calcul. Tu dois appeler MAINTENANT l'outil "
    "calculer_residu avec les arguments bvps, roe, rf, beta, erp, g. "
    "Ne reponds pas par du texte : appelle l'outil."
)


# ---------------------------------------------------------------- journal
class Journal:
    """Un fichier JSONL par run : scratchpad/REACT_{ticker}_{date}.jsonl.
    Le nom commence par REACT_ : l'interface (qui lit {ticker}_*.jsonl) ne le voit pas."""

    def __init__(self, ticker):
        t = datetime.datetime.now().isoformat(timespec="seconds").replace(":", "-")
        dossier = os.path.join(BASE, "scratchpad")
        os.makedirs(dossier, exist_ok=True)
        self.chemin = os.path.join(dossier, f"REACT_{ticker}_{t}.jsonl")

    def ecrire(self, type_evenement, contenu):
        ligne = {"t": datetime.datetime.now().isoformat(timespec="seconds"),
                 "type": type_evenement, "contenu": contenu}
        with open(self.chemin, "a", encoding="utf-8") as f:
            f.write(json.dumps(ligne, ensure_ascii=False, default=str) + "\n")


class JournalExterne:
    """Adaptateur : ecrit dans le Scratchpad du pipeline (agent.py), types prefixes 'react_'."""

    def __init__(self, scratchpad):
        self.scratchpad = scratchpad
        self.chemin = scratchpad.chemin

    def ecrire(self, type_evenement, contenu):
        self.scratchpad.journaliser("react_" + type_evenement, contenu)


# ---------------------------------------------------------------- outils
def schemas_outils():
    """Le registre (nom, description, arguments) au format 'tools' de l'API d'Ollama."""
    sortie = []
    for nom in OUTILS_AUTORISES:
        o = REGISTRE[nom]
        proprietes = {a: {"type": TYPES_JSON.get(t, "string")}
                      for a, t in o["arguments"].items()}
        sortie.append({"type": "function", "function": {
            "name": nom, "description": o["description"],
            "parameters": {"type": "object", "properties": proprietes,
                           "required": list(o["arguments"])}}})
    return sortie


def lire_arguments(appel):
    """Arguments d'un appel d'outil demande par le LLM (dict, ou texte JSON)."""
    args = (appel.get("function") or {}).get("arguments", {})
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = {}
    return args if isinstance(args, dict) else {}


def est_nombre(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def executer_outil(nom, args, etat):
    """Execute UN outil demande par le LLM, sous les garde-fous du code.
    Renvoie toujours {"ok": ..., "resultat"|"erreur": ...}."""
    if nom not in OUTILS_AUTORISES:
        return {"ok": False, "erreur": f"outil non autorise : '{nom}'. "
                                       f"Autorises : {OUTILS_AUTORISES}"}
    if nom == "lire_donnees_marche":
        rep = appeler(nom, {"ticker": etat["ticker"]})      # garde-fou 3 : ticker impose
        if rep["ok"]:
            etat["donnees"] = rep["resultat"]
        return rep

    # --- calculer_residu
    d = etat.get("donnees")
    if not d:
        return {"ok": False, "erreur": "appelle d'abord lire_donnees_marche"}
    if d.get("bvps") is None or d.get("roe") is None:
        return {"ok": False, "erreur": "BVPS ou ROE absent des donnees : calcul impossible"}
    hors = []
    for cle, (bas, haut) in BORNES.items():                  # garde-fou 4 : bornes
        v = args.get(cle)
        if not est_nombre(v) or not (bas <= v <= haut):
            hors.append(f"{cle}={v} (borne attendue : {bas} a {haut})")
    if hors:
        return {"ok": False, "erreur": "hypotheses hors bornes : " + " ; ".join(hors)}
    args_moteur = {"bvps": d["bvps"], "roe": d["roe"],        # garde-fou 3 : donnees imposees
                   **{cle: float(args[cle]) for cle in BORNES}}
    rep = appeler("calculer_residu", args_moteur)
    if rep["ok"]:
        etat["calcul"] = {"arguments": args_moteur, "resultat": rep["resultat"]}
    return rep


def resume(rep, n=170):
    texte = (json.dumps(rep["resultat"], ensure_ascii=True, default=str) if rep["ok"]
             else "REFUS : " + str(rep["erreur"]))
    return texte if len(texte) <= n else texte[:n] + "..."


# ---------------------------------------------------------------- le LLM
def poser_au_llm(messages, schemas):
    """Un tour de conversation avec le modele local, outils declares."""
    r = requests.post(URL_OLLAMA, json={
        "model": MODELE, "messages": messages, "tools": schemas,
        "stream": False, "options": {"temperature": 0}}, timeout=240)
    if r.status_code != 200:
        raise RuntimeError(f"Ollama a repondu {r.status_code} : {r.text[:300]}")
    return r.json()["message"]


# ---------------------------------------------------------------- la boucle ReAct
def boucle(ticker, journal):
    etat = {"ticker": ticker}
    schemas = schemas_outils()
    messages = [{"role": "system", "content": SYSTEME},
                {"role": "user", "content": f"Valorise {ticker}."}]
    relances = 0
    for tour in range(1, MAX_TOURS + 1):
        msg = poser_au_llm(messages, schemas)
        appels = msg.get("tool_calls") or []
        texte = (msg.get("content") or "").strip()
        journal.ecrire("llm", {"tour": tour, "texte": texte, "appels": appels})
        if texte and appels:
            print(f"[tour {tour}] PENSEE       {texte[:200]}")
        if not appels:                                       # le LLM s'arrete
            if "calcul" not in etat and relances < MAX_RELANCES:
                relances += 1                                # il a decrit au lieu d'agir
                print(f"[tour {tour}] RELANCE      pas d'appel d'outil ({relances}/{MAX_RELANCES})")
                journal.ecrire("relance", {"tour": tour, "texte": texte})
                messages.append({"role": "assistant", "content": texte})
                messages.append({"role": "user", "content": MESSAGE_RELANCE})
                continue
            return etat, texte, tour
        messages.append({"role": "assistant", "content": texte, "tool_calls": appels})
        for a in appels:
            nom = (a.get("function") or {}).get("name")
            args = lire_arguments(a)
            print(f"[tour {tour}] ACTION       {nom}({json.dumps(args, ensure_ascii=True)})")
            rep = executer_outil(nom, args, etat)
            print(f"[tour {tour}] OBSERVATION  {resume(rep)}")
            journal.ecrire("outil", {"tour": tour, "nom": nom, "arguments": args,
                                     "ok": rep["ok"], "reponse": rep})
            messages.append({"role": "tool", "tool_name": nom,
                             "content": json.dumps(rep, ensure_ascii=False, default=str)})
    return etat, None, MAX_TOURS                             # limite de tours atteinte


# ---------------------------------------------------------------- conclusion verifiee par le code
def lire_pipeline(ticker):
    """Analyse du pipeline fixe (agent.py), pour comparaison. Lecture seule."""
    chemin = os.path.join(BASE, "data", f"{ticker.replace('.', '_')}_analyse.json")
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def conclure(ticker, etat, texte_final, tours, journal):
    if "calcul" not in etat:
        print("\nARRET : aucun calcul valide. Le LLM n'a pas abouti en "
              f"{tours} tour(s) ; rien n'est publie.")
        journal.ecrire("arret", {"raison": "aucun calcul valide", "tours": tours})
        return 1
    calc = etat["calcul"]
    recalcul = calculer_residu(**calc["arguments"])          # garde-fou 5 : recalcul independant
    valeur = recalcul["valeur_par_action"]
    coherent = abs(valeur - calc["resultat"]["valeur_par_action"]) < 1e-9
    prix = (etat.get("donnees") or {}).get("prix")
    ecart = (valeur / prix - 1) * 100 if prix else None
    if ecart is None:
        verdict = "non calculable (prix absent)"
    elif ecart > SEUIL_VERDICT:
        verdict = "sous-evaluee"
    elif ecart < -SEUIL_VERDICT:
        verdict = "surevaluee"
    else:
        verdict = "dans la zone neutre (+/-10 %)"
    h = {k: calc["arguments"][k] for k in BORNES}
    pipeline = lire_pipeline(ticker)

    print("\n=== RESULTAT (chiffres du moteur, recalcules par le code) ===")
    print(f"Hypotheses choisies par le LLM : {h}")
    print(f"Valeur par action : {valeur:.2f}   prix : {prix}   "
          f"ecart : {ecart:+.1f} %   verdict : {verdict}" if ecart is not None
          else f"Valeur par action : {valeur:.2f}   verdict : {verdict}")
    print(f"Recalcul independant identique : {'OUI' if coherent else 'NON : ERREUR'}")
    print(f"Tours utilises : {tours} / {MAX_TOURS}")
    if pipeline:
        hp = {k: pipeline.get(k) for k in BORNES}
        print(f"Pipeline fixe (agent.py)       : valeur {pipeline.get('valeur_par_action')}   "
              f"hypotheses {hp}")
    if texte_final:
        print(f"Justification du LLM (texte NON verifie) : {texte_final}")
    journal.ecrire("conclusion", {"hypotheses": h, "valeur": valeur, "ecart_pct": ecart,
                                  "verdict": verdict, "coherent": coherent, "tours": tours})
    print(f"Journal : {journal.chemin}")
    return 0 if coherent else 2


def executer(ticker):
    journal = Journal(ticker)
    journal.ecrire("run_debut_react", {"ticker": ticker, "modele": MODELE,
                                       "max_tours": MAX_TOURS})
    try:
        etat, texte, tours = boucle(ticker, journal)
    except requests.exceptions.ConnectionError:
        print("ARRET : le modele local est injoignable (lancer Ollama : ollama serve).")
        return 1
    except RuntimeError as e:
        print(f"ARRET : {e}\nSi le message parle d'outils (tools), ce modele ne supporte "
              "peut-etre pas le tool calling : mettre Ollama a jour ou changer de modele.")
        return 1
    return conclure(ticker, etat, texte, tours, journal)


if __name__ == "__main__":
    sys.exit(executer(sys.argv[1] if len(sys.argv) > 1 else "SAN.MC"))
