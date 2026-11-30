# Van adres naar invoer: ervaringen met PDOK, BAG en 3D-BAG

Deze notitie hoort bij `kanalen/` en `schil/adres.py`. Ze beschrijft hoe je van een postcode en
huisnummer komt tot invoer voor de rekenkern, en wat we daarbij in het simulatiemodel van
Kenniscentrum Duurzaam Leven zijn tegengekomen. De code hier is een vereenvoudigde versie van die
in dat model.

## Het idee: de kern vraagt grootheden, de schil zoekt de bron

Het behoefteplan (`kern/behoeften.py`) noemt grootheden, nooit een bron. Twee daarvan kunnen uit
het adres komen:

| grootheid | wat de kern ermee doet | bron in `kanalen/` |
|---|---|---|
| `locatie_lat_lon` | zonpositie, en het landelijke weerpakket naar de woning interpoleren | `adres.lees_locatieserver` |
| `dakoriëntatie` | richting en helling van de panelen | `dak.dakorientatie`, of meteen `dak.pv_velden_uit_dak` |

`kanalen/` geeft per bron het verzoek (URL en queryparameters) en een functie die het
JSON-antwoord uitleest. Ophalen doet de schil. Daardoor werkt dezelfde code in de CLI en in de
browser, en zit er geen netwerk in `kanalen/` (de allowlist-test bewaakt dat, net als voor de
kern).

## De keten

```
postcode + huisnummer
  └─ PDOK Locatieserver ──> lat/lon, BAG-verblijfsobject-id         (kanalen.adres)
       └─ BAG verblijfsobject ──> gebruiksoppervlak, link naar pand  (kanalen.pand)
            └─ BAG pand ──> pand-id, bouwjaar, aantal woningen in pand
                 └─ 3D-BAG ──> dakvlakken met helling en richting
                      └─ dakdelen, ruimte voor panelen, PVVeld-en   (kanalen.dak)
```

Vier verzoeken na elkaar; elk gebruikt een sleutel uit het vorige antwoord. Probeer het met
`python -m schil.adres --postcode 1234AB --huisnummer 1`.

## Welke bronnen de browser rechtstreeks mag aanroepen

Gemeten op 30-11-2026 met een `Origin`-header van de acceptatieomgeving:

| bron | sleutel nodig | CORS | in de browser? |
|---|---|---|---|
| PDOK Locatieserver (`api.pdok.nl/bzk/locatieserver`) | nee | `Access-Control-Allow-Origin: *` | ja |
| BAG OGC API (`api.pdok.nl/kadaster/bag/ogc/v2`) | nee | `*` | ja |
| 3D-BAG (`api.3dbag.nl`) | nee | `*` | ja |
| EAN-codeboek (`gateway.edsn.nl`), voor de netbeheerder | nee | geen CORS-header | nee |
| EP-Online openbare API (`public.ep-online.nl`) | ja, persoonlijk | geen antwoord op preflight | nee |

**EP-Online** (het energielabel) zit daarom niet in `kanalen/`. Naast de ontbrekende CORS is de
API-sleutel volgens de voorwaarden persoonlijk en mag je labelgegevens niet per woning aan derden
verstrekken. Een proxy op onze server past daar niet bij. Het simulatiemodel gebruikt het label
alleen lokaal, met de eigen sleutel van de gebruiker. Voor niet-openbare labeldata (de
SecureEnergielabelApi van RVO) is Digikoppeling nodig, en dat kan alleen vanaf een server.

**EAN-codeboek**: zonder CORS kan de browser de netbeheerder niet zelf opzoeken. Voor de kern is
die nu niet nodig.

## Valkuilen

1. **Lengtegraad vóór breedtegraad.** `centroide_ll` uit de Locatieserver is WKT
   `POINT(lon lat)`. Omgedraaid kom je in de Indische Oceaan uit.
2. **Een BAG-id is tekst, geen getal.** Het heeft 16 cijfers en begint vaak met een nul
   (`0344…`). Als getal verlies je de voorloopnul, en in JavaScript ook precisie: 16 cijfers zit
   boven 2⁵³, de grens van wat een `number` exact kan bevatten. Excel heeft hetzelfde probleem.
3. **Een woning is geen pand.** In een flat of een rij boven winkels liggen veel
   verblijfsobjecten in één pand; de dakvlakken horen dan bij het hele gebouw. Kijk naar
   `Pandgegevens.eengezins` en toon de melding die `stel_samen` dan geeft. Een rijtjeshuis is in
   de BAG meestal wel een eigen pand.
