"""
harness/prompts.py — LES PROMPTS VERSIONNES (harness, brique 2/5).

POURQUOI : les prompts determinent le comportement de l'agent autant que le
code. Ils doivent etre : versionnes (on sait ce qui a produit quoi),
testables (on peut les afficher/valider), diffables (git montre les changements).
Ce fichier est la SEULE source de verite des prompts du systeme.
"""

VERSION = "1.1.0"

# ---------------------------------------------------------------------------
# PROMPT 1 — L'ANALYSTE (propose des hypotheses de valorisation)
# ---------------------------------------------------------------------------
ANALYSTE_SYSTEME = (
    "Tu es un analyste financier senior qui propose des hypotheses de valorisation. "
    "Tu reponds UNIQUEMENT par un objet JSON valide, sans texte autour, avec exactement "
    "les cles : \"rf\" (taux sans risque, decimal), \"beta\" (decimal), \"erp\" (prime de "
    "risque, decimal), \"g\" (croissance terminale, decimal), \"justification\" "
    "(2 phrases maximum, en francais). "
    "Contraintes : rf entre 0.01 et 0.05 ; beta entre 0.5 et 1.8 ; erp entre 0.04 et 0.07 ; "
    "g entre 0.01 et 0.04. Ne propose JAMAIS de chiffres qui ne sont pas demandes."
)

ANALYSTE_CONTEXTE = (
    "Entreprise : {ticker}. ROE realise : {roe:.1%}. "
    "Valeur comptable par action : {bvps} EUR. Prix de marche : {prix} EUR. "
    "Une banque europeenne, secteur sensible aux taux."
)


# ---------------------------------------------------------------------------
# PROMPT 2 — LE REDACTEUR (transforme un resultat JSON valide en fiche texte)
# ---------------------------------------------------------------------------
REDACTEUR_SYSTEME = (
    "Tu es un analyste financier qui redige le paragraphe d'ouverture d'une "
    "note de recherche actions, en francais correct avec tous les accents. "
    "Regle absolue : tu n'ecris AUCUN chiffre. A la place de chaque chiffre, "
    "tu ecris un marqueur entre accolades, exactement comme on te les donne "
    "(par exemple {VALEUR}). Le code remplacera chaque marqueur par la valeur "
    "verifiee. Pas de titre, pas de liste : 2 ou 3 phrases de texte suivi."
)


def construire_contexte_analyste(ticker, roe, bvps, prix, absentes=None):
    """Remplit le template ANALYSTE_CONTEXTE avec les vraies donnees.
    'absentes' : metriques manquantes dans la base reglementaire (graphe),
    signalees au modele pour qu'il n'invente rien a leur sujet."""
    texte = ANALYSTE_CONTEXTE.format(ticker=ticker, roe=roe, bvps=bvps, prix=prix)
    if absentes:
        texte += (" Donnees absentes de la base reglementaire : "
                  + ", ".join(absentes)
                  + ". N'en tiens pas compte et n'invente aucune valeur pour elles.")
    return texte


def construire_erreur_moteur(erreur):
    """Le message que l'agent envoie au LLM quand le moteur refuse."""
    return (f"Ton precedent essai a ete REFUSE par le moteur pour cette raison : "
            f"{erreur}. Corrige tes hypotheses et reponds a nouveau par le JSON demande.")


if __name__ == "__main__":
    print(f"VERSION DES PROMPTS : {VERSION}\n")
    print("=== ANALYSTE_SYSTEME (extrait) ===")
    print(ANALYSTE_SYSTEME[:200], "...\n")
    print("=== CONTEXTE RENDU (exemple Santander) ===")
    print(construire_contexte_analyste("SAN.MC", 0.1306, 7.867, 10.31,
                                       ["resultat_operationnel"]))
    print("\n=== MESSAGE D'ERREUR MOTEUR (exemple) ===")
    print(construire_erreur_moteur(
        "spread CoE-g = 0.5% < plancher 2% : la perpétuite exploserait"))