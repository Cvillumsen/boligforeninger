"""Datafordeleren — BBR, Matriklen og Ejerfortegnelsen.

Tjenestebruger oprettes på datafordeler.dk/administration. Gratis.
Se docs/02-kilder.md §B1-B3.

⚠️ REST-tjenesterne udfases ultimo 2026. Til fuldudtræk af 20.000 foreningers
bygninger bør fildownload bruges i stedet — se ``bemaerk_fildownload`` nederst.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Self

import httpx

# Parsefunktionerne nederst er rene og testes uden netværk mod gemte svar.

log = logging.getLogger(__name__)

BASE_URL = "https://services.datafordeler.dk"
BBR_PATH = "/BBR/BBRPublic/1/rest"
MATRIKEL_PATH = "/MATRIKLEN2/Matrikel/2.0.0/REST"
EJF_PATH = "/EJF/Ejerfortegnelsen/1/REST"


@dataclass
class Bygning:
    id: str
    bfe_nummer: int | None = None
    anvendelse_kode: str | None = None
    opfoerelsesaar: int | None = None
    ombygningsaar: int | None = None
    bebygget_areal_m2: int | None = None
    samlet_bygningsareal_m2: int | None = None
    boligareal_m2: int | None = None
    erhvervsareal_m2: int | None = None
    antal_etager: int | None = None
    tagdaekning_kode: str | None = None
    ydervaeg_kode: str | None = None
    varmeinstallation_kode: str | None = None
    adgangsadresse_id: str | None = None
    geo_lat: float | None = None
    geo_lon: float | None = None


@dataclass
class Jordstykke:
    bfe_nummer: int | None
    matrikelnummer: str | None
    ejerlav_kode: str | None
    ejerlav_navn: str | None
    grundareal_m2: int | None
    vejareal_m2: int | None


@dataclass
class Ejerskab:
    bfe_nummer: int
    ejer_navn: str | None
    ejer_cvr: int | None
    ejer_er_person: bool
    ejerforhold: str | None


class DatafordelerKlient:
    def __init__(self, bruger: str, kode: str, timeout: float = 60.0) -> None:
        self._auth = {"username": bruger, "password": kode}
        self._klient = httpx.Client(base_url=BASE_URL, timeout=timeout)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._klient.close()

    def _hent(self, sti: str, **params: Any) -> Any:
        svar = self._klient.get(sti, params={**self._auth, **params, "format": "json"})
        svar.raise_for_status()
        return svar.json()

    # ------------------------------------------------------------------ BBR

    def bygninger_paa_bfe(self, bfe_nummer: int) -> list[Bygning]:
        data = self._hent(f"{BBR_PATH}/bygning", BFENummer=bfe_nummer, Status="7")
        return [parse_bygning(b) for b in _liste(data)]

    def enheder_paa_bfe(self, bfe_nummer: int) -> list[dict[str, Any]]:
        """BBR-enheder = boliger. Grundlag for ``antal_boliger``."""
        return _liste(self._hent(f"{BBR_PATH}/enhed", BFENummer=bfe_nummer, Status="7"))

    # ------------------------------------------------------------ Matriklen

    def jordstykke_for_bfe(self, bfe_nummer: int) -> Jordstykke | None:
        data = self._hent(f"{MATRIKEL_PATH}/BestemtFastEjendom", BFEnr=bfe_nummer)
        poster = _liste(data)
        return parse_jordstykke(poster[0]) if poster else None

    # ------------------------------------------------- Ejerfortegnelsen (EJF)

    def ejendomme_for_cvr(self, cvr_nummer: int) -> list[Ejerskab]:
        """Find alle ejendomme ejet af et CVR-nummer.

        Dette er den ROBUSTE vej fra forening til ejendom. Adressevask fejler
        for de 20-30 % af foreningerne hvor CVR-adressen er administrators.
        Se docs/04-datamodel.md.
        """
        data = self._hent(f"{EJF_PATH}/Ejerskab", CVRNummer=cvr_nummer)
        return [e for e in (parse_ejerskab(p) for p in _liste(data)) if e]

    def ejere_af_bfe(self, bfe_nummer: int) -> list[Ejerskab]:
        data = self._hent(f"{EJF_PATH}/Ejerskab", BFEnr=bfe_nummer)
        return [e for e in (parse_ejerskab(p) for p in _liste(data)) if e]


# ------------------------------------------------------------------- parsing
# Rene funktioner — testbare mod gemte svar uden netværk.


def parse_bygning(b: dict[str, Any]) -> Bygning:
    koordinat = _punkt(b.get("byg404Koordinat"))
    return Bygning(
        id=b.get("id_lokalId") or b.get("id") or "",
        bfe_nummer=_int(b.get("bfeNummer") or b.get("BFENummer")),
        anvendelse_kode=_str(b.get("byg021BygningensAnvendelse")),
        opfoerelsesaar=_int(b.get("byg026Opførelsesår")),
        ombygningsaar=_int(b.get("byg027Om-tilbygningsår")),
        bebygget_areal_m2=_int(b.get("byg041BebyggetAreal")),
        samlet_bygningsareal_m2=_int(b.get("byg038SamletBygningsareal")),
        boligareal_m2=_int(b.get("byg039BygningensSamledeBoligAreal")),
        erhvervsareal_m2=_int(b.get("byg040BygningensSamledeErhvervsAreal")),
        antal_etager=_int(b.get("byg054AntalEtager")),
        tagdaekning_kode=_str(b.get("byg033Tagdækningsmateriale")),
        ydervaeg_kode=_str(b.get("byg032YdervæggensMateriale")),
        varmeinstallation_kode=_str(b.get("byg056Varmeinstallation")),
        adgangsadresse_id=b.get("husnummer"),
        geo_lat=koordinat[1] if koordinat else None,
        geo_lon=koordinat[0] if koordinat else None,
    )


def parse_jordstykke(j: dict[str, Any]) -> Jordstykke:
    stykke = j.get("jordstykke") or j
    return Jordstykke(
        bfe_nummer=_int(j.get("BFEnummer") or j.get("bfeNummer")),
        matrikelnummer=_str(stykke.get("matrikelnummer")),
        ejerlav_kode=_str(_dyb(stykke, "ejerlav", "ejerlavskode")),
        ejerlav_navn=_str(_dyb(stykke, "ejerlav", "ejerlavsnavn")),
        grundareal_m2=_int(stykke.get("registreretAreal")),
        vejareal_m2=_int(stykke.get("vejareal")),
    )


def parse_ejerskab(e: dict[str, Any]) -> Ejerskab | None:
    bfe = _int(e.get("bfeNummer") or e.get("BFEnummer"))
    if not bfe:
        return None
    ejer = e.get("ejer") or e
    cvr = _int(ejer.get("cvrNummer") or ejer.get("virksomhed"))
    return Ejerskab(
        bfe_nummer=bfe,
        ejer_navn=_str(ejer.get("navn") or ejer.get("ejerNavn")),
        ejer_cvr=cvr,
        # Ejere uden CVR-nummer er fysiske personer -> persondata.
        ejer_er_person=cvr is None,
        ejerforhold=_str(e.get("ejerforhold")),
    )


def _liste(data: Any) -> list[dict[str, Any]]:
    """Datafordeleren returnerer snart en liste, snart et objekt med features."""
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    if isinstance(data, dict):
        for noegle in ("features", "results", "value"):
            v = data.get(noegle)
            if isinstance(v, list):
                return [d for d in v if isinstance(d, dict)]
        return [data]
    return []


def _int(v: Any) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _str(v: Any) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def _punkt(v: Any) -> tuple[float, float] | None:
    """Træk (x, y) ud af en GeoJSON- eller WKT-punktangivelse."""
    if isinstance(v, dict) and isinstance(v.get("coordinates"), list):
        k = v["coordinates"]
        return (float(k[0]), float(k[1])) if len(k) >= 2 else None
    if isinstance(v, str) and v.upper().startswith("POINT"):
        tal = v[v.find("(") + 1 : v.find(")")].split()
        return (float(tal[0]), float(tal[1])) if len(tal) >= 2 else None
    return None


def _dyb(d: Any, *noegler: str) -> Any:
    for n in noegler:
        if not isinstance(d, dict):
            return None
        d = d.get(n)
    return d


bemaerk_fildownload = """
Til fuldudtræk: brug Datafordelerens fildownload frem for REST.

  1. Opret abonnement på BBR-fildownload i Datafordelerens selvbetjening
  2. Hent den fulde BBR-fil (bygning, enhed, grund) — opdateres dagligt
  3. Indlæs i Postgres og join lokalt på BFE-nummer

20.000 foreninger x ~5 bygninger = 100.000 REST-kald. Det er både langsomt
(timer), skrøbeligt (netværksfejl midtvejs) og unødvendigt belastende for en
offentlig tjeneste. Fildownload + lokalt join tager minutter.

REST-klienten ovenfor er til enkeltopslag, delta-opdatering og fejlsøgning.
"""
