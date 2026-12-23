"""
ontologie/regles.py — les règles de cohérence de l'ontologie (étape 4).

Chaque règle est une fonction pure qui renvoie un verdict :
  {"regle": ..., "statut": "OK" | "ALERTE" | "NON_VERIFIABLE", "detail": ...}
Une règle ne corrige jamais une donnée : elle la signale.
"""

TOLERANCE_EQUATION = 0.005        # 0,5 % d'écart toléré sur l'équation des fonds propres
PB_PLAUSIBLE = (0.1, 5.0)         # au-delà, presque toujours une erreur d'unité (×100)


def verdict(regle, statut, detail):
    return {"regle": regle, "statut": statut, "detail": detail}


def regle_meme_devise(cours, bvps):
    """On ne divise un cours que par des fonds propres de la MÊME devise ISO."""
    if not cours or not bvps:
        return verdict("meme_devise", "NON_VERIFIABLE", "cours ou BVPS absent")
    if cours["devise"] != bvps["devise"]:
        return verdict("meme_devise", "ALERTE",
                       f"cours en {cours['devise']}, BVPS en {bvps['devise']} : "
                       "conversion de change nécessaire avant tout ratio")
    note = ""
    if cours["devise_brute"] != cours["devise"]:
        note = f" (cours converti de {cours['devise_brute']} en {cours['devise']})"
    return verdict("meme_devise", "OK", f"cours et BVPS en {cours['devise']}{note}")


def regle_pb_plausible(cours, bvps):
    """Un P/B de banque hors [0,1 ; 5] trahit presque toujours une erreur d'unité."""
    if not cours or not bvps or not bvps["valeur"]:
        return verdict("pb_plausible", "NON_VERIFIABLE", "cours ou BVPS absent")
    pb = cours["valeur"] / bvps["valeur"]
    bas, haut = PB_PLAUSIBLE
    if bas <= pb <= haut:
        return verdict("pb_plausible", "OK", f"P/B = {pb:.2f}")
    return verdict("pb_plausible", "ALERTE",
                   f"P/B = {pb:.2f}, hors de [{bas} ; {haut}] : vérifier les unités")


def regle_equation_fonds_propres(totaux, part_groupe, minoritaires):
    """Fonds propres totaux = part du groupe + intérêts minoritaires."""
    if None in (totaux, part_groupe, minoritaires):
        return verdict("equation_fonds_propres", "NON_VERIFIABLE",
                       "une des trois composantes est absente")
    ecart = abs(totaux - (part_groupe + minoritaires)) / abs(totaux)
    statut = "OK" if ecart <= TOLERANCE_EQUATION else "ALERTE"
    return verdict("equation_fonds_propres", statut,
                   f"écart relatif {ecart:.2%} (tolérance {TOLERANCE_EQUATION:.1%})")


def appliquer(concepts, fonds_propres=None):
    """Toutes les règles d'un coup. concepts : sortie de lire_yahoo ;
    fonds_propres : (totaux, part_groupe, minoritaires) lus dans le graphe."""
    cours, bvps = concepts.get("cours"), concepts.get("bvps")
    verdicts = [regle_meme_devise(cours, bvps)]
    if verdicts[0]["statut"] == "OK":          # un ratio n'a de sens qu'en même devise
        verdicts.append(regle_pb_plausible(cours, bvps))
    verdicts.append(regle_equation_fonds_propres(*(fonds_propres or (None, None, None))))
    return verdicts
