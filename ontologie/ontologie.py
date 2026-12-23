"""
ontologie/ontologie.py — charge et vérifie l'ontologie (le vocabulaire du projet).

L'ontologie est un fichier JSON (concepts.json). Ce module :
  1. le charge ;
  2. vérifie ses règles (sinon il refuse de démarrer) ;
  3. dit à fetch_xbrl.py quelles étiquettes XBRL lire pour chaque concept.

Python pur, aucune dépendance.
"""
import json
import os
import re

FICHIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "concepts.json")

# Règle stock / flux : un stock se mesure à une date, un flux sur une durée.
PERIODE_ATTENDUE = {"stock": "instant", "flux": "duree"}


def charger():
    with open(FICHIER, encoding="utf-8") as f:
        ontologie = json.load(f)
    erreurs = verifier(ontologie)
    if erreurs:
        raise ValueError("Ontologie invalide :\n- " + "\n- ".join(erreurs))
    return ontologie


def verifier(ontologie):
    """Renvoie la liste des règles violées (vide = ontologie valide)."""
    concepts = ontologie["concepts"]
    erreurs = []
    deja_vues = {}
    for nom, c in concepts.items():
        # Règle 1 : un stock est à une date, un flux sur une durée.
        attendue = PERIODE_ATTENDUE.get(c["nature"])
        if attendue and c["periode"] != attendue:
            erreurs.append(f"{nom} : un {c['nature']} doit avoir la période '{attendue}'")
        # Règle 2 : une formule ne cite que des concepts qui existent.
        for mot in re.findall(r"[a-z_]+", c.get("formule", "")):
            if mot != "moyenne" and mot not in concepts:
                erreurs.append(f"{nom} : la formule cite '{mot}', qui n'existe pas")
        # Règle 3 : une étiquette XBRL appartient à UN SEUL concept.
        for balise in c["sources"].get("xbrl") or []:
            if balise in deja_vues:
                erreurs.append(f"'{balise}' est rattachée à {deja_vues[balise]} et à {nom}")
            deja_vues[balise] = nom
    return erreurs


def balises_xbrl(ontologie):
    """{nom dans le graphe: (concept, [étiquettes XBRL])} pour fetch_xbrl.py."""
    return {c["nom_graphe"]: (nom, c["sources"]["xbrl"])
            for nom, c in ontologie["concepts"].items()
            if c["sources"].get("xbrl") and c.get("nom_graphe")}


# --------------------------------------------------------------------------
# Étape 3 : ranger les données Yahoo sous les concepts de l'ontologie
# --------------------------------------------------------------------------
# Certaines places cotent en centimes : 'GBp' = pence = 1/100 de livre.
SOUS_UNITES = {"GBp": ("GBP", 0.01), "GBX": ("GBP", 0.01), "ZAc": ("ZAR", 0.01),
               "ILA": ("ILS", 0.01)}


def normaliser_devise(valeur, devise):
    """(valeur, devise) exprimés dans la devise ISO entière : 512 GBp -> 5,12 GBP."""
    if devise in SOUS_UNITES:
        iso, facteur = SOUS_UNITES[devise]
        return valeur * facteur, iso
    return valeur, devise


def lire_yahoo(info, ontologie, ticker):
    """Fonction pure : le dictionnaire 'info' de yfinance -> {concept: chiffre}.
    Chaque chiffre garde sa valeur brute, sa devise d'origine et sa valeur normalisée."""
    devises = {"cotation": info.get("currency"), "comptable": info.get("financialCurrency")}
    resultat = {}
    for nom, c in ontologie["concepts"].items():
        cle = c["sources"].get("yahoo")
        if not cle or info.get(cle) is None:
            continue
        brute = info[cle]
        devise = devises.get(c.get("devise_source"))
        valeur, devise_iso = normaliser_devise(brute, devise) if devise else (brute, None)
        resultat[nom] = {"concept": nom, "valeur": valeur, "valeur_brute": brute,
                         "devise_brute": devise, "devise": devise_iso, "unite": c["unite"],
                         "source": f"yfinance:{ticker}:{cle}"}
    return resultat


if __name__ == "__main__":
    o = charger()
    print(f"Ontologie {o['version']} valide : {len(o['concepts'])} concepts")
    for nom_graphe, (concept, balises) in balises_xbrl(o).items():
        print(f"  {nom_graphe:<26} <- {concept:<26} {balises}")
