# SPDX-License-Identifier: EUPL-1.2
"""Adreskanalen: Locatieserver, BAG en 3D-BAG uitlezen, en van dakvlakken naar panelen.

Alles met een VERZONNEN pand: een vrijstaand huis van 10 bij 10 m, gevels van 3 m, een zadeldak
met de nok noord-zuid op 8 m (dakvlakken oost en west op 45 graden). Geen echt adres in de repo;
de BAG-id's beginnen met 9999, een gemeentecode die niet bestaat.
"""
from __future__ import annotations

import math

import pytest

from kanalen import adres, dak, pand
from kern.parameters import PVVeld

VBO_ID = "9999010000000001"
PAND_ID = "9999100000000001"
DAKVLAK_OPP = 10 * math.sqrt(50)          # 10 m lang, schuine zijde 5·√2 m: 70,71 m²


def _locatieserver() -> dict:
    return {"response": {"numFound": 1, "docs": [{
        "weergavenaam": "Verzonnenstraat 1, 9999ZZ Nergenshuizen",
        "centroide_ll": "POINT(5.2913 52.1326)",
        "adresseerbaarobject_id": VBO_ID}]}}


def _verblijfsobject(aantal_panden: int = 1) -> dict:
    return {"features": [{"properties": {
        "identificatie": VBO_ID, "oppervlakte": 120,
        "pand.href": [f"https://voorbeeld.invalid/pand/{i}" for i in range(aantal_panden)]}}]}


def _pand(aantal_vbo: int = 1) -> dict:
    return {"properties": {"identificatie": PAND_ID, "bouwjaar": 2016,
                           "aantal_verblijfsobjecten": aantal_vbo}}


def _cityjson(scale: float = 1.0) -> dict:
    """Het verzonnen pand als 3D-BAG-antwoord (CityJSONFeature, LoD 2.2).

    Met ``scale`` < 1 staan de hoekpunten als gehele getallen opgeslagen, zoals 3D-BAG doet.
    """
    v = [[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0],          # 0-3 grond
         [0, 0, 3], [10, 0, 3], [10, 10, 3], [0, 10, 3],          # 4-7 goot
         [5, 0, 8], [5, 10, 8]]                                   # 8-9 nok
    v = [[round(c / scale) for c in p] for p in v]
    vlakken = [
        [[0, 3, 2, 1]],                 # grond
        [[4, 7, 9, 8]],                 # dak west
        [[5, 8, 9, 6]],                 # dak oost
        [[0, 1, 5, 8, 4]],              # gevel zuid (met topgevel)
        [[1, 2, 6, 5]],                 # gevel oost
        [[2, 3, 7, 9, 6]],              # gevel noord (met topgevel)
        [[3, 0, 4, 7]],                 # gevel west
    ]
    surfaces = [
        {"type": "GroundSurface"},
        {"type": "RoofSurface", "b3_azimut": 270.0, "b3_hellingshoek": 45.0},
        {"type": "RoofSurface", "b3_azimut": 90.0, "b3_hellingshoek": 45.0},
        {"type": "WallSurface"},
    ]
    return {
        "feature": {
            "type": "CityJSONFeature",
            "CityObjects": {
                f"NL.IMBAG.Pand.{PAND_ID}": {
                    "type": "Building",
                    "attributes": {"b3_bouwlagen": 2, "b3_h_maaiveld": 1.0, "b3_h_dak_max": 9.0},
                },
                f"NL.IMBAG.Pand.{PAND_ID}-0": {
                    "type": "BuildingPart",
                    "geometry": [{"lod": "2.2", "type": "Solid", "boundaries": [vlakken],
                                  "semantics": {"surfaces": surfaces,
                                                "values": [[0, 1, 2, 3, 3, 3, 3]]}}],
                },
            },
            "vertices": v,
        },
        "metadata": {"transform": {"scale": [scale] * 3, "translate": [155000.0, 463000.0, 0.0]}},
    }


# ── Locatieserver ────────────────────────────────────────────────────────────

def test_postcode_normaliseren():
    assert adres.normaliseer_postcode(" 9999 zz ") == "9999ZZ"
    assert adres.normaliseer_postcode("999ZZ") == ""


def test_locatieserver_verzoek():
    url, params = adres.locatieserver_verzoek("9999 zz", "1", "a")
    assert url == adres.LOCATIESERVER_URL
    assert params == {"q": "9999ZZ 1 a", "fq": "type:adres", "rows": "1"}
    with pytest.raises(ValueError):
        adres.locatieserver_verzoek("onzin", "1")


def test_locatieserver_lon_voor_lat_en_id_als_tekst():
    a = adres.lees_locatieserver(_locatieserver())
    assert (a.lat__degN, a.lon__degE) == (52.1326, 5.2913)
    assert a.bag_vbo_id__str == VBO_ID and isinstance(a.bag_vbo_id__str, str)


def test_locatieserver_leeg_geeft_none():
    assert adres.lees_locatieserver({"response": {"docs": []}}) is None
    assert adres.lees_locatieserver({}) is None


# ── BAG en 3D-BAG ────────────────────────────────────────────────────────────

