"""CVR — system-til-system adgang (Erhvervsstyrelsen).

Elasticsearch over HTTPS med Basic Auth. Ansøg via cvrselvbetjening@erst.dk.
Se docs/02-kilder.md §A1.

Adgangen er betinget af en underskrevet erklæring om at reklamebeskyttelse
respekteres — derfor hentes ``reklamebeskyttet`` altid, og feltet er ikke
valgfrit i modellen.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Self

import httpx

from ..klassifikation import RELEVANTE_BRANCHER, Foreningstype, klassificer

# Parsefunktionerne nederst i modulet er rene: de tager et gemt kildesvar og
# returnerer en dataklasse. De testes uden netværk mod tests/fixtures/.

log = logging.getLogger(__name__)

VIRKSOMHED_INDEX = "/cvr-permanent/virksomhed/_search"
SCROLL_ENDPOINT = "/_search/scroll"
SCROLL_LEVETID = "5m"
SIDESTOERRELSE = 500


@dataclass
class CvrForening:
    cvr_nummer: int
    navn: str
    type: Foreningstype
    konfidens: float
    branchekode: str | None = None
    branchetekst: str | None = None
    virksomhedsform: str | None = None
    status: str | None = None
    aktiv: bool = True
    stiftet_dato: str | None = None
    ophoert_dato: str | None = None
    reklamebeskyttet: bool = False
    telefon: str | None = None
    email: str | None = None
    hjemmeside: str | None = None
    adresse_raa: str | None = None
    postnr: str | None = None
    postby: str | None = None
    kommunekode: str | None = None
    kommune: str | None = None
    deltagere: list[dict[str, Any]] = field(default_factory=list)


class CvrKlient:
    """Klient mod CVR's Elasticsearch-distribution."""

    def __init__(
        self,
        bruger: str,
        kode: str,
        base_url: str = "https://distribution.virk.dk",
        timeout: float = 120.0,
    ) -> None:
        self._klient = httpx.Client(
            base_url=base_url,
            auth=(bruger, kode),
            timeout=timeout,
            headers={"Content-Type": "application/json"},
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._klient.close()

    # -------------------------------------------------------------- udtræk

    def hent_branche(self, branchekoder: list[str]) -> Iterator[dict[str, Any]]:
        """Scroll gennem alle virksomheder med de angivne branchekoder."""
        query = {
            "bool": {
                "must": [
                    {
                        "terms": {
                            "Vrvirksomhed.virksomhedMetadata."
                            "nyesteHovedbranche.branchekode": branchekoder
                        }
                    }
                ]
            }
        }
        yield from self._scroll(query)

    def hent_navnesoegning(self, fraser: list[str]) -> Iterator[dict[str, Any]]:
        """Find foreninger via navn — fanger de fejlkodede.

        10-20 % af foreningerne har forkert branchekode; navnesøgningen er det
        eneste der redder dem. Se docs/02-kilder.md §A1.
        """
        query = {
            "bool": {
                "should": [
                    {
                        "match_phrase": {
                            "Vrvirksomhed.virksomhedMetadata.nyesteNavn.navn": frase
                        }
                    }
                    for frase in fraser
                ],
                "minimum_should_match": 1,
            }
        }
        yield from self._scroll(query)

    def hent_delta(self, siden: str) -> Iterator[dict[str, Any]]:
        """Virksomheder ændret siden et tidspunkt (ISO 8601). Til ugentlig opdatering."""
        query = {
            "bool": {
                "must": [
                    {"range": {"Vrvirksomhed.sidstOpdateret": {"gte": siden}}},
                    {
                        "terms": {
                            "Vrvirksomhed.virksomhedMetadata."
                            "nyesteHovedbranche.branchekode": sorted(RELEVANTE_BRANCHER)
                        }
                    },
                ]
            }
        }
        yield from self._scroll(query)

    def _scroll(self, query: dict[str, Any]) -> Iterator[dict[str, Any]]:
        svar = self._klient.post(
            VIRKSOMHED_INDEX,
            params={"scroll": SCROLL_LEVETID},
            json={"size": SIDESTOERRELSE, "query": query},
        )
        svar.raise_for_status()
        data = svar.json()
        scroll_id = data.get("_scroll_id")

        try:
            while True:
                traef = data.get("hits", {}).get("hits", [])
                if not traef:
                    break
                for t in traef:
                    yield t["_source"]
                data = self._naeste_side(scroll_id)
                scroll_id = data.get("_scroll_id", scroll_id)
        finally:
            if scroll_id:
                self._klient.request(
                    "DELETE", SCROLL_ENDPOINT, json={"scroll_id": [scroll_id]}
                )

    def _naeste_side(self, scroll_id: str) -> dict[str, Any]:
        svar = self._klient.post(
            SCROLL_ENDPOINT, json={"scroll": SCROLL_LEVETID, "scroll_id": scroll_id}
        )
        svar.raise_for_status()
        return svar.json()


# ------------------------------------------------------------------- parsing


def parse_virksomhed(kilde: dict[str, Any]) -> CvrForening | None:
    """Konvertér et CVR-dokument til en CvrForening.

    Returnerer None hvis virksomheden ikke klassificeres som en forening.
    Ren funktion — testbar uden netværk.
    """
    v = kilde.get("Vrvirksomhed") or kilde
    cvr = v.get("cvrNummer")
    if not cvr:
        return None

    meta = v.get("virksomhedMetadata") or {}
    navn = _dyb(meta, "nyesteNavn", "navn") or ""
    if not navn:
        return None

    branche = meta.get("nyesteHovedbranche") or {}
    branchekode = branche.get("branchekode")

    k = klassificer(navn, branchekode)
    if not k.relevant:
        return None

    adresse = meta.get("nyesteBeliggenhedsadresse") or {}
    status = meta.get("sammensatStatus") or v.get("virksomhedsstatus")
    ophoert = _dyb(meta, "nyesteVirksomhedsform", "periode", "gyldigTil")

    return CvrForening(
        cvr_nummer=int(cvr),
        navn=navn,
        type=k.type,
        konfidens=k.konfidens,
        branchekode=branchekode,
        branchetekst=branche.get("branchetekst"),
        virksomhedsform=_dyb(meta, "nyesteVirksomhedsform", "langBeskrivelse"),
        status=status,
        aktiv=_er_aktiv(status),
        stiftet_dato=_foerste_livsforloeb(v),
        ophoert_dato=ophoert,
        # Kontraktligt vilkår — se docs/05-jura.md §1.
        reklamebeskyttet=bool(v.get("reklamebeskyttet", False)),
        telefon=_nyeste_kontakt(v.get("telefonNummer")),
        email=_nyeste_kontakt(v.get("elektroniskPost")),
        hjemmeside=_nyeste_kontakt(v.get("hjemmeside")),
        adresse_raa=_formater_adresse(adresse),
        postnr=str(adresse.get("postnummer") or "") or None,
        postby=adresse.get("postdistrikt"),
        kommunekode=str(_dyb(adresse, "kommune", "kommuneKode") or "") or None,
        kommune=_dyb(adresse, "kommune", "kommuneNavn"),
        deltagere=_parse_deltagere(v),
    )


def _parse_deltagere(v: dict[str, Any]) -> list[dict[str, Any]]:
    """Udtræk bestyrelsesmedlemmer med rolle og periode.

    ⚠️ Persondata. Se docs/05-jura.md §3 — disse eksporteres ikke som standard.
    """
    ud: list[dict[str, Any]] = []
    for rel in v.get("deltagerRelation") or []:
        deltager = rel.get("deltager") or {}
        navne = deltager.get("navne") or []
        navn = navne[-1].get("navn") if navne else None
        if not navn:
            continue

        for org in rel.get("organisationer") or []:
            org_navn = (org.get("hovedtype") or "").lower()
            for medlem in org.get("medlemsData") or []:
                for attr in medlem.get("attributter") or []:
                    if (attr.get("type") or "").upper() != "FUNKTION":
                        continue
                    for vaerdi in attr.get("vaerdier") or []:
                        periode = vaerdi.get("periode") or {}
                        ud.append(
                            {
                                "navn": navn,
                                "enhedsnummer": deltager.get("enhedsNummer"),
                                "rolle": (vaerdi.get("vaerdi") or "").lower(),
                                "organisation": org_navn,
                                "fra": periode.get("gyldigFra"),
                                "til": periode.get("gyldigTil"),
                                "aktiv": periode.get("gyldigTil") is None,
                            }
                        )
    return ud


def _dyb(d: dict[str, Any] | None, *noegler: str) -> Any:
    for n in noegler:
        if not isinstance(d, dict):
            return None
        d = d.get(n)
    return d


def _nyeste_kontakt(vaerdier: list[dict[str, Any]] | None) -> str | None:
    """CVR leverer kontaktoplysninger som historik. Tag den der stadig er gyldig."""
    if not vaerdier:
        return None
    aktive = [v for v in vaerdier if not _dyb(v, "periode", "gyldigTil")]
    valgt = aktive[-1] if aktive else vaerdier[-1]
    vaerdi = valgt.get("kontaktoplysning")
    return vaerdi.strip() if isinstance(vaerdi, str) and vaerdi.strip() else None


def _formater_adresse(a: dict[str, Any]) -> str | None:
    if not a:
        return None
    dele = [
        a.get("vejnavn"),
        str(a.get("husnummerFra") or ""),
        a.get("bogstavFra"),
        (f", {a['etage']}." if a.get("etage") else ""),
        a.get("sidedoer"),
    ]
    gade = " ".join(d for d in dele if d).replace(" ,", ",").strip()
    post = f"{a.get('postnummer') or ''} {a.get('postdistrikt') or ''}".strip()
    samlet = ", ".join(p for p in (gade, post) if p)
    return samlet or None


def _er_aktiv(status: str | None) -> bool:
    if not status:
        return True
    return status.upper() in {"NORMAL", "AKTIV", "FREMTID"}


def _foerste_livsforloeb(v: dict[str, Any]) -> str | None:
    lf = v.get("livsforloeb") or []
    return _dyb(lf[0], "periode", "gyldigFra") if lf else None
