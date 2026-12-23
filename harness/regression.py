"""
harness/regression.py v1.1 — NON-REGRESSION + EMPREINTES + COHERENCE.

Surveille par run :
- empreinte (inputs + prompts + modele + moteur) : "qu'est-ce qui a change ?"
- diff complet des grandeurs (champ par champ, tolerance 10%)
- ANOMALIE DE COHERENCE : memes chiffres mais verdict different ->
  la cause n'est PAS les donnees, c'est la logique de classification.

Gere la migration : les snapshots v1.0 (sans 'grandeurs') reinitialisent
la baseline au lieu de planter.
"""
import os
import sys
import json
import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTO_DIR = os.path.join(BASE, "data", "history")
os.makedirs(HISTO_DIR, exist_ok=True)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from prompts import VERSION as PROMPTS_VERSION
from fingerprint import fingerprint

MODELE = "qwen2.5:7b"
MOTEUR_VERSION = "1.0"
SEUIL_DERIVE = 0.10


def charger_analyse(ticker):
    chemin = os.path.join(BASE, "data", f"{ticker.replace('.', '_')}_analyse.json")
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def snapshot(ticker, analyse):
    """Resume du run : empreinte, inputs, grandeurs surveillees."""
    inputs = {"roe": analyse.get("roe"), "bvps": analyse.get("bvps"),
              "rf": analyse.get("rf"), "beta": analyse.get("beta"),
              "erp": analyse.get("erp"), "g": analyse.get("g"),
              "prix_marche": analyse.get("prix_marche")}
    return {
        "date": datetime.datetime.now().isoformat(timespec="seconds"),
        "ticker": ticker,
        "empreinte": fingerprint({
            "inputs": inputs,
            "prompts_version": PROMPTS_VERSION,
            "modele": MODELE,
            "moteur_version": MOTEUR_VERSION,
        }),
        "prompts_version": PROMPTS_VERSION,
        "modele": MODELE,
        "moteur_version": MOTEUR_VERSION,
        "inputs": inputs,
        "grandeurs": {
            "verdict": analyse.get("verdict"),
            "pb_juste": analyse.get("pb_juste"),
            "valeur_par_action": analyse.get("valeur_par_action"),
            "ecart_pct": analyse.get("ecart_pct"),
        },
    }


def charger_historique(ticker):
    chemin = os.path.join(HISTO_DIR, f"{ticker.replace('.', '_')}.json")
    if not os.path.exists(chemin):
        return []
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def sauvegarder_historique(ticker, historique):
    chemin = os.path.join(HISTO_DIR, f"{ticker.replace('.', '_')}.json")
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(historique, f, ensure_ascii=False, indent=2)


def ecart_relatif(a, b):
    if a is None or b is None or a == 0:
        return None
    return abs(b - a) / abs(a)


def diff_grandeurs(ancien, nouveau, seuil=SEUIL_DERIVE):
    """Compare chaque grandeur : derive > seuil (nombres) ou changement (textes)."""
    alertes = []
    for cle, b in nouveau.items():
        a = ancien.get(cle)
        if isinstance(b, (int, float)) and not isinstance(b, bool):
            d = ecart_relatif(a, b)
            if d is not None and d > seuil:
                alertes.append(f"ALERTE DERIVE {cle} : {a} -> {b} (+{d:.0%})")
        elif a != b:
            alertes.append(f"ALERTE CHANGE {cle} : {a} -> {b}")
    return alertes


def anomalies_coherence(ancien, nouveau, seuil=SEUIL_DERIVE):
    """Memes grandeurs numeriques, verdict different = impossible par les donnees."""
    ga, gn = ancien["grandeurs"], nouveau["grandeurs"]
    numeriques = [k for k, v in gn.items() if isinstance(v, (int, float))]
    toutes_identiques = all(
        (ecart_relatif(ga.get(k), gn[k]) is not None
         and ecart_relatif(ga.get(k), gn[k]) <= seuil)
        for k in numeriques)
    verdict_change = ga.get("verdict") != gn.get("verdict")
    if numeriques and toutes_identiques and verdict_change:
        return ["ALERTE ANOMALIE DE COHERENCE : toutes les grandeurs numeriques "
                "sont identiques mais le verdict a change -> la cause n'est PAS "
                "les donnees. Verifier : logique de classification ou integrite "
                "du fichier d'analyse (modification manuelle ?)"]
    return []


def diff_inputs(ancien, nouveau):
    """Quel input a change, champ par champ."""
    diffs = []
    for k, b in nouveau.get("inputs", {}).items():
        a = ancien.get("inputs", {}).get(k)
        if a != b:
            diffs.append(f"  - {k} : {a} -> {b}")
    return diffs


def comparer(ancien, nouveau):
    alertes = []
    if ancien.get("empreinte") != nouveau.get("empreinte"):
        alertes.append(f"INFO EMPREINTE DIFFERENTE ({ancien.get('empreinte')} -> "
                       f"{nouveau.get('empreinte')})")
        diffs = diff_inputs(ancien, nouveau)
        if diffs:
            alertes.append("   inputs ayant change :")
            alertes.extend(diffs)
        else:
            alertes.append("   (inputs identiques : changement cote prompts / "
                           "modele / moteur)")
    alertes += diff_grandeurs(ancien["grandeurs"], nouveau["grandeurs"])
    alertes += anomalies_coherence(ancien, nouveau)
    if ancien.get("prompts_version") != nouveau.get("prompts_version"):
        alertes.append(f"INFO prompts {ancien.get('prompts_version')} -> "
                       f"{nouveau.get('prompts_version')}")
    return alertes


def main(ticker="SAN.MC"):
    analyse = charger_analyse(ticker)
    snap = snapshot(ticker, analyse)
    historique = charger_historique(ticker)

    g = snap["grandeurs"]
    print(f"RUN {snap['date']} — empreinte {snap['empreinte']} — prompts v{snap['prompts_version']}")
    print(f"  verdict={g['verdict']}  pb_juste={g['pb_juste']}  "
          f"valeur={g['valeur_par_action']}  ecart={g['ecart_pct']}%")

    if historique:
        ancien = historique[-1]
        if "grandeurs" not in ancien:
            # ancien format v1.0 : incompatible, on repart d'une baseline propre
            print("\nNOTE : historique au format v1.0 (sans 'grandeurs') : "
                  "baseline v1.1 reinitialisee")
            historique = [snap]
        else:
            alertes = comparer(ancien, snap)
            print(f"\nCOMPARAISON AU RUN PRECEDENT ({ancien['date']}) :")
            if alertes:
                for a in alertes:
                    print(f"  {a}")
            else:
                print("  OK : pas de derive detectee")
    else:
        print("\n(premier run : baseline enregistree)")

    historique.append(snap)
    sauvegarder_historique(ticker, historique)
    print(f"\nhistorique : {len(historique)} run(s) -> data/history/")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "SAN.MC")