4. **Soms meer dan één pand.** Een verblijfsobject kan in meer panden liggen (`pand.href` is een
   lijst). We nemen het eerste en melden dat.
5. **Nieuwbouw staat nog niet in 3D-BAG.** 3D-BAG loopt achter op de BAG; dan geeft het verzoek
   een fout en heb je alleen de BAG-gegevens. Ook gaf 3D-BAG bij ons een keer een foutantwoord
   (`code`, `description`, `name`) dat bij opnieuw proberen goed ging.
6. **CityJSON-coördinaten zijn gecomprimeerd.** De hoekpunten staan als gehele getallen; de echte
   coördinaat (in RD, meters) is `waarde × scale + translate`, uit `metadata.transform`. Voor
   oppervlakken maakt dat uit; voor hellingen niet.
7. **Neem LoD 2.2.** Een `BuildingPart` heeft geometrie in LoD 1.2, 1.3 en 2.2. Alleen 2.2 heeft
   dakvlakken met `b3_hellingshoek` en `b3_azimut`. Het `Building`-object zelf heeft de
   attributen (`b3_h_maaiveld`, `b3_h_dak_max`, `b3_bouwlagen`, die laatste kan `null` zijn).
8. **Azimut-conventie.** 3D-BAG en `PVVeld` gebruiken allebei 0 = noord, met de klok mee,
   zuid = 180. Bij een (bijna) plat vlak is de richting betekenisloos.
9. **Richtingen gemiddeld je rond de cirkel.** 350° en 10° geven 0°, niet 180°.
   `dak._gewogen_richting` doet dat goed.
10. **Bronvermelding.** 3D-BAG valt onder CC BY 4.0: toon de naamsvermelding
    (`pand.BRONVERMELDING_3DBAG`) in de app.

## Van dak naar panelen: vuistregels

`kanalen.dak` voegt dakvlakken samen tot dakdelen (zelfde richting binnen 30°, helling binnen
15°) en rekent met een paneel van 1,95 m² en een bruikbaar aandeel van 70 % (schuin) of 50 %
(plat, rijen met tussenruimte). Dakdelen die meer dan 112,5° van het zuiden af liggen, krijgen
geen panelen. Dat zijn vuistregels, geen meting: schoorstenen, dakramen, schaduw en de vorm van
het vlak kent dit niet. Zeg tegen een bewoner dus "ruimte voor ongeveer", niet "er passen".

## In de browser

De drie bronnen hebben CORS, dus `fetch` werkt rechtstreeks. Twee manieren:

**Ophalen in JavaScript, uitlezen in Python (PyScript/Pyodide).** De functies in `kanalen/`
nemen een gewone `dict`; geef het JSON-antwoord door, bijvoorbeeld:

```python
# in PyScript, na: from pyodide.http import pyfetch
from kanalen import adres, pand, dak
import urllib.parse

async def haal(verzoek):
    url, params = verzoek
    if params:
        url += "?" + urllib.parse.urlencode(params)
    resp = await pyfetch(url, headers={"Accept": "application/json"})
    return await resp.json()

a = adres.lees_locatieserver(await haal(adres.locatieserver_verzoek("1234AB", "1")))
vbo = await haal(pand.bag_verblijfsobject_verzoek(a.bag_vbo_id__str))
...
```

**Alles in TypeScript.** Dan is `kanalen/` de specificatie: dezelfde URL's, dezelfde velden,
dezelfde valkuilen. De tests in `tests/test_kanalen.py` (met een verzonnen pand) laten zien wat
eruit moet komen.

Wat de gebruiker intypt en wat terugkomt, hoort bij één adres. Stuur het niet naar een eigen
server en log het niet; de bronnen zelf zien het verzoek natuurlijk wel.

## Wie dit al eerder deed

- **AnonyMate** (<https://github.com/anonymate-nl/anonymate>, EUPL-1.2): dezelfde route voor
  BAG en 3D-BAG, en EP-Online.
- **NeedForHeat GearUp-app**, fork van energiegedrag-nl
  (<https://github.com/energiegedrag-nl/needforheat-gearup-app>, Apache-2.0):
  `apps/expo/src/lib/heatSignature/publicData.ts` haalt BAG, 3D-BAG en EP-Online op in
  TypeScript; `BuildingProfileProgressScreen.tsx` laat zien hoe je de woningtype afleidt met de
  buren in 3D-BAG.
