# 01 — Strategi og plan

## Målsætning

Én database over alle danske andelsboligforeninger, almene boligafdelinger og
ejerforeninger med (a) kontaktvej ind til beslutningstageren, (b) fysiske mål på
bygning og grund, og (c) tidsstemplede købssignaler — pakketeret og solgt som
leads/markedsdata til serviceleverandører i ejendomsbranchen.

**Hypotesen der skal bevises først:** at en vinduespudser vil betale for at vide,
at A/B Solgården har 4 etager, 186 vinduer og lige har opsagt sin nuværende
leverandør. Det bevises med 20 telefonsamtaler, ikke med kode.

---

## Universets størrelse

| Segment | Antal | Kilde |
|---|---|---|
| Private andelsboligforeninger | ~8.000 | CVR branchekode 682020; ABF har 5.450 medlemmer (~68 % dækning) |
| Almene boligorganisationer | ~500–600 | BL / CVR 682010 |
| Almene afdelinger | ~7.000 | LBF |
| Ejerforeninger | ~10.000+ | CVR 682030 (upræcist afgrænset) |
| **Relevant kernemålgruppe** | **~15.000** | Andel + almen |

Med ejerforeninger og grundejerforeninger: ~25.000–30.000. Til sammenligning er
markedet for ejendomsadministration domineret af få aktører — DEAS administrerer
>1.000 foreninger, Boligexperten ~500. **De 20 største administratorer dækker
formentlig 25–35 % af universet.** Det er både en genvej (få kilder, mange
foreninger) og en risiko (de kan selv bygge produktet).

---

## Faseplan

### Fase 0 — Validering (1–2 uger, ingen kode)

- [ ] 20 kundeinterviews: 7 vinduespudsere, 7 snerydningsfirmaer, 6 anlægsgartnere
- [ ] Afklar: hvad betaler de for i dag? Hvad koster deres nuværende leadkilde?
- [ ] Test prishypoteser: abonnement på segmentliste vs. pris pr. lead vs. API
- [ ] **Gate:** mindst 5 skriftlige tilkendegivelser om betalingsvilje

Uden denne gate bygger vi et datasæt ingen køber.

### Fase 1 — Universet (uge 1–2, parallelt med fase 0)

- [ ] Ansøg CVR system-til-system (`cvrselvbetjening@erst.dk`) — **gør dette i dag**, det er gratis og har leveringstid
- [ ] Opret Datafordeler-bruger + IT-system + tjenestebruger
- [ ] Ansøg EMOData (`emo-info@ens.dk`)
- [ ] Fuldudtræk af CVR for branchekoder 682010/682020/682030 + navnemønstre
- [ ] Klassificér foreningstype, afvis støj
- [ ] **Resultat:** ~20.000 foreninger med navn, CVR, adresse, status, kontaktfelter

### Fase 2 — Ejendom og bygning (uge 2–4)

- [ ] DAWA-adressevask: CVR-adresse → `adgangsadresse_id` → jordstykke → BFE
- [ ] BBR fildownload, lokal join på BFE/adresse
- [ ] Matriklen: grundareal, geometri
- [ ] Ejerfortegnelsen: bekræft forening ↔ ejendom
- [ ] Beregn `tagareal_m2_est`, `befaestet_areal_m2`, `antal_boliger`
- [ ] **Resultat: MVP-datasættet er sælgbart her.** Se `docs/03-datapunkter.md` §9.

### Fase 3 — Kontakter og signaler (uge 4–8)

- [ ] Website discovery (CVR-felt → domænegæt → søge-API → administratorportaler)
- [ ] Platformsparsere for `probo.dk`, `voresforening.dk`, `ebas.dk` m.fl.
- [ ] Crawl referater/vedtægter, PDF-tekstudtræk
- [ ] Kontakt- og rolleekstraktion
- [ ] Signalklassifikation (nøgleord først, sprogmodel senere)
- [ ] **Resultat:** differentieret produkt med købssignaler

### Fase 4 — Præcise arealer (uge 8–12)

- [ ] GeoDanmark bygningspolygoner + DHM
- [ ] Tagfladesegmentering, hældning, præcist tagareal
- [ ] NDVI-baseret grønt areal, fortovslængde
- [ ] EMO-XML: vinduesarealer, tagkonstruktion, forbedringsforslag
- [ ] **Resultat:** datapunkter ingen konkurrent har

### Fase 5 — Produkt og drift (løbende)

- [ ] Kundevendt eksport (CSV/Excel/API), segmentfiltre
- [ ] Ugentlig CVR-delta, kvartalsvis BBR-genindlæsning, halvårlig gencrawl
- [ ] Datakvalitetsovervågning og afvigelsesalarmer

---

## Arkitektur

