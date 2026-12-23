"""
tests/test_ontologie.py — chaque règle de l'ontologie attrape bien son erreur.

Lancer : python -m pytest -q tests/test_ontologie.py
Aucun réseau : la SEC et Yahoo sont simulés.
"""
import copy
import json
import os
import sys

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(RACINE, "ontologie"), os.path.join(RACINE, "scripts")]

import ontologie as onto          # noqa: E402
import regles                     # noqa: E402
from expliquer import expliquer_ecart_roe   # noqa: E402


@pytest.fixture
def o():
    return onto.charger()


# ---------------------------------------------------------------- étape 1-2 : l'ontologie
def test_ontologie_valide(o):
    assert onto.verifier(o) == []
    assert len(o["concepts"]) == 10


def test_regle_stock_flux(o):
    o["concepts"]["fonds_propres_totaux"]["periode"] = "duree"
    assert any("stock" in e for e in onto.verifier(o))


def test_regle_etiquette_unique(o):
    o["concepts"]["fonds_propres_part_groupe"]["sources"]["xbrl"].append("ifrs-full:Equity")
    assert any("ifrs-full:Equity" in e for e in onto.verifier(o))


def test_regle_formule(o):
    o["concepts"]["roe"]["formule"] = "resultat_net / capitaux"
    assert any("capitaux" in e for e in onto.verifier(o))


# ---------------------------------------------------------------- étape 2 : collecte SEC
def test_collecte_ne_melange_plus(tmp_path, monkeypatch):
    """Une banque qui ne déclare QUE la part du groupe : avant, elle était rangée
    sous 'fonds_propres' (totaux). Maintenant, elle a son propre concept."""
    import fetch_xbrl as fx
    sec = {
        "ifrs-full/EquityAttributableToOwnersOfParent": {"units": {"EUR": [
            {"end": "2025-12-31", "val": 100e9, "form": "20-F", "accn": "a", "filed": "2026-02-27"}]}},
        "ifrs-full/ProfitLoss": {"units": {"EUR": [
            {"start": "2025-01-01", "end": "2025-12-31", "val": 15e9, "form": "20-F", "accn": "a", "filed": "2026-02-27"},
            {"end": "2025-12-31", "val": 999, "form": "20-F", "accn": "a", "filed": "2026-02-27"}]}},
    }
    monkeypatch.setattr(fx, "RECUPERER",
                        lambda url: copy.deepcopy(sec.get("/".join(url[:-5].split("/")[-2:]))))
    monkeypatch.setattr(fx.time, "sleep", lambda s: None)
    monkeypatch.setattr(fx, "CIK", {"TEST.XX": "1"})
    monkeypatch.setattr(fx, "BASE", str(tmp_path))
    (tmp_path / "data").mkdir()
    fx.collecter_xbrl()
    sortie = json.loads((tmp_path / "data" / "TEST_XX_xbrl.json").read_text(encoding="utf-8"))
    metriques = {c["metrique"]: c for c in sortie["chiffres"]}
    assert "fonds_propres" in sortie["metriques_absentes"]          # plus de substitution
    assert metriques["fonds_propres_part_groupe"]["valeur"] == 100e9
    assert metriques["resultat_net"]["valeur"] == 15e9              # le 999 "à une date" est écarté


# ---------------------------------------------------------------- étape 3 : Yahoo et devises
INFO_BARCLAYS = {"currency": "GBp", "financialCurrency": "GBP",
                 "currentPrice": 512.0, "bookValue": 4.50, "returnOnEquity": 0.11}


def test_pence_convertis_en_livres(o):
    c = onto.lire_yahoo(INFO_BARCLAYS, o, "BARC.L")
    assert c["cours"]["devise"] == "GBP"
    assert c["cours"]["valeur"] == pytest.approx(5.12)
    assert c["cours"]["valeur_brute"] == 512.0


# ---------------------------------------------------------------- étape 4 : les règles
def test_pb_plausible_apres_conversion(o):
    c = onto.lire_yahoo(INFO_BARCLAYS, o, "BARC.L")
    verdicts = {v["regle"]: v["statut"] for v in regles.appliquer(c)}
    assert verdicts["meme_devise"] == "OK"
    assert verdicts["pb_plausible"] == "OK"          # 5,12 / 4,50 = 1,14


def test_pb_absurde_sans_conversion():
    cours = {"valeur": 512.0, "devise": "GBP", "devise_brute": "GBP"}   # pence pris pour des livres
    bvps = {"valeur": 4.50, "devise": "GBP", "devise_brute": "GBP"}
    assert regles.regle_pb_plausible(cours, bvps)["statut"] == "ALERTE"   # P/B = 113,8


def test_devises_differentes():
    cours = {"valeur": 10.0, "devise": "USD", "devise_brute": "USD"}
    bvps = {"valeur": 8.0, "devise": "EUR", "devise_brute": "EUR"}
    assert regles.regle_meme_devise(cours, bvps)["statut"] == "ALERTE"


def test_equation_fonds_propres():
    assert regles.regle_equation_fonds_propres(112.7, 102.7, 10.0)["statut"] == "OK"
    assert regles.regle_equation_fonds_propres(112.7, 100.0, 5.0)["statut"] == "ALERTE"
    assert regles.regle_equation_fonds_propres(112.7, None, 10.0)["statut"] == "NON_VERIFIABLE"


# ---------------------------------------------------------------- étape 5 : l'explication
def test_explication_santander(o):
    """Chiffres réels : RN 2025 = 15,5 Md€ ; FP 2024 = 107,327 ; FP 2025 = 112,748."""
    e = expliquer_ecart_roe(o, 0.1306, 15.5e9, 107.327e9, 112.748e9)
    assert e["roe_officiel"] == pytest.approx(0.1409, abs=1e-4)
    assert e["effet_denominateur_pts"] == pytest.approx(0.34, abs=0.01)
    assert e["residu_pts"] == pytest.approx(0.69, abs=0.01)
    assert {d["axe"] for d in e["differences"]} >= {"période du résultat", "fonds propres utilisés"}


# ---------------------------------------------------------------- bug des 20-F/A (graphe)
def test_document_amende_bien_identifie():
    """'20-F/A' contient un '/' : l'ancien découpage renvoyait 'A' pour tous les amendements."""
    import graphe
    source = "SEC-EDGAR:SAN.PA/ifrs-full:Equity/20-F/A/0001121404-24-000012/depose-le-2024-05-02"
    assert graphe.c_accn({"source": source}) == "0001121404-24-000012"
