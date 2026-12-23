import math
import datetime


def propre(valeur):
    """Garantie : None/NaN/inf -> None. Jamais de zéro inventé."""
    if valeur is None:
        return None
    if isinstance(valeur, (int, float)):
        if math.isnan(valeur) or math.isinf(valeur):
            return None
    return valeur


def un_chiffre_source(metrique, valeur, unite, periode, source):
    """LE CONTRAT : un chiffre = valeur + unité + période + source + date."""
    valeur = propre(valeur)
    if valeur is None:
        return None
    return {
        "metrique": metrique,
        "valeur": round(valeur, 4) if isinstance(valeur, (int, float)) else valeur,
        "unite": unite,
        "periode": periode,
        "source": source,
        "collecte_le": datetime.datetime.now().isoformat(timespec="seconds"),
    }