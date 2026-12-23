"""
harness/tools.py — LE REGISTRE D'OUTILS DE L'AGENT (harness, brique 1/5).

POURQUOI : agent.py IMPORTE calculer/controler directement (cablage en dur).
Ici chaque outil est DECLARE : nom, description, arguments, fonction.
- L'agent peut decouvrir ses outils dynamiquement (decrire_outils).
- Chaque appel est VALIDE (appeler() verifie les arguments, capture les erreurs).
- MCP (etape suivante) exportera ce registre tel quel.
"""
import os
import sys
import json

# rendre scripts/ importable (calculer.py et controler.py vivent la-bas)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "scripts"))
from calculer import calculer_residu, lire_donnees
from controler import controler


REGISTRE = {}


def outil(nom, description, arguments):
    """Decorateur : declare une fonction comme outil de l'agent."""
    def enveloppe(fonction):
        REGISTRE[nom] = {
            "description": description,
            "arguments": arguments,       # dict {nom_arg: type attendu}
            "fonction": fonction,
        }
        return fonction
    return enveloppe


@outil("lire_donnees_marche",
       "Lit les donnees marche et fondamentaux d'une entreprise depuis data/",
       {"ticker": "str"})
def _lire(ticker):
    donnees, prix = lire_donnees(ticker)
    donnees["prix"] = prix
    return donnees


@outil("calculer_residu",
       "Valorise une banque par justified P/B (residual income, Damodaran). "
       "Refuse avec explication si les hypotheses sont economiquement "
       "inacceptables (spread trop faible, valeur negative).",
       {"bvps": "float", "roe": "float", "rf": "float", "beta": "float",
        "erp": "float", "g": "float"})
def _calculer(bvps, roe, rf, beta, erp, g):
    return calculer_residu(float(bvps), float(roe),
                           rf=float(rf), beta=float(beta),
                           erp=float(erp), g=float(g))


@outil("controler_analyse",
       "Verifie un rapport d'analyse (data/{ticker}_analyse.json) : recalcule "
       "chaque nombre depuis les inputs et le compare a la source. "
       "Renvoie VALIDÉ ou REFUSÉ avec les ecarts detailles.",
       {"ticker": "str"})
def _controler(ticker):
    return controler(ticker)


def decrire_outils():
    """Ce que l'agent (ou un humain, ou MCP) voit : noms, descriptions, arguments."""
    return {nom: {"description": o["description"], "arguments": o["arguments"]}
            for nom, o in REGISTRE.items()}


def appeler(nom, arguments):
    """
    Point d'entree unique pour utiliser un outil.
    Garantie : arguments verifies, exceptions capturees, jamais de crash brut.
    Renvoie toujours {"ok": True, "resultat": ...} ou {"ok": False, "erreur": ...}.
    """
    if nom not in REGISTRE:
        return {"ok": False,
                "erreur": f"outil inconnu : '{nom}'. Disponibles : {sorted(REGISTRE)}"}
    o = REGISTRE[nom]

    manquants = [a for a in o["arguments"] if a not in arguments]
    if manquants:
        return {"ok": False,
                "erreur": f"arguments manquants : {manquants}. "
                         f"Attendus : {list(o['arguments'])}"}

    try:
        resultat = o["fonction"](**{k: v for k, v in arguments.items()
                                    if k in o["arguments"]})
        return {"ok": True, "resultat": resultat}
    except Exception as e:
        # le REFUS du moteur (ValueError) arrive ici, formate pour le LLM
        return {"ok": False, "erreur": f"{type(e).__name__} : {e}"}


if __name__ == "__main__":
    print("OUTILS DISPONIBLES :")
    for nom, desc in decrire_outils().items():
        print(f"  - {nom}({', '.join(desc['arguments'])})\n      {desc['description']}")

    print("\nAPPEL lire_donnees_marche(SAN.MC) :")
    d = appeler("lire_donnees_marche", {"ticker": "SAN.MC"})
    print("  ", "OK" if d["ok"] else d["erreur"])

    print("\nAPPEL calculer_residu (hypotheses saines) :")
    r = appeler("calculer_residu", {"bvps": 7.867, "roe": 0.1306,
                                    "rf": 0.03, "beta": 1.1,
                                    "erp": 0.05, "g": 0.02})
    print("  ", json.dumps(r["resultat"], ensure_ascii=False)[:140] if r["ok"]
          else r["erreur"])

    print("\nAPPEL calculer_residu (hypotheses absurdes -> doit refuser) :")
    r = appeler("calculer_residu", {"bvps": 7.867, "roe": 0.1306,
                                    "rf": 0.025, "beta": 1.0,
                                    "erp": 0.065, "g": 0.085})
    print("  ", r["resultat"] if r["ok"] else f"REFUS (voulu) : {r['erreur']}")

    print("\nAPPEL avec mauvais nom + arguments manquants (doit gueuler proprement) :")
    print("  ", appeler("inventer", {})["erreur"])
    print("  ", appeler("calculer_residu", {"bvps": 7.8})["erreur"])