def test_verzoeken_bouwen_op_elkaar():
    url, params = pand.bag_verblijfsobject_verzoek(VBO_ID)
    assert url.endswith("/verblijfsobject/items") and params["identificatie"] == VBO_ID
    href = pand.lees_bag_verblijfsobject(_verblijfsobject())["pand_href"]
    assert pand.bag_pand_verzoek(href)[0] == href
    assert pand.bag3d_verzoek(PAND_ID)[0].endswith(f"/NL.IMBAG.Pand.{PAND_ID}")


@pytest.mark.parametrize("scale", [1.0, 0.001])
def test_3dbag_dakvlakken(scale):
    b = pand.lees_3dbag(_cityjson(scale))
    assert b["bouwlagen__0"] == 2
    assert b["gebouwhoogte__m"] == pytest.approx(8.0)
    vlakken = sorted(b["dakvlakken"], key=lambda d: d.azimut__deg)
    assert [d.azimut__deg for d in vlakken] == [90.0, 270.0]
    assert all(d.helling__deg == 45.0 for d in vlakken)
    assert vlakken[0].oppervlak__m2 == pytest.approx(DAKVLAK_OPP, rel=1e-6)


def test_stel_samen_eengezins():
    p = pand.stel_samen(VBO_ID, _verblijfsobject(), _pand(), _cityjson())
    assert (p.bouwjaar__AD, p.gebruiksoppervlak__m2, p.pand_id__str) == (2016, 120.0, PAND_ID)
    assert p.eengezins and len(p.dakvlakken) == 2 and p.meldingen == ()


def test_stel_samen_zonder_3dbag():
    p = pand.stel_samen(VBO_ID, _verblijfsobject(), _pand(), None)
    assert p.dakvlakken == () and any("3D-BAG" in m for m in p.meldingen)


def test_stel_samen_meergezins_en_meer_panden_melden():
    p = pand.stel_samen(VBO_ID, _verblijfsobject(aantal_panden=2), _pand(aantal_vbo=12),
                        _cityjson())
    assert not p.eengezins
    assert any("meer dan één pand" in m for m in p.meldingen)
    assert any("hele gebouw" in m for m in p.meldingen)


def test_bouwlagen_null_in_3dbag():
    data = _cityjson()
    data["feature"]["CityObjects"][f"NL.IMBAG.Pand.{PAND_ID}"]["attributes"]["b3_bouwlagen"] = None
    assert pand.lees_3dbag(data)["bouwlagen__0"] is None


# ── Dak naar panelen ─────────────────────────────────────────────────────────

def _delen():
    return dak.dakdelen(pand.lees_3dbag(_cityjson())["dakvlakken"])


def test_dakdelen_samenvoegen():
    vlakken = [pand.Dakvlak(175.0, 40.0, 30.0), pand.Dakvlak(185.0, 42.0, 10.0),
               pand.Dakvlak(None, 0.0, 20.0), pand.Dakvlak(90.0, 3.0, 5.0)]
    delen = dak.dakdelen(vlakken)
    assert len(delen) == 2                                  # zuid samen, twee platte samen
    zuid = next(d for d in delen if not d.plat)
    assert zuid.oppervlak__m2 == 40.0 and zuid.vlakken__0 == 2
    assert zuid.azimut__deg == pytest.approx(177.5, abs=0.1)


def test_richting_rond_noord_circulair():
    delen = dak.dakdelen([pand.Dakvlak(350.0, 30.0, 10.0), pand.Dakvlak(10.0, 30.0, 10.0)])
    assert len(delen) == 1 and dak.hoekverschil__deg(delen[0].azimut__deg, 0.0) < 0.01


def test_ruimte_voor_panelen_oost_west():
    delen = _delen()
    per_deel = int(DAKVLAK_OPP * dak.BENUTTING_SCHUIN__0 // dak.PANEEL_OPPERVLAK__m2)
    assert all(d.max_panelen__0 == per_deel for d in delen)
    assert dak.max_panelen__0(delen) == 2 * per_deel        # oost en west liggen allebei binnen 112,5°


def test_pv_velden_passen_in_kern():
    velden, meldingen = dak.pv_velden_uit_dak(_delen(), 30)
    assert all(isinstance(v, PVVeld) for v in velden)
    assert sum(v.aantal_panelen__0 for v in velden) == 30 and meldingen == []
    assert {v.azimut__deg for v in velden} == {90.0, 270.0}


def test_te_veel_panelen_melding():
    velden, meldingen = dak.pv_velden_uit_dak(_delen(), 100)
    assert sum(v.aantal_panelen__0 for v in velden) == 100
    assert meldingen and "passen niet" in meldingen[0]


def test_noorddak_krijgt_geen_panelen():
    delen = dak.dakdelen([pand.Dakvlak(0.0, 40.0, 60.0)])
    assert dak.max_panelen__0(delen) == 0
    assert dak.dakorientatie(delen) is None
    assert dak.pv_velden_uit_dak(delen, 10) == ((), ["geen dakdeel uit 3D-BAG dat geschikt is voor panelen"])


def test_dakorientatie_zuid_boven_plat():
    delen = dak.dakdelen([pand.Dakvlak(None, 0.0, 80.0), pand.Dakvlak(180.0, 35.0, 30.0)])
    assert dak.dakorientatie(delen) == (180.0, 35.0)
    alleen_plat = dak.dakdelen([pand.Dakvlak(None, 0.0, 80.0)])
    assert dak.dakorientatie(alleen_plat) == (dak.PLAT_DAK_AZIMUT__deg, dak.PLAT_DAK_HELLING__deg)
