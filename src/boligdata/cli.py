"""Kommandolinje til pipelinen.

Hvert trin er idempotent og kan køres igen efter en afbrydelse.

    boligdata seed-cvr --branche 682020
    boligdata enrich-ejendom
    boligdata discover-websites
    boligdata crawl-sites
    boligdata export --segment vinduespudser
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import sys
from pathlib import Path

from .beregn import (
    Adgangsmetode,
    antal_vinduer,
    befaestet_areal,
    er_relevant_for,
    groent_areal,
    tagareal,
    vinduespudsning_metode,
)
from .config import Config
from .extract.dokument import klassificer_dokument, udtraek_tekst
from .extract.kontakt import find_emails, find_telefoner
from .extract.redact import redigér_citat
from .extract.signal import find_signaler
from .klassifikation import BRANCHE_ALMEN, BRANCHE_ANDEL

log = logging.getLogger("boligdata")

NAVNEFRASER = [
    "andelsboligforening",
    "andelsboligforeningen",
    "boligforening",
    "boligselskab",
    "ejerforening",
]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="boligdata", description=__doc__)
    p.add_argument("--verbose", "-v", action="store_true")
    p.add_argument("--data", type=Path, default=Path("data"), help="arbejdsmappe")
    under = p.add_subparsers(dest="kommando", required=True)

    i = under.add_parser("init-db", help="opret skema i databasen")
    i.add_argument("--skema", type=Path, default=Path("schema/schema.sql"))
    i.add_argument("--dry-run", action="store_true", help="vis SQL uden at køre den")

    s = under.add_parser("seed-cvr", help="hent foreninger fra CVR")
    s.add_argument("--branche", action="append", default=None)
    s.add_argument("--navnesoegning", action="store_true", help="fang fejlkodede foreninger")
    s.add_argument("--maks", type=int, default=0, help="0 = ingen grænse")

    e = under.add_parser("enrich-ejendom", help="find ejendomme, bygninger og arealer")
    e.add_argument("--maks", type=int, default=0)

    d = under.add_parser("discover-websites", help="find foreningernes hjemmesider")
    d.add_argument("--maks", type=int, default=0)

    c = under.add_parser("crawl-sites", help="hent referater og kontakter")
    c.add_argument("--maks", type=int, default=0)
    c.add_argument("--forsinkelse", type=float, default=2.0)

    x = under.add_parser("export", help="lav segmentudtræk")
    x.add_argument("--segment", default="alle")
    x.add_argument("--ud", type=Path, default=Path("udtraek.csv"))

    args = p.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    cfg = Config.fra_miljoe()
    args.data.mkdir(parents=True, exist_ok=True)

    match args.kommando:
        case "init-db":
            return _init_db(cfg, args)
        case "seed-cvr":
            return _seed_cvr(cfg, args)
        case "enrich-ejendom":
            return _enrich_ejendom(cfg, args)
        case "discover-websites":
            return _discover(cfg, args)
        case "crawl-sites":
            return _crawl(cfg, args)
        case "export":
            return _export(args)
        case _:
            p.error("ukendt kommando")
            return 2


# --------------------------------------------------------------------- trin


def _init_db(cfg: Config, args: argparse.Namespace) -> int:
    """Opret skemaet i databasen. Idempotent — kan køres igen uden skade.

    Forbind som ejer/service role, ikke som en klientrolle: skemaet slår RLS
    til på alle tabeller, og pipelinen skal kunne skrive uden om det.
    """
    sti: Path = args.skema
    if not sti.exists():
        log.error("skemafil ikke fundet: %s", sti)
        return 1

    sql = sti.read_text(encoding="utf-8")

    if args.dry_run:
        print(sql)
        return 0

    try:
        import psycopg
    except ImportError:
        log.error("psycopg mangler — kør: pip install -e '.[dev]'")
        return 1

    # Skjul adgangskoden i loggen.
    sikker_url = re.sub(r"://[^:]+:[^@]+@", "://***:***@", cfg.database_url)
    log.info("kører %s mod %s", sti, sikker_url)

    try:
        with psycopg.connect(cfg.database_url, autocommit=True) as forbindelse:
            forbindelse.execute(sql)
    except psycopg.Error as fejl:
        log.error("skemaoprettelse fejlede: %s", fejl)
        return 1

    log.info("skema oprettet")
    return 0


def _seed_cvr(cfg: Config, args: argparse.Namespace) -> int:
    from .sources.cvr import CvrKlient, parse_virksomhed

    bruger, kode = cfg.kraev_cvr()
    brancher = args.branche or [BRANCHE_ANDEL, BRANCHE_ALMEN]
    ud = args.data / "foreninger.jsonl"

    kendte = _laes_noegler(ud, "cvr_nummer")
    log.info("kender %d foreninger i forvejen", len(kendte))

    nye = 0
    with CvrKlient(bruger, kode, cfg.cvr_base_url) as klient, ud.open("a", encoding="utf-8") as f:
        kilder = [klient.hent_branche(brancher)]
        if args.navnesoegning:
            kilder.append(klient.hent_navnesoegning(NAVNEFRASER))

        for kilde in kilder:
            for raa in kilde:
                forening = parse_virksomhed(raa)
                if forening is None or forening.cvr_nummer in kendte:
                    continue
                kendte.add(forening.cvr_nummer)
                f.write(json.dumps(_som_dict(forening), ensure_ascii=False) + "\n")
                nye += 1
                if nye % 500 == 0:
                    log.info("%d nye foreninger", nye)
                if args.maks and nye >= args.maks:
                    log.info("nåede --maks %d", args.maks)
                    return 0

    log.info("færdig: %d nye foreninger -> %s", nye, ud)
    return 0


def _enrich_ejendom(cfg: Config, args: argparse.Namespace) -> int:
    """Forening -> ejendom -> bygning -> beregnede arealer.

    Primærvej er opslag i Ejerfortegnelsen på CVR-nummer. Adressevask via DAWA
    bruges kun som fallback, fordi CVR-adressen for 20-30 % af foreningerne er
    administrators adresse og ikke ejendommen. Se docs/04-datamodel.md.
    """
    from .sources.datafordeler import DatafordelerKlient
    from .sources.dawa import DawaKlient

    bruger, kode = cfg.kraev_datafordeler()
    ind = args.data / "foreninger.jsonl"
    ud = args.data / "ejendomme.jsonl"
    if not ind.exists():
        log.error("kør 'boligdata seed-cvr' først — %s mangler", ind)
        return 1

    kendte = _laes_noegler(ud, "cvr_nummer")
    antal = 0

    with (
        DatafordelerKlient(bruger, kode) as df,
        DawaKlient() as dawa,
        ud.open("a", encoding="utf-8") as f,
    ):
        for forening in _laes_jsonl(ind):
            cvr = forening["cvr_nummer"]
            if cvr in kendte:
                continue

            try:
                ejerskaber = df.ejendomme_for_cvr(cvr)
                if not ejerskaber and forening.get("adresse_raa"):
                    adresse = dawa.vask(forening["adresse_raa"])
                    if adresse:
                        for bfe in dawa.bfe_for_adresse(adresse.adgangsadresse_id):
                            ejerskaber.extend(df.ejere_af_bfe(bfe))

                raekker = [
                    _ejendomsraekke(df, cvr, e) for e in ejerskaber if e.bfe_nummer
                ]
            except Exception as fejl:  # noqa: BLE001 - én forening må ikke vælte batchkørslen
                log.warning("cvr %s fejlede: %s", cvr, fejl)
                continue

            for raekke in raekker:
                f.write(json.dumps(raekke, ensure_ascii=False) + "\n")
            kendte.add(cvr)
            antal += 1
            if args.maks and antal >= args.maks:
                break

    log.info("berigede %d foreninger -> %s", antal, ud)
    return 0


def _ejendomsraekke(df, cvr: int, ejerskab) -> dict:
    bfe = ejerskab.bfe_nummer
    jordstykke = df.jordstykke_for_bfe(bfe)
    bygninger = df.bygninger_paa_bfe(bfe)
    enheder = df.enheder_paa_bfe(bfe)
    grundareal = jordstykke.grundareal_m2 if jordstykke else None
    samlet_bebygget = sum(b.bebygget_areal_m2 or 0 for b in bygninger)

    return {
        "cvr_nummer": cvr,
        "bfe_nummer": bfe,
        "ejer_navn": ejerskab.ejer_navn,
        "ejer_cvr": ejerskab.ejer_cvr,
        "ejer_bekraeftet": ejerskab.ejer_cvr == cvr,
        "grundareal_m2": grundareal,
        "matrikelnummer": jordstykke.matrikelnummer if jordstykke else None,
        "antal_boliger": len(enheder),
        "antal_bygninger": len(bygninger),
        "befaestet_areal_m2": _vaerdi(befaestet_areal(grundareal, samlet_bebygget)),
        "groent_areal_m2": _vaerdi(groent_areal(grundareal, samlet_bebygget)),
        "bygninger": [_bygningsraekke(b) for b in bygninger],
    }


def _bygningsraekke(b) -> dict:
    tag = tagareal(b.bebygget_areal_m2, b.tagdaekning_kode, b.antal_etager)
    vinduer = antal_vinduer(b.boligareal_m2, erhvervsareal_m2=b.erhvervsareal_m2)
    metode: Adgangsmetode = vinduespudsning_metode(b.antal_etager)

    return {
        "id": b.id,
        "opfoerelsesaar": b.opfoerelsesaar,
        "bebygget_areal_m2": b.bebygget_areal_m2,
        "boligareal_m2": b.boligareal_m2,
        "antal_etager": b.antal_etager,
        "tagdaekning_kode": b.tagdaekning_kode,
        "tagareal_m2": _vaerdi(tag),
        "tagareal_usikkerhed_pct": tag.usikkerhed_pct if tag else None,
        "tagareal_metode": tag.metode if tag else None,
        "antal_vinduer": _vaerdi(vinduer),
        "antal_vinduer_usikkerhed_pct": vinduer.usikkerhed_pct if vinduer else None,
        "vinduespudsning_metode": str(metode),
    }


def _discover(cfg: Config, args: argparse.Namespace) -> int:
    from .web.discover import WebsiteFinder

    ind = args.data / "foreninger.jsonl"
    ud = args.data / "websites.jsonl"
    if not ind.exists():
        log.error("kør 'boligdata seed-cvr' først")
        return 1

    kendte = _laes_noegler(ud, "cvr_nummer")
    fundet = 0
    behandlet = 0

    with (
        WebsiteFinder(cfg.soege_api_noegle, cfg.soege_udbyder) as finder,
        ud.open("a", encoding="utf-8") as f,
    ):
        for forening in _laes_jsonl(ind):
            cvr = forening["cvr_nummer"]
            if cvr in kendte:
                continue
            behandlet += 1

            fund = finder.find(
                forening["navn"], forening.get("postnr"), forening.get("hjemmeside")
            )
            if fund:
                f.write(
                    json.dumps(
                        {
                            "cvr_nummer": cvr,
                            "url": fund.url,
                            "metode": fund.metode,
                            "konfidens": fund.konfidens,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                fundet += 1
            if args.maks and behandlet >= args.maks:
                break

    andel = fundet / behandlet if behandlet else 0
    log.info("fandt %d hjemmesider ud af %d (%.0f %%)", fundet, behandlet, andel * 100)
    return 0


def _crawl(cfg: Config, args: argparse.Namespace) -> int:
    from .web.crawl import Crawler

    ind = args.data / "websites.jsonl"
    ud_dok = args.data / "dokumenter.jsonl"
    ud_kontakt = args.data / "kontakter.jsonl"
    ud_signal = args.data / "signaler.jsonl"
    if not ind.exists():
        log.error("kør 'boligdata discover-websites' først")
        return 1

    kendte = _laes_noegler(ud_dok, "cvr_nummer")
    opt_out = _laes_opt_out(args.data / "opt_out.txt")
    antal = 0

    with (
        Crawler(cfg.crawler_kontakt_url, forsinkelse=args.forsinkelse, opt_out_domaener=opt_out)
        as crawler,
        ud_dok.open("a", encoding="utf-8") as f_dok,
        ud_kontakt.open("a", encoding="utf-8") as f_kon,
        ud_signal.open("a", encoding="utf-8") as f_sig,
    ):
        for post in _laes_jsonl(ind):
            cvr = post["cvr_nummer"]
            if cvr in kendte:
                continue

            try:
                sider = crawler.crawl(post["url"])
            except Exception as fejl:  # noqa: BLE001 - ét domæne må ikke vælte batchkørslen
                log.warning("crawl af %s fejlede: %s", post["url"], fejl)
                continue

            for side in sider:
                tekst = udtraek_tekst(side.indhold, side.content_type, side.url)
                if not tekst:
                    continue

                dtype = klassificer_dokument(side.url)
                f_dok.write(
                    json.dumps(
                        {
                            "cvr_nummer": cvr,
                            "url": side.url,
                            "type": str(dtype),
                            "tegn": len(tekst),
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )

                for kontakt in find_emails(tekst, side.url):
                    f_kon.write(
                        json.dumps(
                            {
                                "cvr_nummer": cvr,
                                "type": str(kontakt.type),
                                "email": kontakt.email,
                                "navn": kontakt.navn,
                                "rolle": kontakt.rolle,
                                "maa_eksporteres": kontakt.maa_eksporteres,
                                "kilde_url": side.url,
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )

                for telefon in find_telefoner(tekst)[:3]:
                    f_kon.write(
                        json.dumps(
                            {
                                "cvr_nummer": cvr,
                                "type": "funktionspostkasse",
                                "telefon": telefon,
                                "maa_eksporteres": True,
                                "kilde_url": side.url,
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )

                for signal in find_signaler(tekst, side.url):
                    # Referater indeholder beboernavne — citatet redigeres før
                    # lagring, og kasseres helt hvis det rører et følsomt emne.
                    citat = redigér_citat(signal.citat)
                    if citat is None:
                        continue
                    f_sig.write(
                        json.dumps(
                            {
                                "cvr_nummer": cvr,
                                "type": signal.type,
                                "sikkerhed": signal.sikkerhed,
                                "citat": citat,
                                "signaldato": (
                                    signal.signaldato.isoformat() if signal.signaldato else None
                                ),
                                "kilde_url": signal.kilde_url,
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )

            kendte.add(cvr)
            antal += 1
            log.info("crawlet %s (%d sider)", post["url"], len(sider))
            if args.maks and antal >= args.maks:
                break

    log.info("crawlede %d foreninger", antal)
    return 0


def _export(args: argparse.Namespace) -> int:
    """Segmentudtræk med licens- og reklamebeskyttelsesfilter."""
    foreninger = {f["cvr_nummer"]: f for f in _laes_jsonl(args.data / "foreninger.jsonl")}
    ejendomme: dict[int, dict] = {}
    for e in _laes_jsonl(args.data / "ejendomme.jsonl"):
        ejendomme.setdefault(e["cvr_nummer"], e)

    kolonner = [
        "cvr_nummer", "navn", "type", "adresse_raa", "postnr", "postby", "kommune",
        "telefon", "hjemmeside", "antal_boliger", "grundareal_m2",
        "befaestet_areal_m2", "groent_areal_m2", "bebygget_areal_m2",
        "antal_etager", "opfoerelsesaar", "tagareal_m2", "tagareal_usikkerhed_pct",
        "antal_vinduer", "vinduespudsning_metode",
    ]

    skrevet = udeladt_reklame = 0
    with args.ud.open("w", encoding="utf-8", newline="") as f:
        skriver = csv.DictWriter(f, fieldnames=kolonner, extrasaction="ignore")
        skriver.writeheader()

        for cvr, forening in foreninger.items():
            # Kontraktligt vilkår for CVR-adgangen. Se docs/05-jura.md §1.
            if forening.get("reklamebeskyttet"):
                udeladt_reklame += 1
                continue
            if not forening.get("aktiv", True):
                continue

            ejendom = ejendomme.get(cvr, {})
            bygning = (ejendom.get("bygninger") or [{}])[0]

            if not er_relevant_for(
                args.segment, ejendom.get("antal_boliger"), bygning.get("antal_etager")
            ):
                continue

            skriver.writerow({**forening, **ejendom, **bygning})
            skrevet += 1

    log.info(
        "skrev %d rækker til %s (%d udeladt pga. reklamebeskyttelse)",
        skrevet, args.ud, udeladt_reklame,
    )
    _skriv_kildeangivelse(args.ud)
    return 0


def _skriv_kildeangivelse(ud: Path) -> None:
    """CC BY 4.0 kræver kildeangivelse ved videredistribution — ikke valgfrit."""
    ud.with_suffix(".kilder.txt").write_text(
        "Datakilder\n"
        "==========\n"
        "CVR — Erhvervsstyrelsen, Det Centrale Virksomhedsregister.\n"
        "BBR — Bygnings- og Boligregistret via Datafordeleren, CC BY 4.0.\n"
        "Matriklen — Klimadatastyrelsen via Datafordeleren, CC BY 4.0.\n"
        "Ejerfortegnelsen — via Datafordeleren, CC BY 4.0.\n"
        "Adresser — DAR/DAWA, Dataforsyningen, CC BY 4.0.\n"
        "\n"
        "Felterne tagareal_m2, antal_vinduer, befaestet_areal_m2 og\n"
        "groent_areal_m2 er BEREGNEDE estimater, ikke registrerede værdier.\n"
        "Se kolonnen tagareal_usikkerhed_pct.\n",
        encoding="utf-8",
    )


# --------------------------------------------------------------- hjælpefunk.


def _laes_jsonl(sti: Path):
    if not sti.exists():
        return
    with sti.open(encoding="utf-8") as f:
        for linje in f:
            linje = linje.strip()
            if linje:
                yield json.loads(linje)


def _laes_noegler(sti: Path, noegle: str) -> set:
    return {p[noegle] for p in _laes_jsonl(sti) if noegle in p}


def _laes_opt_out(sti: Path) -> frozenset[str]:
    """Domæner der har bedt om ikke at blive crawlet. Se docs/05-jura.md §5."""
    if not sti.exists():
        return frozenset()
    linjer = sti.read_text(encoding="utf-8").splitlines()
    return frozenset(
        linje.strip().lower().removeprefix("www.")
        for linje in linjer
        if linje.strip() and not linje.startswith("#")
    )


def _som_dict(obj) -> dict:
    from dataclasses import asdict, is_dataclass

    d = asdict(obj) if is_dataclass(obj) else dict(obj)
    return {k: (str(v) if hasattr(v, "value") else v) for k, v in d.items()}


def _vaerdi(estimat) -> float | None:
    return estimat.vaerdi if estimat else None


if __name__ == "__main__":
    sys.exit(main())
