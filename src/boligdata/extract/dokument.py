"""Klassifikation af dokumenter og udtræk af tekst fra HTML/PDF."""

from __future__ import annotations

import hashlib
import io
import logging
import re
from dataclasses import dataclass
from enum import StrEnum

log = logging.getLogger(__name__)


class Dokumenttype(StrEnum):
    REFERAT = "referat"
    VEDTAEGTER = "vedtaegter"
    HUSORDEN = "husorden"
    AARSRAPPORT = "aarsrapport"
    BUDGET = "budget"
    VEDLIGEHOLDELSESPLAN = "vedligeholdelsesplan"
    NYHEDSBREV = "nyhedsbrev"
    ANDET = "andet"


# Rækkefølgen betyder noget: "vedligeholdelsesplan" skal matches før "plan".
TYPE_MOENSTRE: tuple[tuple[Dokumenttype, str], ...] = (
    (Dokumenttype.VEDLIGEHOLDELSESPLAN, r"vedligehold(else)?s?plan|drift.{0,3}og.{0,3}vedligehold"),
    (Dokumenttype.REFERAT, r"referat|generalforsamling|bestyrelsesm(ø|oe)de"),
    (Dokumenttype.VEDTAEGTER, r"vedt(æ|ae)gt"),
    (Dokumenttype.HUSORDEN, r"husorden|husregler|ordensregl"),
    (Dokumenttype.AARSRAPPORT, r"(å|aa)rsrapport|(å|aa)rsregnskab|regnskab"),
    (Dokumenttype.BUDGET, r"budget"),
    (Dokumenttype.NYHEDSBREV, r"nyhedsbrev|beboerinfo"),
)

_KOMPILERET = tuple((t, re.compile(m, re.IGNORECASE)) for t, m in TYPE_MOENSTRE)


@dataclass
class Dokument:
    url: str
    type: Dokumenttype
    titel: str | None
    filtype: str
    tekst: str
    sha256: str


def klassificer_dokument(url: str, titel: str | None = None) -> Dokumenttype:
    """Bestem dokumenttype ud fra URL og linktekst.

    >>> klassificer_dokument("/dok/referat-gf-2024.pdf")
    <Dokumenttype.REFERAT: 'referat'>
    >>> klassificer_dokument("/filer/x.pdf", "Vedtægter for A/B Solgården")
    <Dokumenttype.VEDTAEGTER: 'vedtaegter'>
    """
    tekst = f"{url} {titel or ''}"
    for type_, m in _KOMPILERET:
        if m.search(tekst):
            return type_
    return Dokumenttype.ANDET


def udtraek_tekst(indhold: bytes, content_type: str, url: str = "") -> str:
    """Udtræk ren tekst fra HTML eller PDF."""
    ct = (content_type or "").lower()
    if "pdf" in ct or url.lower().endswith(".pdf"):
        return _pdf_tekst(indhold)
    return html_tekst(indhold.decode("utf-8", errors="replace"))


SCRIPT_STYLE_RE = re.compile(
    r"<(script|style|noscript)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL
)
TAG_RE = re.compile(r"<[^>]+>")
BLOK_RE = re.compile(r"</(p|div|li|tr|h[1-6]|br)\s*/?>", re.IGNORECASE)


def html_tekst(html: str) -> str:
    """Ren tekst fra HTML uden eksterne afhængigheder.

    selectolax er hurtigere og mere korrekt; denne fallback gør modulet
    testbart uden at installere noget.
    """
    try:
        from selectolax.parser import HTMLParser

        træ = HTMLParser(html)
        for node in træ.css("script, style, noscript"):
            node.decompose()
        return _normaliser(træ.text(separator="\n"))
    except ImportError:
        pass

    u = SCRIPT_STYLE_RE.sub(" ", html)
    u = BLOK_RE.sub("\n", u)
    u = TAG_RE.sub(" ", u)
    u = _afkod_entiteter(u)
    return _normaliser(u)


def _pdf_tekst(indhold: bytes) -> str:
    try:
        from pdfminer.high_level import extract_text

        return _normaliser(extract_text(io.BytesIO(indhold)) or "")
    except ImportError:
        log.warning("pdfminer.six ikke installeret — PDF-tekst springes over")
        return ""
    except Exception as fejl:  # noqa: BLE001 - beskadigede PDF'er er almindelige i naturen
        log.debug("PDF-parsing fejlede: %s", fejl)
        return ""


ENTITETER = {
    "&nbsp;": " ", "&amp;": "&", "&lt;": "<", "&gt;": ">",
    "&quot;": '"', "&#39;": "'", "&aelig;": "æ", "&oslash;": "ø",
    "&aring;": "å", "&AElig;": "Æ", "&Oslash;": "Ø", "&Aring;": "Å",
}


def _afkod_entiteter(s: str) -> str:
    for fra, til in ENTITETER.items():
        s = s.replace(fra, til)
    return re.sub(r"&#(\d+);", lambda m: chr(int(m.group(1))), s)


def _normaliser(tekst: str) -> str:
    linjer = [re.sub(r"[ \t]+", " ", linje).strip() for linje in tekst.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(linjer)).strip()


def checksum(indhold: bytes) -> str:
    return hashlib.sha256(indhold).hexdigest()
