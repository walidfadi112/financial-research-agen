"""
harness/redacteur.py - le REPORT AGENT : le LLM ecrit les mots, le CODE ecrit les chiffres.

Principe (v2) :
1. Le LLM redige 2-3 phrases d'ouverture SANS AUCUN CHIFFRE : a la place,
   il ecrit des marqueurs {VALEUR}, {PRIX}, {POTENTIEL}, {VERDICT}, {METHODE}.
2. Un validateur DETERMINISTE refuse tout texte qui contient un chiffre ou un
   marqueur inconnu (boucle bornee : 3 essais, sinon texte de secours ecrit par le code).
3. Le CODE remplace les marqueurs par les valeurs de l'analyse verifiee, et
   genere lui-meme les points cles et les sources.
4. La note porte l'empreinte du calcul : une note d'un autre run n'est jamais affichee.

    python harness\\redacteur.py SAN.MC              redige la note
    python harness\\redacteur.py SAN.MC --verifier   verifie la note existante
"""
import os
import re
import sys
import json
import datetime
import requests

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "harness"))
sys.path.insert(0, os.path.join(BASE, "scripts"))

from prompts import REDACTEUR_SYSTEME
from scratchpad import Scratchpad

URL_OLLAMA = "http://localhost:11434/api/chat"
MODELE = "qwen2.5:7b"
MAX_ESSAIS = 3

MARQUEURS = {"VALEUR", "PRIX", "POTENTIEL", "VERDICT", "METHODE", "ENTREPRISE"}
MARQUEURS_OBLIGATOIRES = {"VALEUR", "PRIX", "POTENTIEL"}
MARQUEUR = re.compile(r"\{([A-Z_]+)\}")
NOMBRE = re.compile(r"-?\d+(?:[ .]\d{3})*(?:[.,]\d+)?")
ENTETE = "<!-- empreinte: "

GABARIT_SECOURS = ("L'analyse de {ENTREPRISE} repose sur la {METHODE}. "
                   "La valeur estimée de l'action est de {VALEUR}, contre un "
                   "cours de {PRIX}, soit un potentiel de {POTENTIEL}. "
                   "Le titre ressort {VERDICT}.")

VERDICTS = {"sous-évaluée": "sous-évalué", "sous-evaluée": "sous-évalué",
            "surévaluée": "surévalué", "juste prix": "à son juste prix"}


# ------------------------------------------------------------------ lecture
def lire_json(chemin, defaut=None):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return defaut


def chemin_data(ticker, suffixe):
    return os.path.join(BASE, "data", f"{ticker.replace('.', '_')}{suffixe}")


def charger_analyse(ticker):
    return lire_json(chemin_data(ticker, "_analyse.json"))


# ------------------------------------------------------------------ formats
def fr(x, dec=2):
    """12.43 -> '12,43'."""
    return f"{float(x):.{dec}f}".replace(".", ",")


def pct(x, dec=2):
    """0.1306 -> '13,06 %'."""
    return f"{float(x) * 100:.{dec}f} %".replace(".", ",")


def date_fr(iso):
    """'2026-12-12T01:30:07' -> '12/12/2026 à 01:30'."""
    try:
        d = datetime.datetime.fromisoformat(str(iso)[:19])
        return d.strftime("%d/%m/%Y à %H:%M")
    except ValueError:
        return str(iso)


# ------------------------------------------------- verification des nombres (E ⊆ N)
def extraire_nombres(texte):
    """Tous les nombres d'un texte, normalises en float."""
    resultats = []
    for brut in NOMBRE.findall(texte):
        try:
            resultats.append(float(brut.replace(" ", "").replace(",", ".")))
        except ValueError:
            pass
    return resultats


def nombres_autorises(analyse):
    """L'ensemble N : toutes les valeurs numeriques de l'analyse (et x100 pour les %)."""
    autorises = set()

    def visiter(obj):
        if isinstance(obj, dict):
            for v in obj.values():
                visiter(v)
        elif isinstance(obj, list):
            for v in obj:
                visiter(v)
        elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
            autorises.add(float(obj))
            autorises.add(float(obj) * 100)

    visiter(analyse)
    return autorises


def est_legal(n, autorises, tolerance=0.005):
    """n est dans N a l'ARRONDI d'affichage pres (2 decimales) : 10,34 pour
    10,342 est legal ; 10,31 pour 10,342 est refuse."""
    return any(abs(n - v) <= tolerance for v in autorises)


def verifier_prose(prose, autorises):
    """E(prose) ⊆ N ? Renvoie la liste des nombres illegaux."""
    return [n for n in extraire_nombres(prose) if not est_legal(n, autorises)]


# ------------------------------------------------------- le gabarit du LLM
def nettoyer(texte):
    """Retire titres, puces et blocs de code que le modele ajoute parfois."""
    lignes = [l.strip().lstrip("-*").strip() for l in texte.replace("```", "").splitlines()]
    return " ".join(l for l in lignes if l and not l.startswith("#")).strip()


