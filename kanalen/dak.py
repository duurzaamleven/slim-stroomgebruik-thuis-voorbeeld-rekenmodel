# SPDX-License-Identifier: EUPL-1.2
"""
dak.py: van de dakvlakken uit 3D-BAG naar dakdelen, ruimte voor panelen en een PV-opstelling.

Vult de grootheid ``dakoriëntatie`` uit het behoefteplan (``kern/behoeften.py``)
en levert ``PVVeld``-en die rechtstreeks in ``SimulatieParameters.pv_velden``
passen. Drie stappen, alle drie zonder netwerk:

1. ``dakdelen``: losse dakvlakken samenvoegen tot dakdelen met één richting en
   helling. 3D-BAG knipt een dak vaak op (dakkapel, uitbouw); voor panelen telt
   het samenhangende vlak per richting.
2. ``Dakdeel.max_panelen__0``: hoeveel panelen er ongeveer op een dakdeel passen.
3. ``pv_velden_uit_dak``: een aantal panelen op de gunstigste dakdelen leggen.
   ``dakoriëntatie`` geeft alleen de richting en helling van het gunstigste deel.

**Vuistregels, geen meting.** Hoeveel panelen er echt passen hangt af van
randafstand, schoorstenen, dakramen, schaduw en de vorm van het vlak. Dit weet
daar niets van en rekent met een bruikbaar aandeel van het dakoppervlak. Zeg
tegen een bewoner dus "ruimte voor ongeveer", niet "er passen".
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from kern.parameters import PVVeld

from .pand import Dakvlak

#: Oppervlak van één paneel. Een gangbaar paneel van 400 tot 450 Wp meet ongeveer 1,72 × 1,13 m.
PANEEL_OPPERVLAK__m2: float = 1.95
#: Deel van een schuin dakdeel waar panelen kunnen liggen (randafstand, nok, goot, obstakels).
BENUTTING_SCHUIN__0: float = 0.70
#: Deel van een plat dak, met rijen op onderlinge afstand tegen beschaduwing.
BENUTTING_PLAT__0: float = 0.50
#: Een vlak onder deze helling telt als plat.
HELLING_PLAT__deg: float = 10.0
#: Op een plat dak worden panelen op deze helling en richting gelegd.
PLAT_DAK_HELLING__deg: float = 15.0
PLAT_DAK_AZIMUT__deg: float = 180.0
#: Twee vlakken horen bij hetzelfde dakdeel als richting en helling zo dicht bij elkaar liggen.
SAMENVOEG_AZIMUT__deg: float = 30.0
SAMENVOEG_HELLING__deg: float = 15.0
#: Dakdelen die verder dan dit van het zuiden af liggen, krijgen geen panelen.
MAX_AFWIJKING_ZUID__deg: float = 112.5


@dataclass(frozen=True)
class Dakdeel:
    """Samengevoegde dakvlakken met (ongeveer) dezelfde richting en helling."""
    azimut__deg: float | None     # None = plat
    helling__deg: float
    oppervlak__m2: float
    vlakken__0: int = 1

    @property
    def plat(self) -> bool:
        return self.azimut__deg is None

    @property
    def max_panelen__0(self) -> int:
        benutting = BENUTTING_PLAT__0 if self.plat else BENUTTING_SCHUIN__0
        return int(self.oppervlak__m2 * benutting // PANEEL_OPPERVLAK__m2)

    def omschrijving(self) -> str:
        if self.plat:
            return f"plat dak {self.oppervlak__m2:.0f} m²"
        return (f"{richting(self.azimut__deg)} ({self.azimut__deg:.0f}°) "
                f"{self.oppervlak__m2:.0f} m² op {self.helling__deg:.0f}°")


def hoekverschil__deg(a: float, b: float) -> float:
    """Kleinste verschil tussen twee richtingen, 0 tot 180."""
    d = abs(a - b) % 360.0
    return 360.0 - d if d > 180.0 else d


def richting(azimut__deg: float) -> str:
    """Windrichting in acht stappen: noord, noordoost, ..., noordwest."""
    namen = ("noord", "noordoost", "oost", "zuidoost", "zuid", "zuidwest", "west", "noordwest")
    return namen[int(((azimut__deg % 360.0) + 22.5) // 45.0) % 8]


def _gewogen_richting(paren: list[tuple[float, float]]) -> float:
    """Oppervlakgewogen gemiddelde richting (circulair: 350° en 10° geven 0°, niet 180°)."""
    x = sum(w * math.cos(math.radians(a)) for a, w in paren)
    y = sum(w * math.sin(math.radians(a)) for a, w in paren)
    return math.degrees(math.atan2(y, x)) % 360.0


def _is_plat(v: Dakvlak) -> bool:
    return v.azimut__deg is None or v.helling__deg < HELLING_PLAT__deg


def dakdelen(vlakken: tuple[Dakvlak, ...] | list[Dakvlak]) -> list[Dakdeel]:
    """Voeg dakvlakken samen tot dakdelen, van groot naar klein."""
    groepen: list[list[Dakvlak]] = []
    for v in sorted(vlakken, key=lambda v: -v.oppervlak__m2):
        for g in groepen:
            if _is_plat(v) and _is_plat(g[0]):
                g.append(v)
                break
            if (not _is_plat(v) and not _is_plat(g[0])
                    and hoekverschil__deg(v.azimut__deg, g[0].azimut__deg) <= SAMENVOEG_AZIMUT__deg
                    and abs(v.helling__deg - g[0].helling__deg) <= SAMENVOEG_HELLING__deg):
                g.append(v)
                break
        else:
            groepen.append([v])
    uit = []
    for g in groepen:
        opp = sum(v.oppervlak__m2 for v in g)
        helling = sum(v.helling__deg * v.oppervlak__m2 for v in g) / opp
        az = None if _is_plat(g[0]) else _gewogen_richting(
            [(v.azimut__deg, v.oppervlak__m2) for v in g])
        uit.append(Dakdeel(az, round(helling, 1), round(opp, 1), len(g)))
    return sorted(uit, key=lambda d: -d.oppervlak__m2)


def _gunst(d: Dakdeel) -> float:
    """Rangorde voor het leggen van panelen: zuid en steil genoeg eerst, plat in het midden."""
    if d.plat:
        return 0.0
    return (math.cos(math.radians(hoekverschil__deg(d.azimut__deg, 180.0)))
            * math.sin(math.radians(max(d.helling__deg, 1.0))))


def _bruikbaar(delen: list[Dakdeel]) -> list[Dakdeel]:
    """Dakdelen die panelen kunnen krijgen, gunstigste eerst."""
    ok = [d for d in delen
          if d.plat or hoekverschil__deg(d.azimut__deg, 180.0) <= MAX_AFWIJKING_ZUID__deg]
    return [d for d in sorted(ok, key=_gunst, reverse=True) if d.max_panelen__0 > 0]


def _veld_op(d: Dakdeel, aantal: int) -> PVVeld:
    if d.plat:
        return PVVeld(aantal, PLAT_DAK_AZIMUT__deg, PLAT_DAK_HELLING__deg)
    return PVVeld(aantal, float(round(d.azimut__deg)), d.helling__deg)


def max_panelen__0(delen: list[Dakdeel]) -> int:
    """Ruimte voor ongeveer zoveel panelen op alle bruikbare dakdelen samen (niet op het noorden)."""
    return sum(d.max_panelen__0 for d in _bruikbaar(delen))


def dakorientatie(delen: list[Dakdeel]) -> tuple[float, float] | None:
    """(azimut__deg, helling__deg) van het gunstigste bruikbare dakdeel, of None.

    Dit is de grootheid ``dakoriëntatie`` uit het behoefteplan. Een plat dak
    geeft de richting en helling waarop panelen daar gelegd worden.
    """
    b = _bruikbaar(delen)
    if not b:
        return None
    v = _veld_op(b[0], 1)
    return v.azimut__deg, v.hellingshoek__deg


def pv_velden_uit_dak(delen: list[Dakdeel],
                      aantal: int) -> tuple[tuple[PVVeld, ...], list[str]]:
    """Leg ``aantal`` panelen op de gunstigste dakdelen. Geeft de velden en meldingen.

    Het gunstigste dakdeel eerst vol, dan het volgende. Passen ze niet, dan
    komen de overige op het gunstigste deel, met een melding.
    """
    b = _bruikbaar(delen)
    if not b:
        return (), ["geen dakdeel uit 3D-BAG dat geschikt is voor panelen"]
    velden: list[PVVeld] = []
    rest = aantal
    for d in b:
        if rest <= 0:
            break
        n = min(rest, d.max_panelen__0)
        velden.append(_veld_op(d, n))
        rest -= n
    meldingen: list[str] = []
    if rest > 0:
        meldingen.append(f"{aantal} panelen passen niet op het dak (ruimte voor ongeveer "
                         f"{aantal - rest}); de overige {rest} op het gunstigste dakdeel gelegd")
        e = velden[0]
        velden[0] = PVVeld(e.aantal_panelen__0 + rest, e.azimut__deg, e.hellingshoek__deg)
    return tuple(velden), meldingen


def dak_samenvatting(delen: list[Dakdeel]) -> str:
    """Eén regel: de dakdelen met de ruimte voor panelen."""
    if not delen:
        return "geen dakvlakken in 3D-BAG"
    return "; ".join(f"{d.omschrijving()}, ruimte voor ongeveer {d.max_panelen__0} panelen"
                     for d in delen)
