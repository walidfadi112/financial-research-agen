import requests
import json

ENTETES = {"User-Agent": "financial-research-agent/1.0 (contact: etudiant@exemple.fr)"}

CIK = {
    "BNP.PA":  "0001094906",
    "ASML.AS": "0000937966",
    "SIE.DE":  "0000724173",
}

for ticker, cik in CIK.items():
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    r = requests.get(url, headers=ENTETES, timeout=20)
    print("=" * 60)
    if r.status_code != 200:
        print(f"{ticker} : erreur {r.status_code} -> CIK probablement FAUX")
        continue
    d = r.json()
    print(f"{ticker} : {d.get('entityName')}")
    for taxo, faits in d["facts"].items():
        cibles = [t for t in faits if any(
            k in t.lower() for k in ["revenue", "profit", "equity", "assets", "operating", "cashflow"])]
        print(f"  taxonomie {taxo} : {len(faits)} balises, pertinentes -> {sorted(cibles)[:12]}")