def valider_gabarit(texte):
    """(ok, raison). Le texte du modele ne doit contenir AUCUN chiffre."""
    if not texte or len(texte) > 900:
        return False, "texte vide ou trop long"
    trouves = set(MARQUEUR.findall(texte))
    inconnus = trouves - MARQUEURS
    if inconnus:
        return False, f"marqueurs inconnus : {sorted(inconnus)}"
    manquants = MARQUEURS_OBLIGATOIRES - trouves
    if manquants:
        return False, f"marqueurs manquants : {sorted(manquants)}"
    if re.search(r"\d", MARQUEUR.sub("", texte)):
        return False, "le texte contient un chiffre ecrit par le modele"
    return True, "ok"


def valeurs_marqueurs(analyse, entreprise):
    return {
        "VALEUR": f"{fr(analyse['valeur_par_action'])} EUR",
        "PRIX": f"{fr(analyse['prix_marche'])} EUR",
        "POTENTIEL": f"{'+' if analyse['ecart_pct'] >= 0 else ''}{fr(analyse['ecart_pct'])} %",
        "VERDICT": VERDICTS.get(analyse.get("verdict"), str(analyse.get("verdict"))),
        "METHODE": "méthode du revenu résiduel (P/B justifié)",
        "ENTREPRISE": entreprise,
    }


def remplir(gabarit, valeurs):
    return MARQUEUR.sub(lambda m: valeurs[m.group(1)], gabarit)


# ------------------------------------------------- la note complete (100 % code)
def construire_note(analyse, gabarit, source):
    """Note markdown : ouverture (mots du LLM, chiffres du code) + points cles
    + sources, entierement generes depuis l'analyse verifiee."""
    entreprise = source.get("entreprise") or analyse.get("ticker", "l'entreprise")
    a = analyse
    coe, g, roe = a["cout_des_fonds_propres"], a["g"], a["roe"]
    h = a.get("hypotheses_mediane") or {"rf": a["rf"], "beta": a["beta"], "erp": a["erp"], "g": g}
    pot = f"{'+' if a['ecart_pct'] >= 0 else ''}{fr(a['ecart_pct'])} %"

    points = [
        f"Valeur estimée : {fr(a['valeur_par_action'])} EUR, contre un cours de "
        f"{fr(a['prix_marche'])} EUR (potentiel {pot}).",
        f"Rentabilité des fonds propres (ROE) : {pct(roe)}.",
        f"Coût des fonds propres : {pct(coe)} = {pct(h['rf'])} + {fr(h['beta'])} × {pct(h['erp'])}.",
        f"P/B justifié : {fr(a['pb_juste'])} = ({pct(roe)} − {pct(g)}) / ({pct(coe)} − {pct(g)}).",
        f"Croissance perpétuelle retenue (g) : {pct(g)}.",
    ]
    croisement = (a.get("controle") or {}).get("croisement_sources") or {}
    if croisement.get("statut") in ("CONCORDANT", "ECART"):
        points.append(
            f"Croisement des sources : ROE réglementaire {croisement['exercice']} "
            f"{pct(croisement['roe_xbrl'])} contre {pct(croisement['roe_marche'])} "
            f"pour yfinance (écart de {fr(abs(croisement['ecart_roe_pts']))} point) ; "
            f"avec le ROE réglementaire, la valeur serait de "
            f"{fr(croisement['valeur_avec_roe_xbrl'])} EUR.")

    sources = [
        f"Cours, ROE et valeur comptable par action : yfinance, relevé du "
        f"{date_fr(a.get('releve_le'))} (données agrégées par Yahoo, non auditées).",
        f"Taux sans risque, bêta, prime de risque et croissance : choisis par l'agent "
        f"{a.get('modele', MODELE)} après lecture des données, dans des bornes imposées "
        f"par le code, à valider par l'analyste.",
        "Coût des fonds propres, P/B justifié, valeur et potentiel : calculés par le "
        "moteur Python et recalculés indépendamment par le contrôleur.",
    ]
    depot = croisement.get("depot")
    if depot:
        sources.append(f"Comptes réglementaires : dépôt SEC {depot['formulaire']} "
                       f"{depot['accession']} du {date_fr(depot['depose_le'])[:10]}.")
    sources.append(f"Identifiant de calcul : {a.get('empreinte')}.")

    return ("## En bref\n" + remplir(gabarit, valeurs_marqueurs(a, entreprise))
            + "\n\n## Points clés\n" + "\n".join(f"- {p}" for p in points)
            + "\n\n## Sources\n" + "\n".join(f"- {s}" for s in sources) + "\n")


