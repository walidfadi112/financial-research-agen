"""
Comparer (le duel, etape 2) — le JUGE deterministe, version 2 notes + unites.

Note 1 "exact"    : la reponse est la bonne (a 2% pres), APRES conversion d'unite.
Note 2 "og_juste" : au moins la bonne TAILLE (entre 10x trop petit et 10x trop grand).
Le juge convertit d'abord la reponse du LLM (ex: "millions" -> x1 000 000)
car une valeur sans unité n'est pas une valeur.
"""
import json
import os

TOLERANCE = 0.02   # 2% d'ecart = encore "juste" (couvre les arrondis)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHEMIN_QUESTIONS = os.path.join(BASE, "benchmark", "questions.json")
CHEMIN_REPONSES = os.path.join(BASE, "benchmark", "reponses_llm_nu.json")
CHEMIN_RESULTATS = os.path.join(BASE, "benchmark", "resultats_duel.json")


def presque_egal(a, b, tolerance=TOLERANCE):
    """NOTE 1 : est-ce le bon chiffre (a tolerance pres) ?"""
    if a is None or b is None:
        return False
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return False
    if b == 0:
        return abs(a - b) < 1e-9
    return abs(a - b) / abs(b) <= tolerance


def ordre_de_grandeur_ok(a, b):
    """NOTE 2 : est-ce au moins la bonne taille (pas 10x trop grand/petit) ?"""
    if a is None or b is None:
        return False
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return False
    if a == 0 or b == 0:
        return a == b
    return abs(a / b) > 0.1 and abs(a / b) < 10


def convertir_en_unites(valeur, unite):
    """Convertit la reponse du LLM en unites pleines, selon l'unite annoncee.
    Ex : (5327.9, 'millions EUR') -> 5327900000.0"""
    if valeur is None or unite is None:
        return valeur
    u = str(unite).lower()
    facteur = 1
    if "milliard" in u or "billion" in u or "mrd" in u:
        facteur = 1_000_000_000
    elif "million" in u or "mio" in u or "mn" in u:
        facteur = 1_000_000
    try:
        return float(valeur) * facteur
    except (TypeError, ValueError):
        return valeur


def main():
    # 1. chargement
    with open(CHEMIN_QUESTIONS, encoding="utf-8") as f:
        questions = {q["id"]: q for q in json.load(f)}
    with open(CHEMIN_REPONSES, encoding="utf-8") as f:
        reponses = json.load(f)

    # 2. correction : on normalise d'abord chaque reponse avec son unité
    detail = []
    for r in reponses:
        q = questions[r["id"]]
        val_normalisee = convertir_en_unites(r.get("reponse_llm"), r.get("unite_llm"))
        detail.append({
            "id": r["id"],
            "entreprise": q["entreprise"],
            "type": q["type"],
            "attendue": q["reponse_attendue"],
            "donnee": r.get("reponse_llm"),
            "unite_llm": r.get("unite_llm"),
            "donnee_normalisee": val_normalisee,
            "exact": presque_egal(val_normalisee, q["reponse_attendue"]),
            "og_juste": ordre_de_grandeur_ok(val_normalisee, q["reponse_attendue"]),
        })

    # 3. comptage
    total = len(detail)
    bonnes = sum(1 for d in detail if d["exact"])
    og_bonnes = sum(1 for d in detail if d["og_juste"])
    par_type = {}
    for d in detail:
        t = d["type"]
        par_type.setdefault(t, [0, 0, 0])    # [justes, og_justes, total]
        par_type[t][2] += 1
        par_type[t][0] += 1 if d["exact"] else 0
        par_type[t][1] += 1 if d["og_juste"] else 0

    resultats = {
        "modele": "qwen2.5:7b (LLM nu, sans systeme)",
        "questions_evaluees": total,
        "bonnes_reponses": bonnes,
        "exactitude_pct": round(bonnes / total * 100, 1) if total else 0,
        "ordre_grandeur_pct": round(og_bonnes / total * 100, 1) if total else 0,
        "par_type": {t: {"justes": v[0], "og_justes": v[1], "total": v[2],
                         "pct": round(v[0] / v[2] * 100, 1),
                         "og_pct": round(v[1] / v[2] * 100, 1)}
                     for t, v in par_type.items()},
        "detail": detail,
    }

    # 4. verdict affiche + sauvegarde
    with open(CHEMIN_RESULTATS, "w", encoding="utf-8") as f:
        json.dump(resultats, f, ensure_ascii=False, indent=2)

    print(f"VERDICT DU DUEL ({total} questions) :")
    print(f"   exactes        : {bonnes}/{total} = {resultats['exactitude_pct']}%")
    print(f"   bonne taille   : {og_bonnes}/{total} = {resultats['ordre_grandeur_pct']}%")
    for t, s in resultats["par_type"].items():
        print(f"   - {t} : {s['justes']}/{s['total']} exactes, "
              f"{s['og_justes']}/{s['total']} bonne taille")


if __name__ == "__main__":
    main()