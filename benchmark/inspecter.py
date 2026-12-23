"""
Inspecter — regarde les erreurs du duel en face.

Pour chaque reponse : affiche question / attendue / llm / RATIO.
Le ratio detecte les erreurs d'echelle :
  ratio ~ 1 000 000  -> le LLM a repondu en unites pleines (attendu : millions)
  ratio ~ 0.000001   -> l'inverse
  ratio "n'importe quoi" -> hallucination pure
"""
import json
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHEMIN_QUESTIONS = os.path.join(BASE, "benchmark", "questions.json")
CHEMIN_REPONSES = os.path.join(BASE, "benchmark", "reponses_llm_nu.json")
N_AFFICHER = 15


def main():
    with open(CHEMIN_QUESTIONS, encoding="utf-8") as f:
        questions = {q["id"]: q for q in json.load(f)}
    with open(CHEMIN_REPONSES, encoding="utf-8") as f:
        reponses = json.load(f)

    for r in reponses[:N_AFFICHER]:
        q = questions[r["id"]]
        att = q["reponse_attendue"]
        llm = r.get("reponse_llm")
        if llm is None:
            ratio = "pas de reponse"
        else:
            try:
                ratio = f"{float(llm) / float(att):.4g}" if att else "n/a"
            except (TypeError, ZeroDivisionError, ValueError):
                ratio = "n/a"
        print(f"{r['id']} | {q['question'][:60]}")
        print(f"    attendue : {att}  | llm : {llm}  | ratio : {ratio}")
        print()


if __name__ == "__main__":
    main()