def rendre_note(ticker):
    """(ok, raison, markdown). Utilise par l'interface.
    ok seulement si la note appartient a l'analyse actuelle (meme empreinte)
    et si le texte du modele ne contient aucun chiffre."""
    analyse = charger_analyse(ticker)
    note = lire_json(chemin_data(ticker, "_note.json"))
    if analyse is None:
        return False, "analyse absente", ""
    if note is None:
        return False, "aucune note rédigée pour cette analyse", ""
    if (analyse.get("controle") or {}).get("verdict") != "VALIDÉ":
        return False, "l'analyse n'a pas été validée par le contrôleur", ""
    if note.get("empreinte") != analyse.get("empreinte"):
        return False, ("la note appartient à un autre calcul (identifiant "
                       f"{note.get('empreinte')} au lieu de {analyse.get('empreinte')})"), ""
    ok, raison = valider_gabarit(note.get("gabarit", ""))
    if not ok:
        return False, f"texte du modèle refusé : {raison}", ""
    source = lire_json(chemin_data(ticker, ".json"), {})
    md = construire_note(analyse, note["gabarit"], source)
    illegaux = verifier_prose(md.split("## Points clés")[0], nombres_autorises(analyse))
    if illegaux:
        return False, f"chiffres non vérifiés : {illegaux}", ""
    return True, note.get("origine", ""), md


# ------------------------------------------------------------------ le LLM
def poser_au_llm(messages):
    r = requests.post(URL_OLLAMA, json={
        "model": MODELE, "messages": messages, "stream": False}, timeout=240)
    r.raise_for_status()
    return r.json()["message"]["content"]


def consigne(entreprise, analyse):
    return (f"Ecris le paragraphe d'ouverture de la note sur {entreprise} "
            f"(banque europeenne). Le verdict est : titre "
            f"{VERDICTS.get(analyse.get('verdict'), analyse.get('verdict'))}.\n"
            "Utilise OBLIGATOIREMENT ces marqueurs, recopies a l'identique :\n"
            "{METHODE} = la methode de valorisation\n"
            "{VALEUR} = la valeur estimee de l'action\n"
            "{PRIX} = le cours de bourse\n"
            "{POTENTIEL} = le potentiel en pourcentage\n"
            "{VERDICT} = le verdict\n"
            "Exemple de forme (ne le recopie pas mot pour mot) : "
            "« Selon la {METHODE}, l'action vaut {VALEUR} pour un cours de {PRIX}, "
            "soit un potentiel de {POTENTIEL} : le titre ressort {VERDICT}. »\n"
            "N'ecris AUCUN chiffre. Reponds seulement par le paragraphe.")


def rediger(ticker, pad=None, poser=poser_au_llm):
    """Redige et enregistre la note. 'pad' = journal de l'agent (meme run)."""
    pad = pad or Scratchpad(ticker)
    pad.journaliser("redaction_debut", {"ticker": ticker})

    analyse = charger_analyse(ticker)
    if analyse is None:
        pad.journaliser("redaction_echec", {"raison": "analyse introuvable"})
        print(f"Analyse introuvable pour {ticker} (lancer agent.py d'abord).")
        return None
    source = lire_json(chemin_data(ticker, ".json"), {})
    entreprise = source.get("entreprise") or ticker

    messages = [{"role": "system", "content": REDACTEUR_SYSTEME},
                {"role": "user", "content": consigne(entreprise, analyse)}]
    gabarit, origine = None, None
    for essai in range(1, MAX_ESSAIS + 1):
        try:
            texte = nettoyer(poser(messages))
        except requests.RequestException as e:
            pad.journaliser("redaction_verification", {"essai": essai, "refus": f"LLM injoignable : {e}"})
            break
        ok, raison = valider_gabarit(texte)
        pad.journaliser("redaction_verification", {"essai": essai, "ok": ok, "raison": raison})
        if ok:
            gabarit, origine = texte, f"rédigé par {MODELE}, chiffres insérés par le code"
            break
        messages += [{"role": "assistant", "content": texte},
                     {"role": "user", "content": f"REFUSE : {raison}. Recommence en "
                      "respectant strictement les marqueurs, sans aucun chiffre."}]

    if gabarit is None:
        gabarit, origine = GABARIT_SECOURS, "texte de secours écrit par le code (le modèle a échoué)"
        pad.journaliser("redaction_secours", {"raison": "3 essais refuses ou LLM injoignable"})

    with open(chemin_data(ticker, "_note.json"), "w", encoding="utf-8") as f:
        json.dump({"empreinte": analyse.get("empreinte"), "gabarit": gabarit,
                   "origine": origine, "modele": MODELE,
                   "redige_le": datetime.datetime.now().isoformat(timespec="seconds")},
                  f, ensure_ascii=False, indent=2)

    ok, raison, md = rendre_note(ticker)
    if not ok:
        pad.journaliser("redaction_echec", {"raison": raison})
        print(f"NOTE REFUSEE : {raison}")
        return None
    with open(chemin_data(ticker, "_fiche.md"), "w", encoding="utf-8") as f:
        f.write(f"{ENTETE}{analyse.get('empreinte')} -->\n{md}")
    pad.journaliser("redaction_fin", {"origine": origine})
    print(f"NOTE ECRITE ({origine}) : {chemin_data(ticker, '_fiche.md')}")
    return md


if __name__ == "__main__":
    t = sys.argv[1] if len(sys.argv) > 1 else "SAN.MC"
    if "--verifier" in sys.argv:
        ok, raison, _ = rendre_note(t)
        print(("CONFORME" if ok else "REFUSEE") + f" : {raison}")
        sys.exit(0 if ok else 1)
    sys.exit(0 if rediger(t) else 1)
