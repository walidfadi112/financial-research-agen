"""
tests/test_determinisme.py — PREUVE EXPERIMENTALE DE LA H1.

H1 : "separer le raisonnement (LLM) des calculs (code) reduit les erreurs".
Corollaire testable : le code est DETERMINISTE -> memes entrees, memes
sorties, au bit pres. Ce test le verifie. Si quelqu'un casse le moteur
plus tard, ce test hurle.

Lance : python tests\test_determinisme.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "scripts"))
from calculer import calculer_residu


def test_determinisme():
    r1 = calculer_residu(7.867, 0.1306, rf=0.03, beta=1.1, erp=0.05, g=0.02)
    r2 = calculer_residu(7.867, 0.1306, rf=0.03, beta=1.1, erp=0.05, g=0.02)

    # ⚠️ on exclut "calcule_le" (timestamp) : il change a chaque appel PAR DESIGN
    cles_communes = {k for k in r1 if k != "calcule_le"}
    differences = [k for k in cles_communes if r1[k] != r2[k]]

    assert not differences, f"champs differents entre les 2 appels : {differences}"
    print(f"DETERMINISME CONFIRME : {len(cles_communes)} champs identiques au bit pres")
    print(f"   valeur_par_action = {r1['valeur_par_action']} (identique aux 2 appels)")
    print(f"   pb_juste = {r1['pb_juste']}")


if __name__ == "__main__":
    test_determinisme()