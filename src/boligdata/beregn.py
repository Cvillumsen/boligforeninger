"""Afledte salgsdatapunkter — tagareal, vinduer, arealer, kompleksitet.

Ren logik uden afhængigheder. Se docs/03-datapunkter.md §5.

Alle funktioner returnerer et estimat SAMMEN MED sin usikkerhed. Et estimat uden
usikkerhed er en påstand, og påstande kan vi ikke sælge.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True)
class Estimat:
    vaerdi: float
    usikkerhed_pct: float
    metode: str

    def __str__(self) -> str:
        return f"{self.vaerdi:,.0f} ±{self.usikkerhed_pct:.0f}% ({self.metode})"


# ------------------------------------------------------------------- tagareal

# BBR byg033 Tagdækningsmateriale -> typisk hældning -> arealfaktor ift. fodaftryk.
# Faktor = 1 / cos(hældning). Fladt tag = 1,0; 45° = 1,41.
TAGFAKTOR_PR_MATERIALE: dict[str, float] = {
    "1": 1.02,   # built-up (tagpap) — reelt fladt
    "2": 1.02,   # tagpap med lille hældning
    "3": 1.25,   # fibercement, bølgeplader (~35°)
    "4": 1.05,   # fibercement, plader
    "5": 1.30,   # betontagsten (~40°)
    "6": 1.30,   # tegl (~40°)
    "7": 1.15,   # metal
    "10": 1.35,  # stråtag (~50°)
    "11": 1.20,  # levende tag / grønt tag
    "12": 1.25,  # glas
    "20": 1.20,  # andet
    "80": 1.20,  # ukendt
}

FLADT_TAG_MATERIALER = frozenset({"1", "2", "4"})

# Høje etagebygninger har oftere fladt/lavt tag, uanset materialekode.
ETAGER_FLADT_TAG = 5


def tagareal(
    bebygget_areal_m2: float | None,
    tagdaekning_kode: str | None = None,
    antal_etager: int | None = None,
) -> Estimat | None:
    """Estimér tagareal ud fra BBR-fodaftryk og tagmateriale.

    Dette er den billige metode (±20 %). Den præcise metode kræver
    GeoDanmark-bygningspolygon skåret mod DHM/Overflade — se
    ``tagareal_praecis`` og docs/02-kilder.md §C2.
    """
    if not bebygget_areal_m2 or bebygget_areal_m2 <= 0:
        return None

    kode = (tagdaekning_kode or "").strip()
    faktor = TAGFAKTOR_PR_MATERIALE.get(kode)

    if faktor is None:
        faktor, usikkerhed = 1.20, 30.0
    elif kode in FLADT_TAG_MATERIALER:
        usikkerhed = 10.0
    else:
        usikkerhed = 20.0

    # Bygninger over ~5 etager er næsten altid fladt/lavt tag i dansk byggeri,
    # også hvor BBR angiver tegl (som så sidder på en mansard eller en kvist).
    if antal_etager and antal_etager >= ETAGER_FLADT_TAG and faktor > 1.10:
        faktor = 1.10
        usikkerhed = 25.0

    return Estimat(
        vaerdi=round(bebygget_areal_m2 * faktor, 1),
        usikkerhed_pct=usikkerhed,
        metode=f"bebygget_areal x {faktor:.2f} (tagkode {kode or 'ukendt'})",
    )


def tagareal_praecis(tagflader_m2: list[float]) -> Estimat:
    """Tagareal fra segmenterede tagflader (GeoDanmark + DHM). ±5 %."""
    return Estimat(
        vaerdi=round(sum(tagflader_m2), 1),
        usikkerhed_pct=5.0,
        metode=f"DHM-tagfladesegmentering ({len(tagflader_m2)} flader)",
    )


# -------------------------------------------------------------------- vinduer

# Typisk vinduesareal ift. boligareal i dansk etagebyggeri. Bygningsreglementet
# har historisk krævet mindst 10 %; ældre karrébyggeri ligger på 13-18 %.
VINDUESANDEL_AF_BOLIGAREAL = 0.15
GNS_VINDUESAREAL_M2 = 1.8


def antal_vinduer(
    boligareal_m2: float | None,
    vinduesareal_m2: float | None = None,
    erhvervsareal_m2: float | None = None,
) -> Estimat | None:
    """Estimér antal vinduer.

    Hvis ``vinduesareal_m2`` er kendt fra energimærkets XML, bruges det — det er
    en faktisk registrering og langt bedre end en andel af boligarealet.
    """
    if vinduesareal_m2 and vinduesareal_m2 > 0:
        return Estimat(
            vaerdi=round(vinduesareal_m2 / GNS_VINDUESAREAL_M2),
            usikkerhed_pct=15.0,
            metode="energimærke vinduesareal / 1,8 m²",
        )

    samlet = (boligareal_m2 or 0) + (erhvervsareal_m2 or 0)
    if samlet <= 0:
        return None

    areal = samlet * VINDUESANDEL_AF_BOLIGAREAL
    return Estimat(
        vaerdi=round(areal / GNS_VINDUESAREAL_M2),
        usikkerhed_pct=30.0,
        metode=f"{VINDUESANDEL_AF_BOLIGAREAL:.0%} af etageareal / 1,8 m²",
    )


class Adgangsmetode(StrEnum):
    """Hvordan vinduespudseren kommer til. Afgør prissætning og udstyr."""

    STIGE = "stige"
    REACHPOLE = "reachpole"      # teleskopstang med rent vand, op til ~4 etager
    LIFT = "lift"
    STILLADS = "stillads"


def vinduespudsning_metode(antal_etager: int | None, elevator: bool | None = None) -> Adgangsmetode:
    """Vurder adgangsmetode ud fra bygningshøjde."""
    etager = antal_etager or 1
    if etager <= 2:
        return Adgangsmetode.STIGE
    if etager <= 4:
        return Adgangsmetode.REACHPOLE
    if etager <= 8:
        return Adgangsmetode.LIFT
    return Adgangsmetode.STILLADS


def facadeareal(
    bygningsomkreds_m: float | None,
    antal_etager: int | None,
    etagehoejde_m: float = 2.8,
) -> Estimat | None:
    """Facadeareal fra omkreds x højde. Omkredsen kommer fra bygningspolygonen."""
    if not bygningsomkreds_m or not antal_etager:
        return None
    return Estimat(
        vaerdi=round(bygningsomkreds_m * antal_etager * etagehoejde_m, 1),
        usikkerhed_pct=15.0,
        metode=f"omkreds x {antal_etager} etager x {etagehoejde_m} m",
    )


# -------------------------------------------------------- grund- og udearealer


def befaestet_areal(
    grundareal_m2: float | None,
    bebygget_areal_m2: float | None,
    groent_areal_m2: float | None = None,
) -> Estimat | None:
    """Befæstet areal = grund − bebygget − grønt. Målgruppe: snerydning.

    Uden et målt grønt areal antages 40 % af det ubebyggede areal at være grønt.
    Det er et groft gæt, og usikkerheden afspejler det.
    """
    if not grundareal_m2 or grundareal_m2 <= 0:
        return None
    bebygget = bebygget_areal_m2 or 0
    ubebygget = max(grundareal_m2 - bebygget, 0)

    if groent_areal_m2 is not None:
        vaerdi = max(ubebygget - groent_areal_m2, 0)
        return Estimat(vaerdi, 15.0, "grund − bebygget − målt grønt areal")

    return Estimat(round(ubebygget * 0.60, 1), 35.0, "60 % af ubebygget areal (antaget)")


def groent_areal(
    grundareal_m2: float | None,
    bebygget_areal_m2: float | None,
    ndvi_areal_m2: float | None = None,
) -> Estimat | None:
    """Grønt areal. Målgruppe: anlægsgartner."""
    if ndvi_areal_m2 is not None:
        return Estimat(round(ndvi_areal_m2, 1), 15.0, "NDVI-klassifikation af ortofoto")
    if not grundareal_m2 or grundareal_m2 <= 0:
        return None
    ubebygget = max(grundareal_m2 - (bebygget_areal_m2 or 0), 0)
    return Estimat(round(ubebygget * 0.40, 1), 35.0, "40 % af ubebygget areal (antaget)")


# --------------------------------------------------------------- segmentering


def er_relevant_for(segment: str, antal_boliger: int | None, antal_etager: int | None) -> bool:
    """Groft filter for om en forening overhovedet er en kunde i et segment.

    Tærsklerne er hypoteser der skal justeres efter fase 0-kundeinterviews —
    ikke målte tal.
    """
    boliger = antal_boliger or 0
    match segment:
        case "vinduespudser":
            return boliger >= 10 and (antal_etager or 1) >= 2
        case "snerydning":
            return boliger >= 15
        case "anlaegsgartner":
            return boliger >= 20
        case "tag":
            return boliger >= 8
        case _:
            return boliger >= 5
