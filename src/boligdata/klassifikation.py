"""Klassifikation af foreningstype ud fra CVR-navn og branchekode.

Ren logik uden afhængigheder — det er her de fleste fejl opstår, så det er her
testdækningen skal være. Se docs/02-kilder.md §A1.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum


class Foreningstype(StrEnum):
    ANDEL = "andelsboligforening"
    ALMEN_ORG = "almen_boligorganisation"
    ALMEN_AFD = "almen_afdeling"
    EJER = "ejerforening"
    GRUNDEJER = "grundejerforening"
    UKENDT = "ukendt"


# DB07-branchekoder. Kun 682010/682020 er entydige; resten kræver navnesignal.
BRANCHE_ANDEL = "682020"
BRANCHE_ALMEN = "682010"
BRANCHE_ANDEN_UDLEJNING = "682030"
BRANCHE_KOEB_SALG = "681000"

RELEVANTE_BRANCHER = frozenset(
    {BRANCHE_ANDEL, BRANCHE_ALMEN, BRANCHE_ANDEN_UDLEJNING, BRANCHE_KOEB_SALG}
)

# Rækkefølgen betyder noget: første match vinder. "andelsboligforening" skal
# derfor stå før det bredere "boligforening".
NAVNE_MOENSTRE: tuple[tuple[str, Foreningstype], ...] = (
    (r"\bandelsboligforening", Foreningstype.ANDEL),
    (r"\bandelsboligselskab", Foreningstype.ANDEL),
    (r"^a[/\.]?b[\s\.]", Foreningstype.ANDEL),
    (r"\bab\s+af\s+\d{4}", Foreningstype.ANDEL),
    (r"\bandelsforening(en)?\s+(af\s+)?\d{4}", Foreningstype.ANDEL),
    (r"\bejerforening", Foreningstype.EJER),
    (r"^e[/\.]?f[\s\.]", Foreningstype.EJER),
    (r"\bejerlejlighedsforening", Foreningstype.EJER),
    (r"\bgrundejerforening", Foreningstype.GRUNDEJER),
    (r"\bboligforening", Foreningstype.ALMEN_ORG),
    (r"\bboligselskab", Foreningstype.ALMEN_ORG),
    (r"\bboligorganisation", Foreningstype.ALMEN_ORG),
    (r"\balmennyttig", Foreningstype.ALMEN_ORG),
    (r"\bafdeling\s+\d+", Foreningstype.ALMEN_AFD),
)

# Navne der ligner en forening, men er en virksomhed i ejendomsbranchen.
# Uden dette filter forurenes universet af administratorer og developere.
UDELUK_MOENSTRE: tuple[str, ...] = (
    r"\badministration\b",
    r"\bejendomsadministration\b",
    r"\bejendomsselskab\b",
    r"\bejendomsmægler",
    r"\binvest(ering)?\b",
    r"\bholding\b",
    r"\bentreprise\b",
    r"\bbyg(ge)?selskab\b",
    r"\bprojekt(udvikling|selskab)\b",
)

# Selskabsformer i navnet er et stærkt signal om at det IKKE er en forening.
# Undtagelse: A.M.B.A. og F.M.B.A. bruges legitimt af andelsforeninger.
SELSKABSFORM_I_NAVN = re.compile(
    r"\b(aps|a/s|i/s|k/s|p/s|ivs)\b(?!.*\b(a\.?m\.?b\.?a|f\.?m\.?b\.?a)\b)",
    re.IGNORECASE,
)

_KOMPILEREDE_NAVNE = tuple((re.compile(m, re.IGNORECASE), t) for m, t in NAVNE_MOENSTRE)
_KOMPILEREDE_UDELUK = tuple(re.compile(m, re.IGNORECASE) for m in UDELUK_MOENSTRE)


@dataclass(frozen=True)
class Klassifikation:
    type: Foreningstype
    konfidens: float
    begrundelse: str

    @property
    def relevant(self) -> bool:
        """Skal foreningen med i datasættet?"""
        return self.type is not Foreningstype.UKENDT and self.konfidens >= 0.5


def klassificer(navn: str, branchekode: str | None = None) -> Klassifikation:
    """Bestem foreningstype ud fra navn og branchekode.

    Branchekoden er det stærkeste signal, men 10-20 % er fejlkodede, så navnet
    bruges både til at bekræfte og til at redde de fejlkodede.
    """
    navn_n = _normaliser(navn)
    if not navn_n:
        # Uden navn kan branchekoden ikke verificeres, og branchekoder alene er
        # for upålidelige til at bære en klassifikation.
        return Klassifikation(Foreningstype.UKENDT, 0.0, "intet navn")

    for m in _KOMPILEREDE_UDELUK:
        if m.search(navn_n):
            return Klassifikation(
                Foreningstype.UKENDT, 0.0, f"udelukket af navnemønster: {m.pattern}"
            )

    if SELSKABSFORM_I_NAVN.search(navn_n):
        return Klassifikation(Foreningstype.UKENDT, 0.0, "selskabsform i navn")

    navnetype: Foreningstype | None = None
    navnemoenster = ""
    for m, t in _KOMPILEREDE_NAVNE:
        if m.search(navn_n):
            navnetype, navnemoenster = t, m.pattern
            break

    branchetype = {
        BRANCHE_ANDEL: Foreningstype.ANDEL,
        BRANCHE_ALMEN: Foreningstype.ALMEN_ORG,
    }.get(branchekode or "")

    # Begge kilder enige — højeste konfidens.
    if branchetype and navnetype and branchetype == navnetype:
        return Klassifikation(branchetype, 1.0, f"branche {branchekode} + navn")

    # Uenige: navnet vinder. Erfaringsmæssigt er navnet mere pålideligt end
    # branchekoden, som ofte er sat én gang ved stiftelsen og aldrig rettet.
    if branchetype and navnetype:
        return Klassifikation(
            navnetype, 0.75, f"navn ({navnemoenster}) tilsidesætter branche {branchekode}"
        )

    if branchetype:
        return Klassifikation(branchetype, 0.8, f"branche {branchekode}")

    if navnetype:
        # Navnesignal i en plausibel branche er stærkere end navn alene.
        if branchekode in RELEVANTE_BRANCHER:
            return Klassifikation(navnetype, 0.85, f"navn ({navnemoenster}) + relevant branche")
        return Klassifikation(navnetype, 0.6, f"navn ({navnemoenster})")

    return Klassifikation(Foreningstype.UKENDT, 0.0, "intet signal")


def _normaliser(navn: str) -> str:
    return re.sub(r"\s+", " ", navn or "").strip().lower()
