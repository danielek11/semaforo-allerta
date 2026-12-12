"""Scarica il bollettino DPC per un comune e salva un piccolo JSON per l'ESP32.

Le coordinate si ricavano da sole dal nome del comune (OpenStreetMap/Nominatim).
Se la ricerca fallisce si usano quelle di riserva qui sotto.
Dati: Dipartimento della Protezione Civile - Presidenza del Consiglio dei Ministri (CC BY 4.0)
"""
import asyncio
import json
import urllib.parse
import urllib.request

import datetime as dt

from aiodpc import DpcClient, Location, rome_date

COMUNE = "Guidonia Montecelio"
RISERVA = (41.9967, 12.7283)  # coordinate di riserva (circa Guidonia)
USER_AGENT = "semaforo-allerta-meteo (progetto personale)"


def coordinate_comune(nome: str) -> tuple[float, float]:
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": f"{nome}, Italia", "format": "json", "limit": 1}
    )
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=20) as r:
            dati = json.load(r)
        return float(dati[0]["lat"]), float(dati[0]["lon"])
    except Exception as err:  # rete, risposta vuota, ecc.
        print(f"Geocoding fallito ({err}), uso coordinate di riserva")
        return RISERVA


RISCHI = {"hydrogeological": "IDROGEOLOGICO", "hydraulic": "IDRAULICO",
          "thunderstorms": "TEMPORALI"}


def rischi(day) -> str:
    """Tipi di rischio al livello piu' alto del giorno (vuoto se nessuna allerta)."""
    if not day.level.is_alert:
        return ""
    nomi = [RISCHI.get(str(r.type), str(r.type).upper())
            for r in day.risks if r.is_alert and r.level == day.level]
    return " ".join(nomi)


# 0 = nessuna allerta, 1 = gialla, 2 = arancione, 3 = rossa
def livello(day) -> int:
    return max(0, int(day.level) - 1)  # AlertLevel: GREEN=1, YELLOW=2, ...


async def main() -> None:
    lat, lon = coordinate_comune(COMUNE)
    async with DpcClient() as dpc:
        bollettino = await dpc.get_criticality(Location(lat, lon, municipality=COMUNE))
    oggi = rome_date()
    out = {"oggi": 0, "domani": 0,
           "rischio_oggi": "", "rischio_domani": "", "data_oggi": oggi.isoformat(),
           "bollettino": bollettino.id,
           "fonte": "Dipartimento della Protezione Civile"}
    for day in bollettino.days:
        # si guarda la DATA reale del giorno, non la sua posizione nel bollettino:
        # dopo mezzanotte il bollettino di ieri vale ancora per "oggi"
        if day.date == oggi:
            out["oggi"] = livello(day)
            out["rischio_oggi"] = rischi(day)
        elif day.date == oggi + dt.timedelta(days=1):
            out["domani"] = livello(day)
            out["rischio_domani"] = rischi(day)
    with open("allerta.json", "w") as f:
        json.dump(out, f)
    print(out)


asyncio.run(main())
