import os
import json
import time
import datetime
import requests
import sys
from contrat import un_chiffre_source

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ontologie"))
from ontologie import charger as charger_ontologie, balises_xbrl  # noqa: E402

ENTETES = {"User-Agent": "financial-research-agent/1.0 (contact: etudiant@exemple.fr)"}

# Une métrique = une LISTE de balises candidates (ordre = préférence).
METRIQUES = {
    "chiffre_affaires": [
        "Revenue",
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    ],
    # resultat_net et fonds_propres ne sont PLUS ici : leurs étiquettes viennent
    # de l'ontologie (ontologie/concepts.json), une étiquette = un seul concept.
    "resultat_operationnel": [
        "OperatingIncomeLoss",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    ],
    "flux_operationnels": [
        "NetCashFlowsFromUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivities",
    ],
    "total_actif": [
        "Assets",
    ],
}

TAXONOMIES = ["ifrs-full", "us-gaap"]


def candidats_par_metrique():
    """Pour chaque métrique : (période attendue, ['taxo:balise', ...]).
    Les métriques de l'ontologie gagnent leurs étiquettes exactes et leur règle
    stock/flux ; les autres gardent l'ancienne liste (période non contrôlée)."""
    candidats = {m: (None, [f"{t}:{b}" for b in balises for t in TAXONOMIES])
                 for m, balises in METRIQUES.items()}
    ontologie = charger_ontologie()
    for nom_graphe, (concept, balises) in balises_xbrl(ontologie).items():
        candidats[nom_graphe] = (ontologie["concepts"][concept]["periode"], balises)
    return candidats

CIK = {
    "BNP.PA":  "0001094906",
    "SAN.PA":  "0001121404",
    "TTE.PA":  "0000879764",
    "ASML.AS": "0000937966",
    "SIE.DE":  "0000724173",
    "SAN.MC":  "0000891478",    # Santander (banque, via SEC)
}

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def RECUPERER(url):
    r = requests.get(url, headers=ENTETES, timeout=20)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def extraire_donnees(contenu, metrique, ticker, balise, periode_attendue=None):
    resultats = []
    for unite_xbrl, declarations in contenu["units"].items():
        for d in declarations:
            debut = d.get("start")
            fin = d["end"]
            # Règle de l'ontologie : un stock se lit à une date, un flux sur une durée.
            if periode_attendue == "instant" and debut:
                continue
            if periode_attendue == "duree" and not debut:
                continue
            if debut:
                duree = (datetime.date.fromisoformat(fin)
                         - datetime.date.fromisoformat(debut)).days
                if duree < 300:
                    continue
                periode = f"FY{fin[:4]}"
            else:
                periode = f"au {fin}"
            source = (f"SEC-EDGAR:{ticker}/{balise}/{d.get('form')}/"
                      f"{d.get('accn')}/depose-le-{d.get('filed')}")
            c = un_chiffre_source(metrique, d["val"], unite_xbrl, periode, source)
            if c is not None:
                resultats.append(c)
    return resultats


def collecter_xbrl():
    for ticker, cik in CIK.items():
        chiffres = []
        absents = []
        for metrique, (periode, candidats) in candidats_par_metrique().items():
            trouve = False
            for etiquette in candidats:
                taxo, balise = etiquette.split(":")
                url = (f"https://data.sec.gov/api/xbrl/companyconcept/"
                       f"CIK{cik}/{taxo}/{balise}.json")
                contenu = RECUPERER(url)
                if contenu is not None:
                    chiffres += extraire_donnees(contenu, metrique, ticker,
                                                 etiquette, periode)
                    trouve = True
                    break
                time.sleep(0.2)
            if not trouve:
                absents.append(metrique)

        sortie = {
            "ticker": ticker,
            "cik": cik,
            "metriques_absentes": absents,
            "chiffres": chiffres,
        }
        nom_fichier = os.path.join(BASE, "data", f"{ticker.replace('.', '_')}_xbrl.json")
        with open(nom_fichier, "w", encoding="utf-8") as f:
            json.dump(sortie, f, ensure_ascii=False, indent=2)

        print(f"OK {ticker} : {len(chiffres)} chiffres XBRL "
              f"({len(absents)} absents) -> {nom_fichier}")


if __name__ == "__main__":
    collecter_xbrl()