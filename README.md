# Boligforeninger — datagrundlag og scraper

Formål: opbygge en komplet, opdateret database over **danske andelsboligforeninger,
almene boligorganisationer/afdelinger og ejerforeninger** med kontaktoplysninger,
bestyrelse/administrator, samt bygnings- og grunddata — som datagrundlag for salg af
leads og markedsdata til vinduespudsere, snerydningsfirmaer, anlægsgartnere,
kloak/TV-inspektion, tagfirmaer, malere m.fl.

## Status

Planlægnings- og prototypefase. Ingen produktionsdrift endnu.

| Leverance | Status |
|---|---|
| Kildekatalog | ✅ `docs/02-kilder.md` |
| Datapunkt-katalog | ✅ `docs/03-datapunkter.md` |
| Datamodel + SQL-skema | ✅ `docs/04-datamodel.md`, `schema/schema.sql` |
| Jura / GDPR / markedsføring | ✅ `docs/05-jura.md` |
| Scraper-prototype | ✅ `src/boligdata/` (kræver API-nøgler, se nedenfor) |
| Produktionskørsel | ⬜ Ikke påbegyndt |

## Dokumentation

| Dokument | Indhold |
|---|---|
| [`docs/01-strategi.md`](docs/01-strategi.md) | Overordnet plan, faser, arkitektur, risici, økonomi |
| [`docs/02-kilder.md`](docs/02-kilder.md) | Hver enkelt datakilde: adgang, pris, licens, rate limits, faldgruber |
| [`docs/03-datapunkter.md`](docs/03-datapunkter.md) | Komplet datapunktliste pr. entitet, med kilde og køber-værdi |
| [`docs/04-datamodel.md`](docs/04-datamodel.md) | Entiteter, nøgler, join-strategi, provenance |
| [`docs/05-jura.md`](docs/05-jura.md) | GDPR, markedsføringsloven §10, reklamebeskyttelse, licensvilkår |
| [`docs/06-koersel.md`](docs/06-koersel.md) | Praktisk drift: adgangsansøgninger, kørselsplan, kvalitetssikring |

## Kom i gang

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env      # udfyld API-credentials
pytest                    # offline-tests af parsere/normalisering
```

Kør pipeline (kræver credentials):

```bash
boligdata init-db                          # opret skema i Postgres/SQLite
boligdata seed-cvr --branche 682020        # private andelsboligforeninger
boligdata seed-cvr --branche 682010        # almene boligorganisationer
boligdata enrich-adresse                   # adresse -> adgangsadresse-id + BFE
boligdata enrich-bbr                       # BBR bygning/grund + matrikel
boligdata discover-websites                # find foreningens hjemmeside
boligdata crawl-sites                      # referater, vedtægter, kontakter
boligdata export --segment vinduespudser   # CSV/Parquet-udtræk
```

Alle trin er idempotente og genoptagelige — hvert delresultat gemmes med
kilde, hentetidspunkt og checksum, så en afbrudt kørsel kan fortsætte.

> **Netværk:** de danske datakilder (`datafordeler.dk`, `distribution.virk.dk`,
> `api.dataforsyningen.dk`, `emoweb.dk`) skal være tilladt i netværkspolitikken.
> I sandkasse-miljøer uden udgående adgang kan pipelinen køres med
> `--fixtures tests/fixtures/` mod gemte svar.
