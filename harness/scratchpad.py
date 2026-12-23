"""
harness/scratchpad.py — LE JOURNAL D'EXECUTION (harness, brique 3/5).

POURQUOI : chaque etape de l'agent doit laisser une trace ecrite :
- memoire courte : la boucle sait ce qui s'est passe
- audit : rejouer une analyse, repondre a "pourquoi cette decision ?"
- replay : l'interface de la demo (etape 4) lit ce journal comme un film

FORMAT : JSONL = une ligne JSON par evenement (append-only, rejouable).
"""
import os
import json
import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOSSIER = os.path.join(BASE, "scratchpad")
os.makedirs(DOSSIER, exist_ok=True)


class Scratchpad:
    """
    Un journal d'execution. On en cree UN par analyse (un 'run').
    Les methodes : journaliser() pour ecrire, relire() pour rejouer.
    """

    def __init__(self, ticker):
        maintenant = datetime.datetime.now().isoformat(timespec="seconds").replace(":", "-")
        self.run_id = f"{ticker}_{maintenant}"
        self.chemin = os.path.join(DOSSIER, f"{self.run_id}.jsonl")

    def journaliser(self, type_evenement, contenu):
        """Ajoute UN evenement au journal. 'contenu' = dict libre."""
        evenement = {
            "t": datetime.datetime.now().isoformat(timespec="seconds"),
            "type": type_evenement,      # ex: "llm_hypotheses", "moteur_refus", "controleur_valide"
            "contenu": contenu,
        }
        # "a" = append : on ajoute a la fin sans effacer ce qui existe
        with open(self.chemin, "a", encoding="utf-8") as f:
            f.write(json.dumps(evenement, ensure_ascii=False) + "\n")

    def relire(self):
        """Rejoue le journal : renvoie la liste ordonnee des evenements."""
        if not os.path.exists(self.chemin):
            return []
        with open(self.chemin, encoding="utf-8") as f:
            return [json.loads(ligne) for ligne in f if ligne.strip()]


if __name__ == "__main__":
    # DEMO : simule un run d'agent (les vrais runs viendront quand agent.py
    # sera recrit avec tools.py + prompts.py + ce scratchpad)
    sp = Scratchpad("SAN.MC")

    sp.journaliser("run_debut", {"ticker": "SAN.MC", "modele": "qwen2.5:7b"})
    sp.journaliser("outil_appel", {"outil": "lire_donnees_marche", "args": {"ticker": "SAN.MC"}})
    sp.journaliser("outil_resultat", {"roe": 0.1306, "bvps": 7.867, "prix": 10.31})
    sp.journaliser("llm_hypotheses", {"rf": 0.025, "beta": 1.0, "erp": 0.065, "g": 0.085})
    sp.journaliser("moteur_refus", {"erreur": "spread CoE-g = 0.5% < plancher 2%"})
    sp.journaliser("llm_hypotheses", {"rf": 0.03, "beta": 1.1, "erp": 0.05, "g": 0.02})
    sp.journaliser("moteur_accepte", {"pb_juste": 1.70, "valeur": 13.39})
    sp.journaliser("controleur_valide", {"verdict": "VALIDÉ", "controles": 5, "ecarts": 0})
    sp.journaliser("run_fin", {"verdict_final": "sous-evaluée"})

    print(f"JOURNAL ECRIT : {sp.chemin}\n")
    print("REPLAY :")
    for e in sp.relire():
        resume = json.dumps(e["contenu"], ensure_ascii=False)
        print(f"  [{e['t'][11:]}] {e['type']:20s} {resume[:70]}")