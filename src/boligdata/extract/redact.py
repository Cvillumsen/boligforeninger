"""Redigering af persondata i referatuddrag.

Generalforsamlingsreferater indeholder rutinemæssigt beboernavne, lejlighedsnumre,
restanceoplysninger og nabostridigheder. Intet af det må forlade systemet.

Reglen fra docs/05-jura.md §3.4: et citat der understøtter et købssignal må
gemmes og vises — men kun efter at personhenvisninger er fjernet.

Ren logik uden afhængigheder.
"""

from __future__ import annotations

import re

# Navnemønster med dansk fornavn+efternavn. Bevidst bredt: her er en falsk
# positiv (et overflødigt maskeret ord) langt billigere end en falsk negativ
# (et beboernavn der slipper ud).
NAVN_RE = re.compile(
    r"\b[A-ZÆØÅ][a-zæøåéèü]{1,20}(?:\s+[A-ZÆØÅ][a-zæøåéèü]{1,20}){1,2}\b"
)

# Ord der ligner navne, men er almindelige i referater og skal bevares.
BEVAR = frozenset(
    {
        "generalforsamling", "ordinær", "ekstraordinær", "bestyrelsen",
        "foreningen", "andelsboligforeningen", "ejerforeningen", "boligforeningen",
        "dirigent", "referent", "beretning", "regnskab", "budget", "eventuelt",
        "valg", "dagsorden", "administrator", "revisor", "vicevært",
        "generalforsamlingen", "bestyrelse", "formanden", "kassereren",
        "januar", "februar", "marts", "april", "maj", "juni", "juli",
        "august", "september", "oktober", "november", "december",
        "mandag", "tirsdag", "onsdag", "torsdag", "fredag", "lørdag", "søndag",
        "tilbud", "snerydning", "vinduespudsning", "tagrenovering", "gården",
        "opgang", "ejendommen", "selskabet",
    }
)

CPR_RE = re.compile(r"\b\d{6}-?\d{4}\b")
KONTO_RE = re.compile(r"\b\d{4}\s?-?\s?\d{6,10}\b")
EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
TELEFON_RE = re.compile(r"(?<![\d-])(?:\+?45[\s-]?)?(?:\d{2}[\s-]?){3}\d{2}(?![\d-])")

# Lejlighedshenvisninger identificerer en husstand og dermed en person.
LEJLIGHED_RE = re.compile(
    r"\b(?:lejlighed|lgh\.?|andel|nr\.?)\s*\d{1,4}\s*(?:,?\s*[1-9](?:\.|\s*sal))?\b",
    re.IGNORECASE,
)

# Emner hvor hele sætningen kasseres frem for at maskeres.
FOELSOMME_EMNER = re.compile(
    r"\b(restance|eksklusion|opsig(else|et)|sygdom|skilsmisse|dødsfald|"
    r"politianmeld|nabostrid|klage\s+over|misligehold|udsæt(telse|tes)|"
    r"psykisk|alkohol|misbrug|chikane)\b",
    re.IGNORECASE,
)

MASKE_NAVN = "[navn]"
MASKE_TAL = "[udeladt]"


def indeholder_foelsomt(tekst: str) -> bool:
    """Er sætningen om et emne der slet ikke må gemmes?"""
    return bool(FOELSOMME_EMNER.search(tekst))


def redigér_citat(citat: str) -> str | None:
    """Fjern persondata fra et citat. Returnerer None hvis citatet skal kasseres.

    >>> redigér_citat("Bestyrelsen indhenter tilbud på snerydning.")
    'Bestyrelsen indhenter tilbud på snerydning.'
    >>> redigér_citat("Peter Hansen klagede over restance i lgh. 12.") is None
    True
    """
    if not citat:
        return None
    if indeholder_foelsomt(citat):
        return None

    ud = CPR_RE.sub(MASKE_TAL, citat)
    ud = KONTO_RE.sub(MASKE_TAL, ud)
    ud = EMAIL_RE.sub(MASKE_TAL, ud)
    ud = TELEFON_RE.sub(MASKE_TAL, ud)
    ud = LEJLIGHED_RE.sub(MASKE_TAL, ud)
    ud = _maskér_navne(ud)

    # Et citat der er blevet overvejende maske har mistet sin værdi som
    # dokumentation og bør ikke sælges.
    if ud.count(MASKE_NAVN) + ud.count(MASKE_TAL) > 3:
        return None
    return ud


def redigér_tekst(tekst: str) -> str:
    """Redigér et helt dokument. Bruges før intern lagring af referattekst."""
    linjer = [redigér_citat(linje) or "" for linje in tekst.splitlines()]
    return "\n".join(linjer)


def _maskér_navne(tekst: str) -> str:
    def erstat(m: re.Match[str]) -> str:
        fund = m.group(0)
        if any(o.lower() in BEVAR for o in fund.split()):
            return fund
        # Sætningsstart er ofte et almindeligt ord, ikke et navn.
        if m.start() == 0 and fund.split()[0].lower() in BEVAR:
            return fund
        return MASKE_NAVN

    return NAVN_RE.sub(erstat, tekst)
