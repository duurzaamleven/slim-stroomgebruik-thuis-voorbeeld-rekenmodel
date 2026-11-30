# SPDX-License-Identifier: EUPL-1.2
"""
pand.py: het pand van een adres uit BAG en 3D-BAG, met de dakvlakken.

Drie verzoeken na elkaar, elk met een sleutel uit het vorige antwoord:

1. **BAG-verblijfsobject** (OGC API van PDOK) op het id uit ``kanalen.adres``:
   gebruiksoppervlak en de link naar het pand (``pand.href``);
2. **BAG-pand** via die link: pand-id, bouwjaar, aantal verblijfsobjecten;
3. **3D-BAG** op het pand-id: de gemeten geometrie, met per dakvlak de helling
   en de richting (LoD 2.2).

Alle drie zijn open, zonder sleutel, en staan CORS toe (gemeten 30-11-2026).
3D-BAG valt onder CC BY 4.0: toon ``BRONVERMELDING_3DBAG`` in de app als je de
gegevens gebruikt.

**Wat dit wel en niet zegt.** Een pand is geen woning. Staan er meer
verblijfsobjecten in het pand (een flat, een rij boven winkels), dan horen de
dakvlakken bij het hele gebouw; ``Pandgegevens.eengezins`` zegt of dat zo is.
Een nieuw pand kan nog in BAG staan maar niet in 3D-BAG.

**Herkomst.** Dezelfde route gebruiken AnonyMate
(https://github.com/anonymate-nl/anonymate, EUPL-1.2) en de NeedForHeat
GearUp-app in de fork van energiegedrag-nl
(https://github.com/energiegedrag-nl/needforheat-gearup-app,
``apps/expo/src/lib/heatSignature/publicData.ts``, Apache-2.0). Deze code is
een vereenvoudigde versie van die in het simulatiemodel van Kenniscentrum
Duurzaam Leven; het uitlezen van de dakvlakken is daar nieuw geschreven.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

BAG_OGC_URL = "https://api.pdok.nl/kadaster/bag/ogc/v2/collections"
BAG3D_URL = "https://api.3dbag.nl/collections/pand/items"

BRONVERMELDING_BAG = "BAG (Kadaster, via PDOK)"
BRONVERMELDING_3DBAG = "3DBAG (TU Delft en 3DGI), CC BY 4.0"


@dataclass(frozen=True)
class Dakvlak:
    """Eén dakvlak uit 3D-BAG (LoD 2.2).

    ``azimut__deg`` volgt dezelfde conventie als ``kern.parameters.PVVeld``:
    0 = noord, met de klok mee, zuid = 180. Bij een (bijna) plat vlak is de
    richting betekenisloos; dan is hij None.
    """
    azimut__deg: float | None
    helling__deg: float
    oppervlak__m2: float          # het schuine oppervlak, niet de projectie op de grond


@dataclass(frozen=True)
class Pandgegevens:
    """Wat BAG en 3D-BAG over het pand van één verblijfsobject zeggen. Ontbrekend = None."""
    bag_vbo_id__str: str
    pand_id__str: str = ""
    bouwjaar__AD: int | None = None
    gebruiksoppervlak__m2: float | None = None
    verblijfsobjecten_in_pand__0: int | None = None
    bouwlagen__0: int | None = None
    gebouwhoogte__m: float | None = None
    dakvlakken: tuple[Dakvlak, ...] = ()
    meldingen: tuple[str, ...] = ()

    @property
    def eengezins(self) -> bool:
        """Eén verblijfsobject in het pand: dan hoort het dak bij deze ene woning."""
        return self.verblijfsobjecten_in_pand__0 == 1


# ── Verzoeken (de schil haalt op) ─────────────────────────────────────────────

def bag_verblijfsobject_verzoek(bag_vbo_id: str) -> tuple[str, dict[str, str]]:
    """URL en queryparameters voor het BAG-verblijfsobject."""
    return f"{BAG_OGC_URL}/verblijfsobject/items", {"identificatie": str(bag_vbo_id), "f": "json"}


def bag_pand_verzoek(pand_href: str) -> tuple[str, dict[str, str]]:
    """URL en queryparameters voor het pand; de URL komt uit het verblijfsobject."""
    return pand_href, {"f": "json"}


def bag3d_verzoek(pand_id: str) -> tuple[str, dict[str, str]]:
    """URL voor 3D-BAG; het pand-id komt uit het BAG-pand."""
    return f"{BAG3D_URL}/NL.IMBAG.Pand.{pand_id}", {}


# ── Uitlezen ──────────────────────────────────────────────────────────────────

def _getal(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) else x


def lees_bag_verblijfsobject(data: dict) -> dict:
    """Gebruiksoppervlak en de link naar het pand. Leeg dict als het id onbekend is."""
    features = data.get("features") or ([data] if "properties" in data else [])
    if not features:
        return {}
    p = features[0].get("properties", {})
    hrefs = p.get("pand.href") or []
    return {
        "gebruiksoppervlak__m2": _getal(p.get("oppervlakte")),
        "pand_href": hrefs[0] if hrefs else "",
        "aantal_panden": len(hrefs),
    }


def lees_bag_pand(data: dict) -> dict:
    """Pand-id (als tekst), bouwjaar en het aantal verblijfsobjecten."""
    p = data.get("properties", data)
    bouwjaar = _getal(p.get("bouwjaar"))
    aantal = _getal(p.get("aantal_verblijfsobjecten"))
    return {
        "pand_id__str": str(p.get("identificatie") or ""),
        "bouwjaar__AD": int(bouwjaar) if bouwjaar else None,
        "verblijfsobjecten_in_pand__0": int(aantal) if aantal is not None else None,
    }


def _polygoonoppervlak__m2(punten) -> float:
    """Oppervlak van een vlakke 3D-polygoon (halve lengte van de som van de kruisproducten)."""
    nx = ny = nz = 0.0
    n = len(punten)
    for i in range(n):
        x1, y1, z1 = punten[i]
        x2, y2, z2 = punten[(i + 1) % n]
        nx += y1 * z2 - z1 * y2
        ny += z1 * x2 - x1 * z2
        nz += x1 * y2 - y1 * x2
    return 0.5 * math.sqrt(nx * nx + ny * ny + nz * nz)


#: Onder deze helling heeft een dakvlak geen zinvolle richting.
HELLING_ZONDER_RICHTING__deg: float = 1.0


def _dakvlakken(feature: dict, transform: dict) -> tuple[Dakvlak, ...]:
    """De dakvlakken uit de LoD 2.2-geometrie, met helling en richting zoals 3D-BAG ze meet.

    CityJSON slaat hoekpunten op als gehele getallen; de echte coördinaat is
    ``waarde * scale + translate`` (uit ``metadata.transform``). Het oppervlak
    rekenen we zelf uit de buitenste ring van elk vlak; gaten (dakramen) laten
    we weg, dat scheelt weinig.
    """
    schaal = transform.get("scale", [1, 1, 1])
    verschuif = transform.get("translate", [0, 0, 0])
    hoekpunten = [tuple(v[i] * schaal[i] + verschuif[i] for i in range(3))
                  for v in feature.get("vertices", [])]
    vlakken: list[Dakvlak] = []
    for obj in feature.get("CityObjects", {}).values():
        for geo in obj.get("geometry", []):
            if str(geo.get("lod")) != "2.2" or not geo.get("semantics"):
                continue
            surfaces = geo["semantics"]["surfaces"]
            for schil, waarden in zip(geo.get("boundaries", []), geo["semantics"]["values"]):
                for ringen, si in zip(schil, waarden):
                    if si is None or surfaces[si].get("type") != "RoofSurface":
                        continue
                    s = surfaces[si]
                    helling = _getal(s.get("b3_hellingshoek"))
                    if helling is None:
                        continue
                    azimut = _getal(s.get("b3_azimut"))
                    opp = _polygoonoppervlak__m2([hoekpunten[i] for i in ringen[0]])
                    vlakken.append(Dakvlak(
                        azimut if helling >= HELLING_ZONDER_RICHTING__deg else None, helling, opp))
    return tuple(vlakken)


def lees_3dbag(data: dict) -> dict:
    """Bouwlagen, gebouwhoogte en dakvlakken uit een 3D-BAG-antwoord (CityJSONFeature)."""
    feature = data.get("feature", data)
    transform = (data.get("metadata") or {}).get("transform") or feature.get("transform") or {}
    attrs: dict = {}
    for obj in feature.get("CityObjects", {}).values():
        if obj.get("type") == "Building":
            attrs = obj.get("attributes", {})
            break
    maaiveld = _getal(attrs.get("b3_h_maaiveld"))
    dak_max = _getal(attrs.get("b3_h_dak_max"))
    bouwlagen = _getal(attrs.get("b3_bouwlagen"))          # kan null zijn
    return {
        "bouwlagen__0": int(bouwlagen) if bouwlagen else None,
        "gebouwhoogte__m": (round(dak_max - maaiveld, 2)
                            if dak_max is not None and maaiveld is not None else None),
        "dakvlakken": _dakvlakken(feature, transform),
    }


def stel_samen(bag_vbo_id: str, verblijfsobject: dict, pand: dict | None,
               bag3d: dict | None) -> Pandgegevens:
    """Van de drie ruwe antwoorden naar één ``Pandgegevens``. ``pand`` en ``bag3d`` mogen None zijn."""
    vbo = lees_bag_verblijfsobject(verblijfsobject)
    meldingen: list[str] = []
    if vbo.get("aantal_panden", 1) > 1:
        meldingen.append("verblijfsobject ligt in meer dan één pand; het eerste pand gebruikt")
    velden = lees_bag_pand(pand) if pand else {}
    if bag3d:
        velden.update(lees_3dbag(bag3d))
    elif velden.get("pand_id__str"):
        meldingen.append("pand staat (nog) niet in 3D-BAG; alleen BAG gebruikt")
    p = Pandgegevens(bag_vbo_id__str=str(bag_vbo_id),
                     gebruiksoppervlak__m2=vbo.get("gebruiksoppervlak__m2"), **velden)
    if p.verblijfsobjecten_in_pand__0 and p.verblijfsobjecten_in_pand__0 > 1 and p.dakvlakken:
        meldingen.append(f"pand heeft {p.verblijfsobjecten_in_pand__0} verblijfsobjecten; "
                         "het dak hoort bij het hele gebouw, niet bij deze ene woning")
    return Pandgegevens(**{**p.__dict__, "meldingen": tuple(meldingen)})
