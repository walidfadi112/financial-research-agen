"""
ontologie/expliquer.py — expliquer un écart entre deux sources (étape 5).

Deux temps :
  1. QUALITATIF : on compare les deux définitions écrites dans l'ontologie,
     axe par axe (période, dénominateur, périmètre, audit) ;
  2. QUANTITATIF : on mesure la part de l'écart due au dénominateur, la seule
     qu'on peut recalculer avec les comptes officiels ; le reste est un résidu.
"""

def pts(x):
    """0.0034 -> '+0,34' (points de pourcentage, format français)."""
    return f"{x * 100:+.2f}".replace(".", ",")


AXES = {
    "periode": "période du résultat",
    "type_denominateur": "fonds propres utilisés",
    "perimetre": "périmètre",
    "audite": "audit",
}


def differences(variante_a, variante_b):
    """Les axes sur lesquels deux définitions d'un même concept divergent."""
    return [{"axe": libelle, "a": variante_a.get(cle), "b": variante_b.get(cle)}
            for cle, libelle in AXES.items()
            if variante_a.get(cle) != variante_b.get(cle)]


def expliquer_ecart_roe(ontologie, roe_yahoo, resultat_net, fp_debut, fp_fin):
    """Décompose l'écart ROE officiel − ROE Yahoo.
       ROE officiel        = RN / moyenne(FP début, FP fin)
       ROE à dénominateur fin = RN / FP fin
       effet dénominateur  = ROE officiel − ROE à dénominateur fin
       résidu              = ROE à dénominateur fin − ROE Yahoo"""
    variantes = ontologie["concepts"]["roe"]["variantes"]
    roe_officiel = resultat_net / ((fp_debut + fp_fin) / 2)
    roe_fin = resultat_net / fp_fin
    effet_denominateur = roe_officiel - roe_fin
    residu = roe_fin - roe_yahoo
    phrases = [
        f"L'écart total est de {pts(roe_officiel - roe_yahoo)} point.",
        f"Fonds propres moyens au lieu de fonds propres de fin d'exercice : "
        f"{pts(effet_denominateur)} point (mesuré sur les comptes officiels).",
        f"Reste {pts(residu)} point, dû à la période (12 mois glissants contre "
        f"exercice) et au périmètre ; Yahoo ne publiant pas ses composantes, "
        f"ce reste ne peut pas être séparé davantage.",
    ]
    return {
        "differences": differences(variantes["yahoo"], variantes["xbrl"]),
        "roe_officiel": round(roe_officiel, 4),
        "roe_denominateur_fin": round(roe_fin, 4),
        "effet_denominateur_pts": round(effet_denominateur * 100, 2),
        "residu_pts": round(residu * 100, 2),
        "phrases": phrases,
    }
