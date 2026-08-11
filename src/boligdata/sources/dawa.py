"""DAWA — adressevask og opslag fra adresse til BFE-nummer.

⚠️ DAWA lukker 17. august 2026 og migreres til Datafordeleren/Dataforsyningen.
Alt DAWA-specifikt ligger i dette modul, så udskiftningen bliver ét sted.
Se docs/02-kilder.md §B4.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Self

import httpx

log = logging.getLogger(__name__)

BASE_URL = "https://api.dataforsyningen.dk"

# Under denne konfidens er datavasken ikke til at stole på, og en forkert
# adresse forplanter sig til forkert BFE, forkert bygning og forkert areal.
MIN_KONFIDENS = 0.9


@dataclass(frozen=True)
class Adresse:
    adgangsadresse_id: str
    vejnavn: str | None
    husnr: str | None
    postnr: str | None
    postby: str | None
    kommunekode: str | None
    kommune: str | None
    lat: float | None
    lon: float | None
    konfidens: float


class DawaKlient:
    def __init__(self, timeout: float = 30.0) -> None:
        self._klient = httpx.Client(base_url=BASE_URL, timeout=timeout)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._klient.close()

    def vask(self, adressetekst: str) -> Adresse | None:
        """Datavask en fritekstadresse til en adgangsadresse.

        CVR-adresser er ofte upræcise eller er administrators adresse — derfor
        afvises alt under MIN_KONFIDENS frem for at gætte.
        """
        if not adressetekst or not adressetekst.strip():
            return None

        svar = self._klient.get(
            "/datavask/adgangsadresser", params={"betegnelse": adressetekst}
        )
        svar.raise_for_status()
        data = svar.json()

        resultater = data.get("resultater") or []
        if not resultater:
            return None

        kategori = data.get("kategori", "C")
        konfidens = {"A": 1.0, "B": 0.9, "C": 0.5}.get(kategori, 0.5)
        if len(resultater) > 1:
            konfidens -= 0.2
        if konfidens < MIN_KONFIDENS:
            log.debug("adresse afvist (%s, kategori %s): %s", konfidens, kategori, adressetekst)
            return None

        return _til_adresse(resultater[0].get("adresse") or {}, konfidens)

    def bfe_for_adresse(self, adgangsadresse_id: str) -> list[int]:
        """Slå BFE-numre op for en adgangsadresse via dens jordstykke."""
        svar = self._klient.get(f"/adgangsadresser/{adgangsadresse_id}")
        svar.raise_for_status()
        jordstykke = (svar.json() or {}).get("jordstykke") or {}
        bfe = jordstykke.get("bfenummer")
        return [int(bfe)] if bfe else []

    def adresser_paa_bfe(self, bfe_nummer: int) -> list[dict]:
        """Alle adgangsadresser på en ejendom — grundlag for antal opgange."""
        svar = self._klient.get("/adgangsadresser", params={"bfenummer": bfe_nummer})
        svar.raise_for_status()
        return svar.json() or []


def _til_adresse(a: dict, konfidens: float) -> Adresse | None:
    if not a.get("id"):
        return None
    return Adresse(
        adgangsadresse_id=a["id"],
        vejnavn=a.get("vejnavn"),
        husnr=a.get("husnr"),
        postnr=a.get("postnr"),
        postby=a.get("postnrnavn"),
        kommunekode=a.get("kommunekode"),
        kommune=a.get("kommunenavn"),
        lat=a.get("y"),
        lon=a.get("x"),
        konfidens=konfidens,
    )
