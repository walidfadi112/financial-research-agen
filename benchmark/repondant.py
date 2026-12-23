"""
repondant.py - LE DUEL FINAL : TON SYSTEME repond aux 371 questions.

Pas de LLM ici. Le systeme LIT les donnees sources (XBRL) et CALCULE.
Meme juge que pour le LLM nu (meme tolerance de 2%).
Sortie : le deuxieme chiffre du duel.
"""
import json
import os

from generer_questions import dedoublonner_par_periode

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHEMIN_QUESTIONS = os.path.join(BASE, "benchmark", "questions.json")
CHEMIN_RESULTATS = os.path.join(BASE, "benchmark", "resultats_systeme.json")

TOLERANCE = 0.02   # meme juge que pour le LLM nu


def charger(chemin):
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def donnees_xbrl(ticker):
    """Les chiffres sources d'une entreprise (fichiers XBRL, dedoublonnes
    comme le generateur : depot le plus recent par (metrique, periode))."""
    chemin = os.path.join(BASE, "data",
                          f"{ticker.replace('.', '_')}_xbrl.json")
    if not os.path.exists(chemin):
        return []
    bruts = charger(chemin)["chiffres"]
    return dedoublonner_par_periode(bruts)


def trouver(chiffres, metrique, periode):
    """Le chiffre exact : metrique + periode + valeur + source."""
    for c in chiffres:
        if c["metrique"] == metrique and c["periode"] == periode:
            return c["valeur"]
    return None   # pas trouve : on n'invente rien


def presque_egal(a, b, tolerance=TOLERANCE):
    """Le JUGE : identique a celui du LLM nu. Meme regle, meme tolerance."""
    if a is None or b is None:
        return False
    if b == 0:
        return abs(a - b) < 1e-9
    return abs(a - b) / abs(b) <= tolerance


def repondre(q):
    """Le systeme repond a UNE question, depuis les donnees sources."""
    chiffres = donnees_xbrl(q["entreprise"])

    if q["type"] == "lecture":
        # lire le chiffre exact a sa place
        return trouver(chiffres, q["metrique"], q["periodes"][0])

    # evolution : deux lectures + un calcul fait par le code
    v1 = trouver(chiffres, q["metrique"], q["periodes"][0])
    v2 = trouver(chiffres, q["metrique"], q["periodes"][1])
    if v1 is None or v2 is None or v1 <= 0:
        return None
    return round((v2 - v1) / v1 * 100, 2)


def main():
    questions = charger(CHEMIN_QUESTIONS)
    detail = []
    for q in questions:
        rep = repondre(q)
        juste = presque_egal(rep, q["reponse_attendue"])
        detail.append({
            "id": q["id"],
            "entreprise": q["entreprise"],
            "type": q["type"],
            "attendue": q["reponse_attendue"],
            "donnee": rep,
            "juste": juste,
        })

    total = len(detail)
    bonnes = sum(1 for d in detail if d["juste"])
    lecture = [d for d in detail if d["type"] == "lecture"]
    evolution = [d for d in detail if d["type"] == "evolution"]

    resultats = {
        "systeme": "data + moteur (pas de LLM)",
        "questions": total,
        "justes": bonnes,
        "exactitude_pct": round(bonnes / total * 100, 1),
        "lecture": {"justes": sum(1 for d in lecture if d["juste"]),
                    "total": len(lecture)},
        "evolution": {"justes": sum(1 for d in evolution if d["juste"]),
                      "total": len(evolution)},
        "detail": detail,
    }
    with open(CHEMIN_RESULTATS, "w", encoding="utf-8") as f:
        json.dump(resultats, f, ensure_ascii=False, indent=2)

    print("VERDICT DU DUEL - TON SYSTEME :")
    print(f"   exactitude : {bonnes}/{total} = {resultats['exactitude_pct']}%")
    print(f"   lecture    : {resultats['lecture']['justes']}/{resultats['lecture']['total']}")
    print(f"   evolution  : {resultats['evolution']['justes']}/{resultats['evolution']['total']}")
    print()
    print("RAPPEL - LLM NU (meme questions, meme juge) : 0/371 = 0.0%")
    print(f"-> resultats detailles : {CHEMIN_RESULTATS}")


if __name__ == "__main__":
    main()