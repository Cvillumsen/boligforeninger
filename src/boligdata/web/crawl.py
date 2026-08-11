"""Høflig crawler til foreningernes hjemmesider.

Foreninger er frivilligdrevne og hoster på det billigste webhotel de kunne finde.
En aggressiv crawler kan reelt lægge siden ned. Standardindstillingerne her er
bevidst langsomme — hastighed er ikke et problem, når man crawler 20.000 domæner
i baggrunden over en uge.

Regler (docs/05-jura.md §5):
  - robots.txt respekteres altid
  - maks. 1 request pr. 2 sekunder pr. domæne
  - identificerbar user-agent med kontakt-URL
  - Retry-After / 429 / 503 respekteres
  - opt-out-liste tjekkes før crawl
  - crawlbudget pr. domæne
"""

from __future__ import annotations

import logging
import re
import time
import urllib.robotparser
from collections import deque
from dataclasses import dataclass, field
from typing import Self
from urllib.parse import urljoin, urlparse

import httpx

log = logging.getLogger(__name__)

STANDARD_FORSINKELSE = 2.0
STANDARD_BUDGET = 200
MAKS_FILSTOERRELSE = 20 * 1024 * 1024

# Sider der er værd at hente. Vi crawler ikke hele sitet — kun det relevante.
INTERESSANTE_STIER = re.compile(
    r"(referat|generalforsamling|bestyrels|kontakt|vedtægt|vedtaegt|dokument|"
    r"om-os|husorden|regnskab|årsrapport|aarsrapport|budget|nyhed|vedligehold)",
    re.IGNORECASE,
)

DOKUMENT_ENDELSER = (".pdf", ".doc", ".docx", ".odt")

IGNORER_ENDELSER = (
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico", ".css", ".js",
    ".zip", ".mp4", ".mp3", ".woff", ".woff2", ".ttf", ".xml", ".rss",
)


@dataclass
class Side:
    url: str
    status: int
    content_type: str
    indhold: bytes
    dybde: int

    @property
    def er_dokument(self) -> bool:
        return "pdf" in self.content_type or self.url.lower().endswith(DOKUMENT_ENDELSER)

    @property
    def tekst(self) -> str:
        if self.er_dokument:
            return ""
        return self.indhold.decode("utf-8", errors="replace")


