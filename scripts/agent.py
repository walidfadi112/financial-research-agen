"""
agent.py (v6) - LE PIPELINE COMPLET, EN UNE COMMANDE. L'agent orchestre tout.

    python scripts\\agent.py SAN.MC                  collecte + analyse + controle + note
    python scripts\\agent.py SAN.MC --sans-collecte  reutilise le dernier releve
    python scripts\\agent.py SAN.MC --sans-note      pas de redaction

Le LLM est un agent ReAct qui recoit un objectif et choisit lui-meme ses outils
(collecte, lecture, calcul, enregistrement, controle, note). Le code lui impose
l'ordre minimal, les bornes des hypotheses et les donnees reelles, et le
controleur independant refait tous les calculs. Voir scripts/agent_orchestre.py.
"""
import os
import sys
import json

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
sys.path.insert(0, os.path.join(BASE, "harness"))

from agent_orchestre import executer          # noqa: E402,F401  (benchmark/evaluer_agent.py l'importe d'ici)


if __name__ == "__main__":
    arguments = [a for a in sys.argv[1:] if not a.startswith("--")]
    r = executer(arguments[0] if arguments else "SAN.MC",
                 collecte="--sans-collecte" not in sys.argv,
                 rediger_note="--sans-note" not in sys.argv)
    if r:
        print(json.dumps({k: v for k, v in r.items() if k != "controle"},
                         ensure_ascii=False, indent=2))
    sys.exit(0 if r else 1)
