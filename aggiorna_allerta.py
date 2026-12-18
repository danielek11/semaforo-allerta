"""Scarica i bollettini DPC (criticita' + vigilanza) per un comune e salva un piccolo JSON per l'ESP32.

Le coordinate si ricavano da sole dal nome del comune (OpenStreetMap/Nominatim).
Se la ricerca fallisce si usano quelle di riserva qui sotto.
Dati: Dipartimento della Protezione Civile - Presidenza del Consiglio dei Ministri (CC BY 4.0)
"""
import asyncio
import datetime as dt
import json
import unicodedata
import urllib.parse
import urllib.request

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


def ascii_(testo: str) -> str:
    """Toglie gli accenti: il font del display non li disegna."""
    return unicodedata.normalize("NFKD", testo).encode("ascii", "ignore").decode()


def clamp(valore: int, minimo: int, massimo: int) -> int:
    return max(minimo, min(massimo, valore))


# AlertLevel: GREEN=1, YELLOW=2, ORANGE=3, RED=4  ->  0 nessuna, 1 gialla, 2 arancione, 3 rossa
def livello(level) -> int:
    return clamp(int(level) - 1, 0, 3)


def rischi(day) -> str:
    """Tipi di rischio al livello piu' alto del giorno (vuoto se nessuna allerta)."""
    if not day.level.is_alert:
        return ""
    nomi = [RISCHI.get(str(r.type), str(r.type).upper())
            for r in day.risks if r.is_alert and r.level == day.level]
    return " ".join(nomi)


async def main() -> None:
    lat, lon = coordinate_comune(COMUNE)
    luogo = Location(lat, lon, municipality=COMUNE)
    async with DpcClient() as dpc:
        criticita = await dpc.get_criticality(luogo)
        try:
            vigilanza = await dpc.get_vigilance(luogo)
        except Exception as err:  # la vigilanza e' accessoria: senza, si mostra N/D
            print(f"Vigilanza non disponibile ({err})")
            vigilanza = None

    oggi = rome_date()
    giorni = {"oggi": oggi, "domani": oggi + dt.timedelta(days=1)}
    out = {"data_oggi": oggi.isoformat(), "bollettino": criticita.id,
           "fonte": "Dipartimento della Protezione Civile",
           "zona_a": "", "zona_v": ""}
    for nome in giorni:
        out.update({nome: 0, f"c_{nome}": 0, f"h_{nome}": 0, f"t_{nome}": 0,
                    f"i_{nome}": 0, f"p_{nome}": 5, f"f_{nome}": -1,
                    f"v_{nome}": "", f"rischio_{nome}": ""})

    # Criticita' / allerte: si usa la DATA reale del giorno, non la posizione nel bollettino
    # (dopo mezzanotte il bollettino di ieri vale ancora per "oggi")
    for day in criticita.days:
        for nome, data in giorni.items():
            if day.date != data:
                continue
            out[nome] = livello(day.level)
            out[f"c_{nome}"] = clamp(int(day.criticality) - 1, 0, 3)
            out[f"h_{nome}"] = livello(day.hydrogeological.level)
            out[f"t_{nome}"] = livello(day.thunderstorms.level)
            out[f"i_{nome}"] = livello(day.hydraulic.level)
            out[f"rischio_{nome}"] = rischi(day)
            out[f"v_{nome}"] = day.valid_until.strftime("%d/%m %H:%M")
            out["zona_a"] = ascii_(day.zone)

    # Vigilanza meteo: precipitazioni e fenomeni nelle vicinanze
    if vigilanza is not None:
        for day in vigilanza.days:
            for nome, data in giorni.items():
                if day.date != data:
                    continue
                out[f"p_{nome}"] = clamp(int(day.precipitation) - 1, 0, 4) \
                    if int(day.precipitation) > 0 else 5
                out[f"f_{nome}"] = len(day.phenomena)
                out["zona_v"] = ascii_(day.zone)

    with open("allerta.json", "w") as f:
        json.dump(out, f)
    print(out)


asyncio.run(main())
