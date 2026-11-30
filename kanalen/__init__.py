# SPDX-License-Identifier: EUPL-1.2
"""
kanalen: van het antwoord van een open bron naar een grootheid uit het behoefteplan.

Het behoefteplan (``kern/behoeften.py``) noemt **grootheden**, nooit een kanaal:
de kern vraagt ``locatie_lat_lon`` of ``dakoriëntatie``, en de schil (CLI nu,
WattDeFlex in de browser) zoekt uit waar die vandaan komen. Deze map laat zien
hoe dat voor het adres gaat, met drie open bronnen zonder sleutel:

- **PDOK Locatieserver**: postcode en huisnummer naar lat/lon en het
  BAG-verblijfsobject-id (``kanalen.adres``);
- **BAG** via de OGC API van PDOK: het pand, bouwjaar en aantal woningen in het
  pand (``kanalen.pand``);
- **3D-BAG** (TU Delft en 3DGI, CC BY 4.0): de gemeten dakvlakken met helling
  en richting (``kanalen.pand``), en daarvan dakdelen, ruimte voor panelen en
  een PV-opstelling (``kanalen.dak``).

**Ophalen doet de schil, uitlezen doet deze map.** Elke module geeft de URL en
de queryparameters die je moet opvragen, en een functie die het JSON-antwoord
uitleest. Hier zit geen netwerk en geen bestands-I/O in (dezelfde eis als voor
``kern/``, bewaakt door ``distributie/test_allowlist.py``). Zo werkt dezelfde
code in de CLI (``schil/adres.py`` haalt op met ``urllib``) en in de browser
(``fetch`` in JavaScript of PyScript, daarna het antwoord aan deze functies
geven). Alle drie de bronnen staan CORS toe; zie
``documentatie/adres-en-pandgegevens.md`` voor de ervaringen en valkuilen.

**Privacy.** Wat hier binnenkomt hoort bij één adres. In de browser blijft het
daar; in deze repo staan alleen verzonnen panden (zie de tests).
"""
