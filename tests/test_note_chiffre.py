"""
tests/test_note_chiffre.py - LA NOTE NE PEUT PAS MENTIR.

Chaque test reproduit un bug reellement rencontre :
- le prix de l'exemple du prompt (10,31) recopie a la place du vrai (10,342) ;
- le 99,9 % invente ;
- une note d'un ancien run affichee a cote d'une nouvelle analyse.

Lance : python tests\\test_note_chiffre.py   (aucun LLM, aucun reseau)
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "harness"))
sys.path.insert(0, os.path.join(BASE, "scripts"))

from redacteur import (valider_gabarit, est_legal, nombres_autorises,
                       construire_note, verifier_prose, GABARIT_SECOURS)

ANALYSE = {
    "methode": "residual_income", "bvps": 7.867, "roe": 0.1306,
    "rf": 0.03, "beta": 1.2, "erp": 0.05, "cout_des_fonds_propres": 0.09,
    "g": 0.02, "spread_excedent": 0.0406, "pb_juste": 1.58,
    "valeur_par_action": 12.43, "prix_marche": 10.342, "ecart_pct": 20.19,
    "verdict": "sous-évaluée", "empreinte": "339d62c1fc912664",
    "releve_le": "2026-12-12T01:30:07", "n_propositions": 3,
    "hypotheses_mediane": {"rf": 0.03, "beta": 1.2, "erp": 0.05, "g": 0.02},
}


def test_chiffre_ecrit_par_le_modele_refuse():
    ok, raison = valider_gabarit("La valeur est {VALEUR} contre un cours de "
                                 "10,31 EUR, soit {POTENTIEL} ; prix {PRIX}.")
    assert not ok and "chiffre" in raison, raison


def test_99_9_refuse():
    ok, _ = valider_gabarit("{VALEUR}, {PRIX}, un excès de 99,9 %, {POTENTIEL}.")
    assert not ok


def test_marqueur_inconnu_refuse():
    ok, raison = valider_gabarit("{VALEUR} {PRIX} {POTENTIEL} {DIVIDENDE}")
    assert not ok and "inconnus" in raison, raison


def test_gabarit_correct_accepte():
    ok, raison = valider_gabarit("Selon la {METHODE}, l'action vaut {VALEUR} pour "
                                 "un cours de {PRIX}, soit {POTENTIEL} : {VERDICT}.")
    assert ok, raison


def test_tolerance_a_l_arrondi_pres():
    n = nombres_autorises(ANALYSE)
    assert est_legal(10.34, n)          # 10,342 affiche avec 2 decimales
    assert not est_legal(10.31, n)      # l'ancien prix : refuse
    assert est_legal(20.19, n) and est_legal(13.06, n)


def test_note_construite_par_le_code_est_exacte():
    md = construire_note(ANALYSE, GABARIT_SECOURS, {"entreprise": "Banco Santander, S.A."})
    ouverture = md.split("## Points clés")[0]
    assert "12,43 EUR" in ouverture and "10,34 EUR" in ouverture and "+20,19 %" in ouverture
    assert "10,31" not in md
    assert verifier_prose(ouverture, nombres_autorises(ANALYSE)) == []


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    echecs = 0
    for t in tests:
        try:
            t()
            print(f"OK     {t.__name__}")
        except AssertionError as e:
            echecs += 1
            print(f"ECHEC  {t.__name__} : {e}")
    print(f"\n{len(tests) - echecs}/{len(tests)} tests reussis")
    sys.exit(1 if echecs else 0)
