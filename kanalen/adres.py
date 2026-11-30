# SPDX-License-Identifier: EUPL-1.2
"""
adres.py: postcode en huisnummer naar locatie en BAG-id, via de PDOK Locatieserver.

Vult de grootheid ``locatie_lat_lon`` uit het behoefteplan (``kern/behoeften.py``):
de kern gebruikt die voor de zonpositie en voor de interpolatie van het landelijke
weerpakket naar de woning. Het BAG-verblijfsobject-id is de sleutel voor de
volgende stap (``kanalen.pand``).

De Locatieserver is open, zonder sleutel, en staat CORS toe (gemeten 30-11-2026),
dus de browser kan hem rechtstreeks aanroepen.

**Twee valkuilen** (zie ook ``documentatie/adres-en-pandgegevens.md``):

- ``centroide_ll`` is WKT ``POINT(lon lat)``: lengtegraad vóór breedtegraad.
- Een BAG-id heeft 16 cijfers en begint vaak met een nul. Bewaar het als
  **tekst**: als getal verlies je de voorloopnul, en in JavaScript (en Excel)
  ook precisie, want 16 cijfers past niet exact in een double.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

LOCATIESERVER_URL = "https://api.pdok.nl/bzk/locatieserver/search/v3_1/free"

_POSTCODE = re.compile(r"^\d{4}[A-Z]{2}$")
_WKT_POINT = re.compile(r"POINT\(\s*([+-]?\d[\d.]*)\s+([+-]?\d[\d.]*)\s*\)")


@dataclass(frozen=True)
class Adres:
    """Wat de Locatieserver over één adres zegt."""
    lat__degN: float
    lon__degE: float
    bag_vbo_id__str: str          # BAG-verblijfsobject-id, als tekst (zie moduledocstring)
    weergavenaam__str: str


def normaliseer_postcode(postcode: str) -> str:
    """'1234 ab' wordt '1234AB'. Geeft '' als het geen Nederlandse postcode is."""
    schoon = re.sub(r"\s+", "", postcode or "").upper()
    return schoon if _POSTCODE.match(schoon) else ""


def locatieserver_verzoek(postcode: str, huisnummer: str,
                          toevoeging: str = "") -> tuple[str, dict[str, str]]:
    """URL en queryparameters voor één adres. Ophalen doet de schil.

    ``fq=type:adres`` beperkt de zoekresultaten tot adressen (geen straten of
    woonplaatsen), ``rows=1`` tot het beste resultaat.
    """
    pc = normaliseer_postcode(postcode)
    if not pc or not str(huisnummer).strip():
        raise ValueError("postcode en huisnummer zijn nodig")
    q = f"{pc} {str(huisnummer).strip()} {toevoeging.strip()}".strip()
    return LOCATIESERVER_URL, {"q": q, "fq": "type:adres", "rows": "1"}


def lees_locatieserver(data: dict) -> Adres | None:
    """Het eerste adres uit een Locatieserver-antwoord, of None als er niets bruikbaars in staat."""
    docs = (data.get("response") or {}).get("docs") or []
    if not docs:
        return None
    doc = docs[0]
    m = _WKT_POINT.fullmatch((doc.get("centroide_ll") or "").strip())
    if not m:
        return None
    return Adres(
        lat__degN=float(m.group(2)),            # WKT: lon eerst, dan lat
        lon__degE=float(m.group(1)),
        bag_vbo_id__str=str(doc.get("adresseerbaarobject_id") or ""),
        weergavenaam__str=str(doc.get("weergavenaam") or ""),
    )
