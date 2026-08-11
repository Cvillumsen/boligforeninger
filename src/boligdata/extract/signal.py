"""Udtræk af købssignaler fra generalforsamlingsreferater.

Ren logik uden afhængigheder. Se docs/03-datapunkter.md §7.

Et dateret signal ("14. marts blev det besluttet at indhente tilbud på
snerydning") er langt mere værd end et statisk datapunkt. Det er produktets
højeste margin.

Nøgleordsmatch er bevidst valgt som første version: det er gennemsigtigt,
gratis, og fejlene er til at forstå. En sprogmodel kan lægges ovenpå senere,
men skal måles mod dette som baseline.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

MAANEDER = {
    "januar": 1, "februar": 2, "marts": 3, "april": 4, "maj": 5, "juni": 6,
    "juli": 7, "august": 8, "september": 9, "oktober": 10, "november": 11,
    "december": 12,
}


@dataclass(frozen=True)
class Signal:
    type: str
    sikkerhed: float
    citat: str
    signaldato: date | None = None
    kilde_url: str | None = None


# (signaltype, mønstre, basisvægt). Vægten afspejler hvor entydigt mønsteret
# peger på en faktisk indkøbsbeslutning frem for løs omtale.
SIGNALDEFINITIONER: tuple[tuple[str, tuple[str, ...], float], ...] = (
    ("tagrenovering", (
        r"tagudskiftning", r"nyt\s+tag\b", r"tagrenovering", r"tagprojekt",
        r"udskiftning\s+af\s+tag", r"undertag", r"tagbelægning",
    ), 0.8),
    ("vinduesprojekt", (
        r"vinduesudskiftning", r"nye\s+vinduer", r"udskiftning\s+af\s+vinduer",
        r"forsatsruder", r"vinduesprojekt", r"vinduesrenovering",
    ), 0.8),
    ("facade_maling", (
        r"facaderenovering", r"opmaling\s+af\s+facade", r"facadepuds",
        r"maling\s+af\s+(opgang|trappe|facade)", r"trappeopgang(en)?\s+males",
    ), 0.7),
    ("gaardprojekt", (
        r"gårdlaug", r"gårdrenovering", r"byfornyelse", r"ny\s+beplantning",
        r"gårdanlæg", r"udearealer(ne)?\s+(skal|renoveres)",
    ), 0.7),
    ("udbud_serviceaftale", (
        r"indhente\s+tilbud", r"indhentet\s+tilbud", r"tilbud\s+på\s+\w+",
        r"opsige\s+(aftalen|kontrakten)", r"ny\s+leverandør", r"i\s+udbud",
        r"skifte\s+(leverandør|firma)",
    ), 0.9),
    ("snerydning", (
        r"snerydning", r"glatførebekæmpelse", r"saltning", r"vintervedligehold",
        r"grusning",
    ), 0.85),
    ("groen_vedligehold", (
        r"græsslåning", r"hækklipning", r"beskæring\s+af\s+træer",
        r"anlægsgartner", r"vedligehold(else)?\s+af\s+udearealer",
    ), 0.85),
    ("vinduespudsning", (
        r"vinduespudsning", r"vinduespudser", r"pudsning\s+af\s+vinduer",
    ), 0.95),
    ("vandskade_kloak", (
        r"kloak(arbejde|renovering)?", r"tv-inspektion", r"rotter",
        r"vandskade", r"faldstammer",
    ), 0.7),
    ("administratorskifte", (
        r"ny\s+administrator", r"administratorskifte",
        r"opsagt\s+administrationsaftale", r"skifte\s+administrator",
    ), 0.8),
    ("oekonomi_sund", (
        r"henlæggelser", r"gældfri", r"solid\s+økonomi", r"opsparing",
    ), 0.5),
)

_KOMPILERET = tuple(
    (t, tuple(re.compile(m, re.IGNORECASE) for m in moenstre), v)
    for t, moenstre, v in SIGNALDEFINITIONER
)

# Ord der indikerer at noget er BESLUTTET frem for blot nævnt. Løfter sikkerheden.
BESLUTNINGSORD = re.compile(
    r"\b(beslut|vedtag|godkend|bemyndig|igangsæt|iværksæt|enstemmig|"
    r"generalforsamlingen\s+besluttede)", re.IGNORECASE
)

# Ord der indikerer noget fortidigt/afvist. Sænker sikkerheden.
NEGATION = re.compile(
    r"\b(blev\s+ikke|ikke\s+vedtaget|forkastet|udskudt|afvist|blev\s+afsluttet|"
    r"er\s+afsluttet|blev\s+færdig|sidste\s+år)", re.IGNORECASE
)

DATO_MOENSTRE = (
    re.compile(r"\b(\d{1,2})\.?\s+(" + "|".join(MAANEDER) + r")\s+(\d{4})\b", re.IGNORECASE),
    re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b"),
)


def find_signaler(
    tekst: str,
    kilde_url: str | None = None,
    moededato: date | None = None,
    maks_pr_type: int = 2,
) -> list[Signal]:
    """Find købssignaler i en dokumenttekst.

    Citater begrænses til én sætning og bør køres gennem
    ``redact.redigér_citat`` før lagring — referater indeholder beboernavne.
    """
    if not tekst:
        return []

    dato = moededato or find_moededato(tekst)
    saetninger = _saetninger(tekst)
    fundet: list[Signal] = []
    talt: dict[str, int] = {}

    for saetning in saetninger:
        for signaltype, moenstre, basisvaegt in _KOMPILERET:
            if talt.get(signaltype, 0) >= maks_pr_type:
                continue
            if not any(m.search(saetning) for m in moenstre):
                continue

            sikkerhed = basisvaegt
            if BESLUTNINGSORD.search(saetning):
                sikkerhed = min(sikkerhed + 0.15, 0.99)
            if NEGATION.search(saetning):
                sikkerhed -= 0.35
            if sikkerhed < 0.3:
                continue

            fundet.append(
                Signal(
                    type=signaltype,
                    sikkerhed=round(sikkerhed, 2),
                    citat=_afkort(saetning),
                    signaldato=dato,
                    kilde_url=kilde_url,
                )
            )
            talt[signaltype] = talt.get(signaltype, 0) + 1

    return sorted(fundet, key=lambda s: s.sikkerhed, reverse=True)


def find_moededato(tekst: str) -> date | None:
    """Find mødedatoen — typisk i referatets første afsnit."""
    hoved = tekst[:1500]
    for m in DATO_MOENSTRE[0].finditer(hoved):
        dag, maaned, aar = int(m.group(1)), MAANEDER[m.group(2).lower()], int(m.group(3))
        if 1900 < aar < 2100:
            try:
                return date(aar, maaned, dag)
            except ValueError:
                continue
    for m in DATO_MOENSTRE[1].finditer(hoved):
        dag, maaned, aar = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1900 < aar < 2100 and 1 <= maaned <= 12:
            try:
                return date(aar, maaned, dag)
            except ValueError:
                continue
    return None


def _saetninger(tekst: str) -> list[str]:
    normaliseret = re.sub(r"\s+", " ", tekst)
    dele = re.split(r"(?<=[.!?:;])\s+(?=[A-ZÆØÅ0-9])|\n{2,}", normaliseret)
    return [d.strip() for d in dele if 15 <= len(d.strip()) <= 600]


def _afkort(s: str, maks: int = 240) -> str:
    return s if len(s) <= maks else s[: maks - 1].rsplit(" ", 1)[0] + "…"
