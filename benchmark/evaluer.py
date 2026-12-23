"""
Evaluer (le duel, etape 1) — pose les questions du benchmark au LLM NU.

LLM nu = meme modele, SANS notre systeme (pas de donnees, pas de moteur,
pas de controleur). C'est la BASELINE : ce que l'IA donne "toute seule".
Ses reponses brutes sont stockees, puis comparer.py les jugera.

Usage : python evaluer.py --limite 30     (test rapide)
        python evaluer.py               (les 371, long)
"""
import json
import os
import sys
import time
import requests

URL_OLLAMA = "http://localhost:11434/api/chat"
MODELE = "qwen2.5:7b"

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHEMIN_QUESTIONS = os.path.join(BASE, "benchmark", "questions.json")
CHEMIN_REPONSES = os.path.join(BASE, "benchmark", "reponses_llm_nu.json")


def extraire_json(texte):
    debut = texte.find("{")
    fin = texte.rfind("}")
    if debut == -1 or fin == -1 or fin <= debut:
        return None
    try:
        return json.loads(texte[debut:fin + 1])
    except json.JSONDecodeError:
        return None


def repondre(question):
    """Pose UNE question au LLM nu, renvoie sa reponse brute (dict ou None)."""
    systeme = (
        "Tu reponds a une question de finance d'entreprise. "
        "Reponds UNIQUEMENT par un objet JSON valide avec exactement deux cles : "
        "\"reponse\" (le nombre demande, sans unite ni symbole, utilise un point "
        "comme separateur decimal) et \"unite\" (texte court). "
        "Si tu ne sais pas, mets null dans \"reponse\". Ne RIEN ajouter autour."
    )
    r = requests.post(
        URL_OLLAMA,
        json={
            "model": MODELE,
            "messages": [
                {"role": "system", "content": systeme},
                {"role": "user", "content": question["question"]},
            ],
            "stream": False,
            "format": "json",
        },
        timeout=180,
    )
    r.raise_for_status()
    return extraire_json(r.json()["message"]["content"])


def main():
    limite = None
    for i, a in enumerate(sys.argv):
        if a == "--limite" and i + 1 < len(sys.argv):
            limite = int(sys.argv[i + 1])

    with open(CHEMIN_QUESTIONS, encoding="utf-8") as f:
        questions = json.load(f)
    if limite:
        questions = questions[:limite]

    reponses = []
    t0 = time.time()
    for n, q in enumerate(questions, 1):
        try:
            rep = repondre(q)
        except requests.RequestException as e:
            rep = None
            print(f"  [{n}/{len(questions)}] {q['id']} : ERREUR reseau ({e})")
        reponses.append({
            "id": q["id"],
            "reponse_llm": (rep or {}).get("reponse"),
            "unite_llm": (rep or {}).get("unite"),
            "parse_ok": rep is not None,
        })
        print(f"  [{n}/{len(questions)}] {q['id']} "
              f"type={q['type']} reponse={(rep or {}).get('reponse')}")

    with open(CHEMIN_REPONSES, "w", encoding="utf-8") as f:
        json.dump(reponses, f, ensure_ascii=False, indent=2)

    duree = time.time() - t0
    print(f"OK : {len(reponses)} reponses -> {CHEMIN_REPONSES} ({duree:.0f}s)")


if __name__ == "__main__":
    main()