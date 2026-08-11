"""Find foreningens hjemmeside.

Strategi i prioriteret rækkefølge (billigst og sikrest først):
  1. CVR's hjemmeside-felt          — gratis, ~25 % dækning
  2. Deterministisk domænegæt + DNS — gratis, ~10 % ekstra
  3. Kendte foreningsplatforme      — gratis, ~10 % ekstra
  4. Søge-API                       — koster penge, ~10 % ekstra

Se docs/02-kilder.md §D.
"""

from __future__ import annotations

import logging
import re
import socket
import unicodedata
from dataclasses import dataclass
from typing import Self

import httpx

# Domænegenereringen nedenfor er ren og testes uden netværk.

log = logging.getLogger(__name__)

# Platforme mange foreninger ligger på. Én parser pr. platform dækker hundredvis
# af foreninger — langt bedre investering end generisk HTML-parsing.
KENDTE_PLATFORME = (
    "probo.dk",
    "voresforening.dk",
    "ebas.dk",
    "andelsportal.dk",
    "min-forening.dk",
    "foreningsportalen.dk",
)

# Domæner der aldrig er foreningens egen hjemmeside.
AFVIS_DOMAENER = frozenset(
    {
        "facebook.com", "linkedin.com", "krak.dk", "proff.dk", "degulesider.dk",
        "cvr.dk", "virk.dk", "datacvr.virk.dk", "boliga.dk", "bolighed.dk",
        "google.com", "wikipedia.org", "youtube.com", "instagram.com",
        "andelsboligbogen.dk", "estatistik.dk", "cvrapi.dk",
    }
)


@dataclass(frozen=True)
class Fund:
    url: str
    metode: str
    konfidens: float


def domaenekandidater(navn: str) -> list[str]:
    """Generér plausible domænenavne ud fra foreningens navn.

    >>> domaenekandidater("Andelsboligforeningen Solgården")[:3]
    ['solgaarden.dk', 'absolgaarden.dk', 'ab-solgaarden.dk']
    """
    kerne = _kerne(navn)
    if not kerne or len(kerne) < 3:
        return []

    med_bindestreg = kerne
    uden = kerne.replace("-", "")

    kandidater = [
        f"{uden}.dk",
        f"ab{uden}.dk",
        f"ab-{med_bindestreg}.dk",
        f"{uden}-ab.dk",
        f"andelsboligforeningen{uden}.dk",
        f"ef{uden}.dk",
    ]
    # Bevar rækkefølge, fjern dubletter
    return list(dict.fromkeys(k for k in kandidater if len(k) <= 63))


def _kerne(navn: str) -> str:
    """Reducér foreningsnavn til det distinktive ord."""
    n = navn.lower()
    for stopord in (
        "andelsboligforeningen", "andelsboligforening", "ejerforeningen",
        "ejerforening", "boligforeningen", "boligforening", "boligselskabet",
        "boligselskab", "grundejerforeningen", "grundejerforening",
        "andelsforeningen", "a/b", "e/f", "a.m.b.a", "f.m.b.a",
    ):
        n = n.replace(stopord, " ")
    n = re.sub(r"\b(ab|ef|gf)\b", " ", n)

    # Translitterér æøå — danske domæner staves næsten altid uden dem.
    n = n.replace("æ", "ae").replace("ø", "oe").replace("å", "aa")
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode()
    n = re.sub(r"[^a-z0-9\s-]", " ", n)
    ord_ = [o for o in n.split() if len(o) > 1]
    return "-".join(ord_[:3])


def domaene_svarer(domaene: str) -> bool:
    """Findes domænet i DNS? Gratis forfilter før HTTP-kald."""
    try:
        socket.getaddrinfo(domaene, 443, proto=socket.IPPROTO_TCP)
        return True
    except (socket.gaierror, OSError):
        return False


class WebsiteFinder:
    def __init__(
        self,
        soege_api_noegle: str | None = None,
        soege_udbyder: str = "brave",
        timeout: float = 15.0,
    ) -> None:
        self._noegle = soege_api_noegle
        self._udbyder = soege_udbyder
        self._klient = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": "boligdata-bot/0.1"},
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._klient.close()

    def find(self, navn: str, postnr: str | None, cvr_hjemmeside: str | None) -> Fund | None:
        if cvr_hjemmeside:
            url = _normaliser_url(cvr_hjemmeside)
            if url and not _afvist(url):
                return Fund(url, "cvr-felt", 0.95)

        for domaene in domaenekandidater(navn):
            if domaene_svarer(domaene) and self._bekraeft(f"https://{domaene}", navn):
                return Fund(f"https://{domaene}", "domænegæt", 0.8)

        if self._noegle:
            return self._soeg(navn, postnr)
        return None

    def _bekraeft(self, url: str, navn: str) -> bool:
        """Nævner siden faktisk foreningen? Uden dette rammer vi parkerede domæner."""
        try:
            svar = self._klient.get(url)
        except httpx.HTTPError:
            return False
        if svar.status_code >= 400:
            return False

        indhold = svar.text[:60_000].lower()
        kerne = _kerne(navn).replace("-", "")
        if not kerne:
            return False
        return kerne in indhold.replace("-", "").replace(" ", "")

    def _soeg(self, navn: str, postnr: str | None) -> Fund | None:
        forespoergsel = f'"{navn}"' + (f" {postnr}" if postnr else "")
        try:
            svar = self._klient.get(
                "https://api.search.brave.com/res/v1/web/search",
                params={"q": forespoergsel, "count": 5, "country": "dk"},
                headers={"X-Subscription-Token": self._noegle or "", "Accept": "application/json"},
            )
            svar.raise_for_status()
        except httpx.HTTPError as fejl:
            log.warning("søge-API fejlede for %s: %s", navn, fejl)
            return None

        for resultat in (svar.json().get("web") or {}).get("results") or []:
            url = _normaliser_url(resultat.get("url"))
            if not url or _afvist(url):
                continue
            konfidens = 0.75 if any(p in url for p in KENDTE_PLATFORME) else 0.6
            return Fund(url, f"søgning:{self._udbyder}", konfidens)
        return None


def _normaliser_url(url: str | None) -> str | None:
    if not url:
        return None
    u = url.strip()
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    return u.rstrip("/") or None


def _afvist(url: str) -> bool:
    vaert = re.sub(r"^https?://(www\.)?", "", url).split("/")[0].lower()
    return any(vaert == d or vaert.endswith("." + d) for d in AFVIS_DOMAENER)
