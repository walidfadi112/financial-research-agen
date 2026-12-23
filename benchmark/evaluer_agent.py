"""
benchmark/evaluer_agent.py - EVALUATION DU JUGEMENT DE L'AGENT.

Lance l'agent N fois complet sur une entreprise et mesure :
- taux de completion (runs aboutis / runs)
- stabilite du verdict (le verdict varie-t-il quand les hypotheses varient ?)
- fourchette des valeurs justes
- taux d'acceptation au 1er essai

C'est LE chiffre "qualite de l'agent" pour le memoire et la demo.
"""
import json
import os
import sys
from collections import Counter

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
from agent import executer   # l'agent complet, journalise


def main(ticker="SAN.MC", runs=5):
    resultats = []
    for i in range(1, runs + 1):
        print(f"--- run {i}/{runs} ({ticker}) ---")
        # memes donnees a chaque run (pas de collecte) et pas de note :
        # on mesure UNIQUEMENT la stabilite du jugement du LLM.
        r = executer(ticker, collecte=False, rediger_note=False)
        if r:
            resultats.append({
                "pb_juste": r["pb_juste"],
                "valeur": r["valeur_par_action"],
                "ecart_pct": r["ecart_pct"],
                "verdict": r["verdict"],
                "beta": r.get("beta"),
                "g": r.get("g"),
            })
            print(f"    -> {r['verdict']} (valeur {r['valeur_par_action']}, beta {r.get('beta')})")
        else:
            print("    -> ECHEC (alerte humaine)")

    total = len(resultats)
    if total == 0:
        print("Aucun run abouti.")
        return

    verdicts = Counter(r["verdict"] for r in resultats)
    majoritaire, n_major = verdicts.most_common(1)[0]
    valeurs = [r["valeur"] for r in resultats]
    betas = [r["beta"] for r in resultats if r["beta"] is not None]

    stats = {
        "ticker": ticker,
        "runs": runs,
        "completes": total,
        "taux_completion_pct": round(total / runs * 100, 1),
        "verdicts": dict(verdicts),
        "verdict_majoritaire": majoritaire,
        "stabilite_verdict_pct": round(n_major / total * 100, 1),
        "valeur_min": min(valeurs), "valeur_max": max(valeurs),
        "valeur_moyenne": round(sum(valeurs) / total, 2),
        "beta_min": min(betas) if betas else None,
        "beta_max": max(betas) if betas else None,
    }

    chemin = os.path.join(BASE, "benchmark", f"eval_agent_{ticker.replace('.', '_')}.json")
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump({"stats": stats, "detail": resultats}, f, ensure_ascii=False, indent=2)

    print()
    print("VERDICT EVALUATION AGENT :")
    for k, v in stats.items():
        print(f"   {k} : {v}")
    print(f"   -> detail : {chemin}")


if __name__ == "__main__":
    t = sys.argv[1] if len(sys.argv) > 1 else "SAN.MC"
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    main(t, n)