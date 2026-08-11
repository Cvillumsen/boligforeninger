# 06 — Drift og kørsel

## Adgange der skal søges (gør det først — de har leveringstid)

| Kilde | Kontakt | Pris | Bemærkning |
|---|---|---|---|
| CVR system-til-system | `cvrselvbetjening@erst.dk` | Gratis | Kræver underskrevet erklæring om reklamebeskyttelse |
| Datafordeleren | `datafordeler.dk/administration` (selvbetjening) | Gratis | Opret bruger → IT-system → tjenestebruger |
| EMOData | `emo-info@ens.dk` | Gratis | **Spørg eksplicit om kommerciel videreanvendelse** |
| Søge-API | Brave Search API / Bing | ~2.000–5.000 kr. for 20.000 opslag | Kun til website-discovery |
| LBF Datavarehus | `lbf.dk` | Ukendt | Afklar om kommerciel aktør kan få adgang |

## Kørselsplan

```bash
# Fase 0 — database (idempotent, kan køres igen)
boligdata init-db                 # bruger DATABASE_URL
boligdata init-db --dry-run       # udskriv SQL i stedet, til Supabases SQL Editor

# Fase 1 — universet (kør én gang, derefter ugentligt delta)
boligdata seed-cvr --branche 682020 --branche 682010
boligdata seed-cvr --branche 682030 --navnesoegning   # ejerforeninger + fejlkodede

# Fase 2 — ejendom og bygning (kvartalsvis)
boligdata enrich-ejendom

# Fase 3 — hjemmesider og indhold (halvårligt)
boligdata discover-websites
boligdata crawl-sites --forsinkelse 2.0

# Leverance
boligdata export --segment vinduespudser --ud udtraek-vinduespudser.csv
```

Alle trin er idempotente: de springer over hvad der allerede er hentet, så en
afbrudt kørsel genoptages ved blot at køre kommandoen igen.

### Forventet varighed

| Trin | Varighed | Flaskehals |
|---|---|---|
| `seed-cvr` | 10–30 min | CVR scroll-API |
| `enrich-ejendom` | 4–12 timer | Datafordeler REST — brug fildownload i produktion |
| `discover-websites` | 3–6 timer | DNS + søge-API |
| `crawl-sites` | **3–7 døgn** | Bevidst hastighedsbegrænsning, 2 s/domæne |

Crawlet er langsomt med vilje. Se `docs/05-jura.md` §5 — det er ikke et problem
der skal optimeres væk.

## Datakvalitet — hvad der skal måles hver kørsel

| Måltal | Alarmtærskel |
|---|---|
| Andel foreninger med bekræftet BFE-kobling | < 70 % |
| Andel med `ejer_bekraeftet = true` | < 60 % |
| Andel med hjemmeside fundet | < 35 % |
| Andel med `antal_boliger` udfyldt | < 80 % |
| Nye foreninger pr. uge | > 200 (tyder på klassifikationsfejl) |
| Foreninger uden ændring i 24 mdr. | Markér til verifikation |

**Stikprøvekontrol:** tag 50 tilfældige foreninger pr. kvartal og verificér
manuelt mod `datacvr.virk.dk` og `bbr.dk`. Det er den eneste måde at opdage
systematiske fejl der ikke udløser en alarm.

## Kendte faldgruber

1. **CVR-adressen er administrators.** Rammer 20–30 %. Derfor er
   Ejerfortegnelsen-opslag på CVR-nummer primærvejen, ikke adressevasken.
2. **Almene afdelinger deler CVR-nummer** med boligorganisationen. Antallet af
   "foreninger" undervurderer antallet af faktiske salgsmål betydeligt.
3. **Fejlkodet branche.** Kør altid `--navnesoegning` ved fuldudtræk.
4. **PDF-referater er ofte scannede billeder** uden tekstlag. OCR er ikke
   implementeret; disse springes over. Forventet tab: 10–20 % af referaterne.
5. **Reklamebeskyttelse kan slås til efter indsamling.** Genkontrollér ved hver
   leverance, ikke kun ved indsamling.

## Hvad prototypen endnu ikke gør

Ærlig status, så ingen bygger et salg oven på noget der ikke findes:

- ❌ Ingen Postgres-**indlæsning** — trinnene skriver stadig JSONL.
  `boligdata init-db` opretter skemaet, men der er endnu ingen kode der
  skriver pipelinens output ind i tabellerne.
- ❌ Intet raw-lag i database (kun filer)
- ❌ EMO-integration (energimærkedata) — kilden er kortlagt, koden mangler
- ❌ GeoDanmark/DHM — præcist tagareal, fortovslængde, NDVI-grønt areal
- ❌ LBF-integration
- ❌ Platformsspecifikke parsere for probo.dk, voresforening.dk m.fl.
- ❌ OCR af scannede referater
- ❌ Delta-/opdateringskørsel er defineret i `CvrKlient.hent_delta`, men ikke
  koblet på CLI'en

Implementeret og testet: CVR-udtræk og -parsing, klassifikation af foreningstype,
adressevask, BBR/Matrikel/EJF-klienter, beregnede arealer, website-discovery,
crawler, kontakt-/signaludtræk, persondataredigering og eksportfilter.

**Ingen af det er kørt mod live data endnu** — der mangler credentials, og
udviklingsmiljøet har ikke netadgang til de danske API-domæner.
