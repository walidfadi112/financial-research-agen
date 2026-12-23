import os
import json
import glob

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOSSIER_DATA = os.path.join(BASE, "data")
DOSSIER_BENCHMARK = os.path.join(BASE, "benchmark")


def dedoublonner_par_periode(chiffres):
    """
    Un meme (metrique, periode) peut etre declare plusieurs fois chez la SEC
    (depot initial, puis corrige). On garde le depot le PLUS RECENT.
    """
    meilleurs = {}
    for c in chiffres:
        date_depot = c["source"].split("depose-le-")[-1]
        cle = (c["metrique"], c["periode"])     # la paire, pas la periode seule
        if cle not in meilleurs or date_depot > meilleurs[cle]["_depot"]:
            copie = dict(c)
            copie["_depot"] = date_depot
            meilleurs[cle] = copie
    return list(meilleurs.values())


def generer():
    questions = []
    qid = 0

    fichiers = sorted(glob.glob(os.path.join(DOSSIER_DATA, "*_xbrl.json")))
    for chemin in fichiers:
        with open(chemin, encoding="utf-8") as f:
            dossier = json.load(f)

        chiffres = dedoublonner_par_periode(dossier["chiffres"])
        if not chiffres:
            continue                                  # entreprise sans donnees (BNP, Siemens)
        entreprise = dossier["ticker"]

        # ---- TYPE 1 : lecture simple ("quel etait le X en annee Y ?")
        for c in chiffres:
            qid += 1
            questions.append({
                "id": f"Q{qid:04d}",
                "entreprise": entreprise,
                "type": "lecture",
                "question": f"Quel etait le {c['metrique']} de {entreprise} ({c['periode']}) ?",
                "reponse_attendue": c["valeur"],
                "unite": c["unite"],
                "sources": [c["source"]],
            })

        # ---- TYPE 2 : evolution ("de combien a evolue X entre annee A et B ?")
        par_metrique = {}
        for c in chiffres:
            if c["periode"].startswith("FY"):          # exercices annuels seulement
                par_metrique.setdefault(c["metrique"], []).append(c)

        for metrique, faits in par_metrique.items():
            faits.sort(key=lambda c: c["periode"])     # par ordre chronologique
            for avant, apres in zip(faits, faits[1:]):
                v1, v2 = avant["valeur"], apres["valeur"]
                if v1 <= 0:                            # evolution % non interpretable
                    continue
                evolution = round((v2 - v1) / v1 * 100, 2)
                qid += 1
                questions.append({
                    "id": f"Q{qid:04d}",
                    "entreprise": entreprise,
                    "type": "evolution",
                    "question": (f"De combien le {metrique} de {entreprise} a-t-il evolue "
                                 f"entre {avant['periode']} et {apres['periode']} ? (en %)"),
                    "reponse_attendue": evolution,
                    "unite": "%",
                    "sources": [avant["source"], apres["source"]],
                })

    os.makedirs(DOSSIER_BENCHMARK, exist_ok=True)
    sortie = os.path.join(DOSSIER_BENCHMARK, "questions.json")
    with open(sortie, "w", encoding="utf-8") as f:
        json.dump(questions, f, ensure_ascii=False, indent=2)

    print(f"OK : {len(questions)} questions generees -> {sortie}")
    par_type = {}
    for q in questions:
        par_type[q["type"]] = par_type.get(q["type"], 0) + 1
    for t, n in par_type.items():
        print(f"   - {t} : {n}")


if __name__ == "__main__":
    generer()