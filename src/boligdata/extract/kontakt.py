"""Udtræk af kontaktoplysninger fra HTML/tekst.

Ren logik uden afhængigheder.

Vigtigt design: funktionspostkasser (bestyrelsen@, info@) er IKKE persondata og
kan eksporteres. Navngivne personer er persondata og markeres til eksport = nej
som udgangspunkt. Se docs/05-jura.md §3.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum


class Kontakttype(StrEnum):
    FUNKTIONSPOSTKASSE = "funktionspostkasse"
    PERSON = "person"
    ADMINISTRATOR = "administrator"


@dataclass
class Kontakt:
    type: Kontakttype
    email: str | None = None
    telefon: str | None = None
    navn: str | None = None
    rolle: str | None = None
    kilde_url: str | None = None
    kontekst: str = field(default="", repr=False)

    @property
    def maa_eksporteres(self) -> bool:
        """Kun funktionspostkasser og administratorer eksporteres som standard."""
        return self.type is not Kontakttype.PERSON


EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")

# Dansk telefonnummer: 8 cifre, evt. med +45, mellemrum eller bindestreger.
TELEFON_RE = re.compile(
    r"(?<![\d-])(?:\+?45[\s-]?)?(?:\d{2}[\s-]?){3}\d{2}(?![\d-])"
)

# Lokaldele der peger på en funktion frem for en fysisk person.
FUNKTIONS_LOKALDELE = frozenset(
    {
        "bestyrelse", "bestyrelsen", "info", "kontakt", "mail", "post",
        "formand", "kasserer", "administration", "admin", "ab", "ef",
        "forening", "foreningen", "sekretariat", "kontor", "vicevaert",
        "varmemester", "ejendomskontor", "udlejning", "support",
    }
)

# Postkasser der aldrig er foreningens egen.
STOEJ_DOMAENER = frozenset(
    {"example.com", "example.dk", "sentry.io", "wixpress.com", "wordpress.com"}
)
STOEJ_LOKALDELE = frozenset({"noreply", "no-reply", "donotreply", "webmaster", "hostmaster"})

ROLLE_MOENSTRE: tuple[tuple[str, str], ...] = (
    (r"\bformand\b", "formand"),
    (r"\bnæstformand\b", "næstformand"),
    (r"\bkasserer\b", "kasserer"),
    (r"\bsekretær\b", "sekretær"),
    (r"\bbestyrelsesmedlem\b", "bestyrelsesmedlem"),
    (r"\bsuppleant\b", "suppleant"),
    (r"\bvicevært\b", "vicevært"),
    (r"\bvarmemester\b", "varmemester"),
    (r"\badministrator\b", "administrator"),
)
_ROLLER = tuple((re.compile(p, re.IGNORECASE), r) for p, r in ROLLE_MOENSTRE)

# Dansk personnavn: 2-4 kapitaliserede ord. Bevidst konservativ — hellere gå
# glip af et navn end at udtrække "Generalforsamling Torsdag" som en person.
NAVN_RE = re.compile(
    r"\b([A-ZÆØÅ][a-zæøåéèü]{1,20}(?:\s+[A-ZÆØÅ][a-zæøåéèü]{1,20}){1,3})\b"
)

NAVN_STOPORD = frozenset(
    {
        "generalforsamling", "ordinær", "ekstraordinær", "referat", "dagsorden",
        "bestyrelsen", "foreningen", "andelsboligforeningen", "ejerforeningen",
        "regnskab", "budget", "valg", "eventuelt", "beretning", "januar",
        "februar", "marts", "april", "maj", "juni", "juli", "august",
        "september", "oktober", "november", "december", "mandag", "tirsdag",
        "onsdag", "torsdag", "fredag", "lørdag", "søndag", "kontakt", "adresse",
    }
)


def find_emails(tekst: str, kilde_url: str | None = None) -> list[Kontakt]:
    """Find e-mailadresser og klassificér som funktionspostkasse eller person."""
    fundet: dict[str, Kontakt] = {}

    for m in EMAIL_RE.finditer(tekst):
        email = m.group(0).lower().rstrip(".")
        lokal, _, domaene = email.partition("@")

        if domaene in STOEJ_DOMAENER or lokal in STOEJ_LOKALDELE:
            continue
        if email in fundet:
            continue

        kontekst = _kontekst(tekst, m.start(), m.end())
        lokal_ord = re.split(r"[.\-_]", lokal)

        if lokal in FUNKTIONS_LOKALDELE or any(o in FUNKTIONS_LOKALDELE for o in lokal_ord):
            type_ = Kontakttype.FUNKTIONSPOSTKASSE
        else:
            type_ = Kontakttype.PERSON

        fundet[email] = Kontakt(
            type=type_,
            email=email,
            rolle=find_rolle(kontekst),
            navn=find_navn(kontekst) if type_ is Kontakttype.PERSON else None,
            kilde_url=kilde_url,
            kontekst=kontekst,
        )

    return list(fundet.values())


def find_telefoner(tekst: str) -> list[str]:
    """Find danske telefonnumre, normaliseret til 8 cifre."""
    ud: list[str] = []
    for m in TELEFON_RE.finditer(tekst):
        cifre = re.sub(r"\D", "", m.group(0))
        cifre = cifre.removeprefix("45") if len(cifre) == 10 else cifre
        if len(cifre) == 8 and cifre[0] in "234567891" and cifre not in ud:
            ud.append(cifre)
    return ud


def find_rolle(tekst: str) -> str | None:
    for m, rolle in _ROLLER:
        if m.search(tekst):
            return rolle
    return None


def find_navn(tekst: str) -> str | None:
    """Find det mest sandsynlige personnavn i en kort kontekststreng."""
    for m in NAVN_RE.finditer(tekst):
        kandidat = m.group(1)
        ord_ = kandidat.lower().split()
        if any(o in NAVN_STOPORD for o in ord_):
            continue
        return kandidat
    return None


# Nøgleordet er case-insensitivt via inline (?i:...), men selve navnet SKAL
# starte med stort. Med et globalt re.IGNORECASE ville "administrator nævnt"
# fange ordet "nævnt" som administratornavn.
ADMINISTRATOR_RE = re.compile(
    r"(?i:administr(?:ator|eres\s+af|ation))\s*(?i:er|:|af)?\s*"
    r"([A-ZÆØÅ][\wæøåÆØÅ&.\- ]{2,50}?)"
    r"(?=\s*(?:A/S|ApS|I/S|\n|\.|,|$))"
)


def find_administrator(tekst: str) -> str | None:
    """Find administratorens navn — den reelle indkøbsbeslutningstager.

    >>> find_administrator("Foreningen administreres af Boligexperten A/S")
    'Boligexperten'
    >>> find_administrator("Der er ingen administrator nævnt") is None
    True
    """
    m = ADMINISTRATOR_RE.search(tekst)
    if not m:
        return None
    navn = m.group(1).strip(" .,-")
    return navn if len(navn) >= 3 else None


def _kontekst(tekst: str, start: int, slut: int, vindue: int = 90) -> str:
    return " ".join(tekst[max(0, start - vindue) : slut + vindue].split())