```
┌────────────────────────────────────────────────────────────┐
│  KILDER                                                     │
│  CVR·ES   DAWA   BBR-fil   Matriklen   EJF   EMO   DHM  Web │
└──────┬───────┬──────┬──────────┬────────┬─────┬─────┬───────┘
       ▼       ▼      ▼          ▼        ▼     ▼     ▼
┌────────────────────────────────────────────────────────────┐
│  RAW-LAG — uændrede svar, gzip, sha256, hentetidspunkt      │
│  Genafspilbart. Ingen parsing. Fejl kan rulles tilbage.     │
└──────────────────────────┬─────────────────────────────────┘
                           ▼
┌────────────────────────────────────────────────────────────┐
│  NORMALISERING — parse → typede modeller → provenance       │
└──────────────────────────┬─────────────────────────────────┘
                           ▼
┌────────────────────────────────────────────────────────────┐
│  ENTITETSOPLØSNING — forening ↔ adresse ↔ BFE ↔ bygning     │
│  Nøgler: CVR-nr · adgangsadresse-uuid · BFE-nr              │
└──────────────────────────┬─────────────────────────────────┘
                           ▼
┌────────────────────────────────────────────────────────────┐
│  BEREGNING — tagareal, arealer, signaler, scoring           │
└──────────────────────────┬─────────────────────────────────┘
                           ▼
┌────────────────────────────────────────────────────────────┐
│  EKSPORT — segmentudtræk, licens- og samtykkefiltre         │
└────────────────────────────────────────────────────────────┘
```

**Principper:**

1. **Raw-laget er helligt.** Alt gemmes uændret før parsing. Når vi opdager en
   parsefejl om tre måneder, genafspiller vi i stedet for at genhente.
2. **Idempotens.** Hvert trin kan køres igen uden bivirkninger. Genoptagelse efter
   nedbrud er normaltilfældet, ikke undtagelsen.
3. **Provenance på hver værdi.** Se `docs/03-datapunkter.md` §8.
4. **Licens som data, ikke som viden.** Eksportfiltre håndhæver licens og
   reklamebeskyttelse automatisk — det må aldrig afhænge af, at nogen husker det.
5. **Isolér kilder bag interfaces.** DAWA lukker august 2026, BBR REST udfases
   ultimo 2026. Én kilde = ét modul.

**Teknologi:** Python 3.11+, Postgres + PostGIS, `httpx`, `pydantic`, `selectolax`,
`pdfminer.six`. Ingen tunge frameworks — dette er en batchpipeline, ikke en webapp.
Orkestrering: start med `cron` + CLI, flyt til Prefect/Dagster når det gør ondt.

---

## Kritiske risici

| Risiko | Sandsynlighed | Konsekvens | Håndtering |
|---|---|---|---|
| **Ingen betalingsvilje hos køberne** | Middel | Kritisk | Fase 0-gate før væsentlig kodeindsats |
| **Jura: persondata i bestyrelseskontakter** | Høj | Alvorlig | Sælg funktionspostkasser, ikke privatpersoner. Se `docs/05-jura.md` |
| **Reklamebeskyttelse overtrådt** | Middel | Alvorlig | Hårdt eksportfilter + kontraktvilkår videre til køber |
| **EMO-data må ikke videresælges** | Middel | Middel | Afklar i ansøgningen, før fase 4 bygges |
| **LBF-data utilgængelig kommercielt** | Høj | Lav | Almene afdelinger dækkes af BBR alene |
| **Lav hjemmesidedækning (<40 %)** | Middel | Middel | Administratorportaler som primær kanal i stedet |
| **DAWA/BBR-udfasning 2026** | Sikker | Middel | Interface-isolering fra dag ét |
| **Administratorerne bygger det selv** | Middel | Alvorlig | Hastighed; og sælg *til* administratorerne i stedet for mod dem |
| **Websites blokerer crawl** | Lav | Lav | robots.txt, lav hastighed, tydelig user-agent, kontakt-e-mail |

---

## Økonomi (grovt)

**Omkostninger:** Datakilderne er stort set gratis (CVR, BBR, Matriklen, DAWA,
GeoDanmark, DHM = 0 kr.). De reelle poster er søge-API til website-discovery
(~2.000–5.000 kr. for 20.000 opslag), serverdrift (~500 kr./md.) og
udviklingstid. **Fase 1–2 kan gennemføres for under 10.000 kr. i eksterne
omkostninger.** Det er en usædvanligt billig datavirksomhed at starte.

**Indtægtsmodeller, i prioriteret rækkefølge:**
1. **Abonnement på segmentliste** — fx alle andelsforeninger >30 boliger i
   Region Hovedstaden, opdateret månedligt. 1.500–4.000 kr./md.
2. **Signal-leads** — dateret købssignal fra referat, faktureret pr. stk.
   300–1.500 kr., højeste margin
3. **API/berigelse** — kunden sender CVR-nr eller adresse, får bygningsdata retur
4. **Engangsudtræk** — laveste værdi, men nemmeste første salg

**Anbefaling:** start med (4) for at få penge og referencer ind, byg mod (1)+(2).

---

## Hvad der bør gøres i denne uge

1. Send ansøgning til `cvrselvbetjening@erst.dk` (gratis, har leveringstid)
2. Opret Datafordeler-konto (gratis, tager en time)
3. Send ansøgning til `emo-info@ens.dk` og **spørg eksplicit om videresalgsret**
4. Book de første 10 kundeinterviews
5. Kør fase 1 så snart CVR-adgangen er der — prototypen i `src/boligdata/` er klar