@dataclass
class Crawler:
    kontakt_url: str
    forsinkelse: float = STANDARD_FORSINKELSE
    budget: int = STANDARD_BUDGET
    maks_dybde: int = 3
    timeout: float = 20.0
    opt_out_domaener: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        self._klient = httpx.Client(
            timeout=self.timeout,
            follow_redirects=True,
            headers={"User-Agent": self.user_agent},
        )
        self._sidst_hentet: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    @property
    def user_agent(self) -> str:
        return f"boligdata-bot/0.1 (+{self.kontakt_url})"

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._klient.close()

    # ------------------------------------------------------------------ crawl

    def crawl(self, start_url: str) -> list[Side]:
        """Crawl ét foreningsdomæne bredde-først inden for budgettet."""
        vaert = urlparse(start_url).netloc.lower()
        if self._er_opt_out(vaert):
            log.info("springer over (opt-out): %s", vaert)
            return []

        besoegt: set[str] = set()
        koe: deque[tuple[str, int]] = deque([(start_url, 0)])
        sider: list[Side] = []

        while koe and len(sider) < self.budget:
            url, dybde = koe.popleft()
            url = _kanonisk(url)
            if url in besoegt or dybde > self.maks_dybde:
                continue
            besoegt.add(url)

            if not self._maa_hente(url):
                continue

            side = self._hent(url, dybde)
            if side is None:
                continue
            sider.append(side)

            if side.er_dokument or dybde >= self.maks_dybde:
                continue

            for link in _find_links(side.tekst, url):
                if link in besoegt or urlparse(link).netloc.lower() != vaert:
                    continue
                # Dybde 0 crawles bredt for at finde navigationen; derefter
                # følges kun links der ligner noget vi vil have.
                if dybde > 0 and not _er_interessant(link):
                    continue
                koe.append((link, dybde + 1))

        return sider

    # ----------------------------------------------------------- hjælpefunk.

    def _hent(self, url: str, dybde: int) -> Side | None:
        vaert = urlparse(url).netloc.lower()
        self._vent(vaert)

        try:
            svar = self._klient.get(url)
        except httpx.HTTPError as fejl:
            log.debug("hentning fejlede %s: %s", url, fejl)
            return None
        finally:
            self._sidst_hentet[vaert] = time.monotonic()

        if svar.status_code in (429, 503):
            pause = _retry_after(svar) or 60.0
            log.info("%s bad om pause i %.0fs", vaert, pause)
            time.sleep(min(pause, 300))
            return None
        if svar.status_code >= 400:
            return None
        if len(svar.content) > MAKS_FILSTOERRELSE:
            return None

        return Side(
            url=str(svar.url),
            status=svar.status_code,
            content_type=svar.headers.get("content-type", "").lower(),
            indhold=svar.content,
            dybde=dybde,
        )

    def _vent(self, vaert: str) -> None:
        sidst = self._sidst_hentet.get(vaert)
        if sidst is None:
            return
        resterende = self.forsinkelse - (time.monotonic() - sidst)
        if resterende > 0:
            time.sleep(resterende)

    def _maa_hente(self, url: str) -> bool:
        if url.lower().endswith(IGNORER_ENDELSER):
            return False
        robots = self._hent_robots(url)
        if robots is None:
            return True  # ingen robots.txt = ingen begrænsning
        return robots.can_fetch(self.user_agent, url)

    def _hent_robots(self, url: str) -> urllib.robotparser.RobotFileParser | None:
        d = urlparse(url)
        base = f"{d.scheme}://{d.netloc}"
        if base in self._robots:
            return self._robots[base]

        parser: urllib.robotparser.RobotFileParser | None = None
        try:
            svar = self._klient.get(f"{base}/robots.txt", timeout=10.0)
            if svar.status_code < 400 and svar.text.strip():
                parser = urllib.robotparser.RobotFileParser()
                parser.parse(svar.text.splitlines())
                # Kildens egen crawl-delay vinder over vores, hvis den er højere.
                delay = parser.crawl_delay(self.user_agent)
                if delay:
                    self.forsinkelse = max(self.forsinkelse, float(delay))
        except httpx.HTTPError:
            parser = None

        self._robots[base] = parser
        return parser

    def _er_opt_out(self, vaert: str) -> bool:
        vaert = vaert.removeprefix("www.")
        return any(vaert == d or vaert.endswith("." + d) for d in self.opt_out_domaener)


LINK_RE = re.compile(r'href=["\']([^"\'#]+)["\']', re.IGNORECASE)


def _find_links(html: str, base_url: str) -> list[str]:
    ud: list[str] = []
    for m in LINK_RE.finditer(html):
        maal = m.group(1).strip()
        if not maal or maal.startswith(("mailto:", "tel:", "javascript:", "data:")):
            continue
        absolut = _kanonisk(urljoin(base_url, maal))
        if absolut.startswith(("http://", "https://")) and absolut not in ud:
            ud.append(absolut)
    return ud


def _er_interessant(url: str) -> bool:
    return url.lower().endswith(DOKUMENT_ENDELSER) or bool(INTERESSANTE_STIER.search(url))


def _kanonisk(url: str) -> str:
    d = urlparse(url)
    sti = d.path.rstrip("/") or "/"
    return f"{d.scheme}://{d.netloc.lower()}{sti}" + (f"?{d.query}" if d.query else "")


def _retry_after(svar: httpx.Response) -> float | None:
    v = svar.headers.get("retry-after")
    try:
        return float(v) if v else None
    except ValueError:
        return None
