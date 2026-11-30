# SPDX-License-Identifier: EUPL-1.2
"""
adres.py: referentieschil voor de adreskanalen (PDOK Locatieserver, BAG, 3D-BAG).

Haalt op met ``urllib`` uit de standaardbibliotheek en geeft de antwoorden aan
``kanalen/``. In de browser doe je hetzelfde met ``fetch``; de uitleesfuncties
blijven gelijk (zie ``documentatie/adres-en-pandgegevens.md``).

Schrijft niets naar schijf: wat hier binnenkomt hoort bij één adres.

Gebruik
-------
    python -m schil.adres --postcode 1234AB --huisnummer 1 [--toevoeging A] [--panelen 10]
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kanalen import adres, dak, pand  # noqa: E402

TIMEOUT__s = 15


def haal_json(verzoek: tuple[str, dict[str, str]]) -> dict:
    """Eén GET-verzoek, JSON terug. Gooit een uitzondering bij een netwerk- of HTTP-fout."""
    url, params = verzoek
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT__s) as resp:
        return json.load(resp)


def haal_pandgegevens(bag_vbo_id: str) -> pand.Pandgegevens:
    """De drie verzoeken na elkaar. Ontbreekt het pand in 3D-BAG, dan alleen BAG."""
    vbo = haal_json(pand.bag_verblijfsobject_verzoek(bag_vbo_id))
    href = pand.lees_bag_verblijfsobject(vbo).get("pand_href")
    bag_pand = haal_json(pand.bag_pand_verzoek(href)) if href else None
    pand_id = pand.lees_bag_pand(bag_pand)["pand_id__str"] if bag_pand else ""
    bag3d = None
    if pand_id:
        try:
            bag3d = haal_json(pand.bag3d_verzoek(pand_id))
        except Exception:                      # noqa: BLE001  (nieuw pand, of 3D-BAG even niet bereikbaar)
            bag3d = None
    return pand.stel_samen(bag_vbo_id, vbo, bag_pand, bag3d)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--postcode", required=True)
    p.add_argument("--huisnummer", required=True)
    p.add_argument("--toevoeging", default="")
    p.add_argument("--panelen", type=int, default=None,
                   help="leg dit aantal panelen op het dak (standaard: zoveel als er ruimte is)")
    a = p.parse_args(argv)

    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8")
            except (ValueError, OSError):
                pass

    gevonden = adres.lees_locatieserver(
        haal_json(adres.locatieserver_verzoek(a.postcode, a.huisnummer, a.toevoeging)))
    if gevonden is None:
        print("adres niet gevonden")
        return 1
    print(f"adres:  {gevonden.weergavenaam__str}")
    print(f"locatie_lat_lon: {gevonden.lat__degN:.5f}, {gevonden.lon__degE:.5f}")

    pg = haal_pandgegevens(gevonden.bag_vbo_id__str)
    print(f"pand:   bouwjaar {pg.bouwjaar__AD}, {pg.verblijfsobjecten_in_pand__0} "
          f"verblijfsobject(en), {pg.gebruiksoppervlak__m2} m² gebruiksoppervlak")
    for m in pg.meldingen:
        print(f"[melding] {m}")

    delen = dak.dakdelen(pg.dakvlakken)
    print(f"dak:    {dak.dak_samenvatting(delen)}")
    print(f"ruimte voor ongeveer {dak.max_panelen__0(delen)} panelen (niet op het noorden)")
    orient = dak.dakorientatie(delen)
    if orient:
        print(f"dakoriëntatie: azimut {orient[0]:.0f}°, helling {orient[1]:.0f}°")

    aantal = a.panelen if a.panelen is not None else dak.max_panelen__0(delen)
    velden, meldingen = dak.pv_velden_uit_dak(delen, aantal)
    for m in meldingen:
        print(f"[melding] {m}")
    print("invoer voor de kern (velden van SimulatieParameters):")
    print(f"  locatie_lat__degN={gevonden.lat__degN:.5f}, locatie_lon__degE={gevonden.lon__degE:.5f}")
    for v in velden:
        print(f"  pv_velden: PVVeld({v.aantal_panelen__0}, azimut__deg={v.azimut__deg:.0f}, "
              f"hellingshoek__deg={v.hellingshoek__deg:.0f})")
    if pg.dakvlakken:
        print(f"bron: {pand.BRONVERMELDING_BAG}; {pand.BRONVERMELDING_3DBAG}")
    else:
        print(f"bron: {pand.BRONVERMELDING_BAG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
