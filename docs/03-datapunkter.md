# 03 — Datapunkt-katalog

Den komplette liste over hvad vi indsamler. Kolonnen **Dækning** er et estimat af
hvor stor en andel af foreningerne feltet kan udfyldes for.

Køber-koder:
`VP` = vinduespudser · `SR` = snerydning · `AG` = anlægsgartner ·
`TAG` = tag/facade · `MAL` = maler · `KLO` = kloak/TV-inspektion ·
`EL` = el/tekniker · `ALLE` = alle segmenter

Kritikalitet: **P0** = uden dette er produktet ikke sælgbart · **P1** = væsentlig
differentiator · **P2** = nice-to-have.

---

## 1. Forening (`forening`)

| # | Felt | Type | Kilde | Kildefelt | Dækning | Køber | Pri |
|---|---|---|---|---|---|---|---|
| 1.1 | `cvr_nummer` | int PK | CVR | `Vrvirksomhed.cvrNummer` | 100 % | ALLE | P0 |
| 1.2 | `navn` | text | CVR | `virksomhedMetadata.nyesteNavn.navn` | 100 % | ALLE | P0 |
| 1.3 | `binavne` | text[] | CVR | `binavne[]` | 15 % | — | P2 |
| 1.4 | `foreningstype` | enum | Afledt | `andel`/`almen_org`/`almen_afd`/`ejer`/`grundejer` | 100 % | ALLE | P0 |
| 1.5 | `branchekode` | text | CVR | `nyesteHovedbranche.branchekode` | 100 % | — | P0 |
| 1.6 | `virksomhedsform` | text | CVR | `nyesteVirksomhedsform` | 100 % | — | P1 |
| 1.7 | `status` | enum | CVR | `virksomhedsstatus` / `livsforloeb` | 100 % | ALLE | P0 |
| 1.8 | `stiftet_dato` | date | CVR | `livsforloeb[0].periode.gyldigFra` | 100 % | — | P2 |
| 1.9 | `ophoert_dato` | date | CVR | `livsforloeb[-1].periode.gyldigTil` | — | ALLE | P0 |
| 1.10 | `antal_ansatte` | int | CVR | `nyesteKvartalsbeskaeftigelse` | 20 % | ALLE | P2 |
| 1.11 | **`reklamebeskyttet`** | bool | CVR | `reklamebeskyttet` | 100 % | ALLE | **P0** |
| 1.12 | `telefon` | text | CVR | `telefonNummer[].kontaktoplysning` | 25 % | ALLE | P0 |
| 1.13 | `email` | text | CVR | `elektroniskPost[].kontaktoplysning` | 35 % | ALLE | P0 |
| 1.14 | `hjemmeside` | url | CVR + discovery | `hjemmeside[]` | 45 % | ALLE | P0 |
| 1.15 | `adresse_raa` | text | CVR | `nyesteBeliggenhedsadresse` | 100 % | ALLE | P0 |
| 1.16 | `adgangsadresse_id` | uuid | DAWA | datavask af 1.15 | 95 % | ALLE | P0 |
| 1.17 | `kommunekode` / `kommune` | text | DAWA | | 98 % | ALLE | P0 |
| 1.18 | `postnr`, `by` | text | DAWA | | 98 % | ALLE | P0 |
| 1.19 | `geo_lat`, `geo_lon` | float | DAWA | `adgangspunkt.koordinater` | 95 % | ALLE | P0 |
| 1.20 | `antal_boliger` | int | Afledt | COUNT BBR-enheder | 85 % | ALLE | **P0** |
| 1.21 | `administrator_navn` | text | Website / EjendomDanmark | | 40 % | ALLE | **P1** |
| 1.22 | `administrator_cvr` | int | Afledt | navnematch mod CVR | 30 % | ALLE | P1 |
| 1.23 | `abf_medlem` | bool | ABF | | 60 % | — | P2 |
| 1.24 | `regnskab_url` | url | Website / ERST | | 20 % | ALLE | P2 |
| 1.25 | `sidst_verificeret` | timestamp | Intern | | 100 % | ALLE | P0 |

> **1.11 er ikke valgfri.** Reklamebeskyttede foreninger skal ekskluderes fra
> ethvert markedsføringsudtræk. Se `docs/05-jura.md`.

> **1.20 (antal boliger) er den vigtigste segmenteringsvariabel.** En forening med
> 8 boliger er ikke en kunde for et snerydningsfirma; en med 250 er.

---

## 2. Person / kontakt (`kontakt`)

⚠️ Alle felter i dette afsnit er **persondata**. Læs `docs/05-jura.md` før brug.

| # | Felt | Type | Kilde | Dækning | Pri |
|---|---|---|---|---|---|
| 2.1 | `navn` | text | CVR `deltagerRelation[].deltager.navne[]` | 90 % | P0 |
| 2.2 | `rolle` | enum | CVR `organisationer[].medlemsData[].attributter` → `formand`, `bestyrelsesmedlem`, `kasserer`, `direktør` | 90 % | P0 |
| 2.3 | `rolle_fra` / `rolle_til` | date | CVR `periode` | 90 % | P1 |
| 2.4 | `er_aktiv` | bool | Afledt | 90 % | P0 |
| 2.5 | `email` | text | Website-crawl | 30 % | **P0** |
| 2.6 | `telefon` | text | Website-crawl | 20 % | P1 |
| 2.7 | `enhedsnummer` (CVR-deltager-id) | int | CVR | 90 % | P1 |
| 2.8 | `kilde` + `kilde_url` | text | Intern provenance | 100 % | **P0** |
| 2.9 | `beskyttet` | bool | CVR-adressebeskyttelse | 100 % | **P0** |

**Anbefaling:** sælg som udgangspunkt **funktionspostkasser** (`bestyrelsen@…`,
`info@…`, administrators sagsbehandler) frem for navngivne privatpersoner. Det er
juridisk langt renere og i praksis lige så effektivt — formanden skifter hvert år,
funktionspostkassen gør ikke.

---

## 3. Ejendom (`ejendom`) — én forening kan eje flere

| # | Felt | Type | Kilde | Kildefelt | Dækning | Køber | Pri |
|---|---|---|---|---|---|---|---|
| 3.1 | `bfe_nummer` | int PK | Matriklen / EJF | | 90 % | ALLE | P0 |
| 3.2 | `ejer_cvr` / `ejer_navn` | text | Ejerfortegnelsen | | 90 % | ALLE | P0 |
| 3.3 | `ejerforhold` | enum | EJF | | 90 % | — | P1 |
| 3.4 | `matrikelnummer` | text | Matriklen | `Jordstykke.matrikelnummer` | 90 % | — | P2 |
| 3.5 | `ejerlav` | text | Matriklen | `ejerlavnavn` | 90 % | — | P2 |
| 3.6 | **`grundareal_m2`** | int | Matriklen | `Jordstykke.registreretAreal` | 90 % | AG, SR | **P0** |
| 3.7 | `vejareal_m2` | int | Matriklen | `vejareal` | 85 % | SR | P1 |
| 3.8 | `geometri` | geometry | Matriklen | jordstykke-polygon | 90 % | AG, SR | P1 |
| 3.9 | `ejendomsvurdering` | int | Vurderingsstyrelsen | | 70 % | ALLE | P2 |
| 3.10 | `antal_bygninger` | int | Afledt | | 90 % | ALLE | P1 |

---

## 4. Bygning (`bygning`)

| # | Felt | Type | Kilde | Kildefelt | Dækning | Køber | Pri |
|---|---|---|---|---|---|---|---|
| 4.1 | `bygning_id` | uuid PK | BBR | `id_lokalId` | 95 % | — | P0 |
| 4.2 | `anvendelse` | code | BBR | `byg021BygningensAnvendelse` | 95 % | ALLE | P0 |
| 4.3 | `opfoerelsesaar` | int | BBR | `byg026Opførelsesår` | 93 % | TAG, MAL | **P1** |
| 4.4 | `ombygningsaar` | int | BBR | `byg027Om-/tilbygningsår` | 40 % | TAG, MAL | P1 |
| 4.5 | `bebygget_areal_m2` | int | BBR | `byg041BebyggetAreal` | 95 % | TAG | **P0** |
| 4.6 | `samlet_bygningsareal_m2` | int | BBR | `byg038SamletBygningsareal` | 95 % | ALLE | P0 |
| 4.7 | `boligareal_m2` | int | BBR | `byg039BygningensSamledeBoligAreal` | 95 % | ALLE | P0 |
| 4.8 | `erhvervsareal_m2` | int | BBR | `byg040BygningensSamledeErhvervsAreal` | 95 % | ALLE | P2 |
| 4.9 | **`antal_etager`** | int | BBR | `byg054AntalEtager` | 93 % | **VP**, TAG | **P0** |
| 4.10 | `tagdaekningsmateriale` | code | BBR | `byg033Tagdækningsmateriale` | 90 % | TAG | **P0** |
| 4.11 | `ydervaegsmateriale` | code | BBR | `byg032YdervæggensMateriale` | 90 % | MAL, TAG | P1 |
| 4.12 | `antal_boliger_i_bygning` | int | BBR enhed | | 95 % | ALLE | P0 |
| 4.13 | `antal_opgange` | int | Afledt | distinkte adgangsadresser | 90 % | VP, SR | P1 |
| 4.14 | `elevator` | bool | BBR | `byg069Sikringsrumpladser`/enhedsdata | 60 % | VP | P2 |
| 4.15 | `varmeinstallation` | code | BBR | `byg056Varmeinstallation` | 90 % | EL | P2 |
| 4.16 | `koordinat` | point | BBR | `byg404Koordinat` | 95 % | ALLE | P1 |

---

## 5. Afledte salgsdatapunkter (`bygning_beregnet`) ⭐ DIFFERENTIATOREN

Ingen af disse findes i et register. Det er dem der gør datasættet unikt.

| # | Felt | Beregning | Nøjagtighed | Køber | Pri |
|---|---|---|---|---|---|
| 5.1 | **`tagareal_m2_est`** | `bebygget_areal × hældningsfaktor(tagmateriale, etager)` | ±20 % | **TAG** | **P0** |
| 5.2 | `tagareal_m2_praecis` | GeoDanmark-polygon ∩ DHM/Overflade → tagfladesegmentering | ±5 % | TAG | P1 |
| 5.3 | `taghaeldning_grader` | DHM-normalvektor pr. tagflade | ±5° | TAG | P2 |
| 5.4 | **`antal_vinduer_est`** | EMO-XML vinduesarealer ÷ gns. vinduesareal; fallback: `boligareal × 0,15 ÷ 1,8` | ±25 % | **VP** | **P0** |
| 5.5 | **`vinduesareal_m2`** | EMO-XML, sum af vinduesarealer pr. orientering | ±10 % | **VP** | **P0** |
| 5.6 | `facadeareal_m2` | `omkreds(bygningspolygon) × etager × 2,8 m` | ±15 % | MAL, VP | P1 |
| 5.7 | `vinduespudsning_kompleksitet` | Score fra `antal_etager`, `elevator`, `facadeareal` → *stige / lift / stillads / reachpole* | — | **VP** | **P1** |
| 5.8 | **`fortovslaengde_m`** | Længde af GeoDanmark vejmidte-segmenter der grænser op til jordstykket | ±10 % | **SR** | **P0** |
| 5.9 | **`befaestet_areal_m2`** | `grundareal − bebygget_areal − groent_areal` | ±20 % | SR, AG | **P0** |
| 5.10 | **`groent_areal_m2`** | NDVI-klassifikation af ortofoto inden for jordstykket | ±15 % | **AG** | **P0** |
| 5.11 | `antal_traeer_est` | Trækroneregistrering fra DHM/Overflade − DHM/Terræn | ±30 % | AG | P2 |
| 5.12 | `p_pladser_est` | Ortofoto-detektion inden for befæstet areal | ±30 % | SR | P2 |
| 5.13 | `hoejde_m` | DHM/Overflade − DHM/Terræn over bygningspolygon | ±0,5 m | VP, TAG | P1 |

> Hvert beregnet felt gemmes med `metode` og `usikkerhed` — vi må aldrig sælge et
> estimat som var det en måling. Det er både etisk og kommercielt rigtigt:
> "1.240 m² ±20 %, beregnet ud fra BBR-fodaftryk" er troværdigt; et bart tal er det ikke.

---

## 6. Energimærke (`energimaerke`)

| # | Felt | Kilde | Dækning | Køber | Pri |
|---|---|---|---|---|---|
| 6.1 | `energimaerke` (A2020–G) | EMO | 75 % | ALLE | P1 |
| 6.2 | `gyldig_til` | EMO | 75 % | — | P1 |
| 6.3 | `vinduer[]` (areal, orientering, type, U-værdi) | EMO-XML | 70 % | **VP** | **P0** |
| 6.4 | `tag[]` (areal, konstruktion, isolering) | EMO-XML | 70 % | **TAG** | **P0** |
| 6.5 | `ydervaegge[]` (areal, konstruktion) | EMO-XML | 70 % | MAL | P1 |
| 6.6 | **`forbedringsforslag[]`** (tiltag, investering, besparelse) | EMO-XML | 70 % | ALLE | **P1** |
| 6.7 | `varmeforbrug_kwh` | EMO | 70 % | EL | P2 |

> **6.6 er et direkte købssignal.** Hvis energimærket anbefaler
> "udskiftning af vinduer, investering 2,1 mio. kr." er foreningen et varmt lead
> for vinduesfirmaet — og et lunkent for vinduespudseren.

---

## 7. Dokumenter og købssignaler (`dokument`, `signal`)

Fra crawl af foreningens hjemmeside.

| # | Felt | Type | Dækning | Pri |
|---|---|---|---|---|
| 7.1 | `dokumenttype` | enum: `referat`, `vedtaegter`, `husorden`, `aarsrapport`, `vedligeholdelsesplan`, `budget` | 45 % | P0 |
| 7.2 | `titel`, `url`, `dato`, `filtype`, `sha256` | | 45 % | P0 |
| 7.3 | `tekst` (udtrukket) | text | 45 % | P0 |
| 7.4 | `moededato` | date | 40 % | P1 |

**Signaler udtrukket af dokumenttekst** — hver med `sikkerhed`, `citat`, `kilde_url`:

| Signal | Nøgleord (udvalg) | Køber |
|---|---|---|
| `tagrenovering` | tagudskiftning, nyt tag, tagprojekt, undertag | TAG |
| `vinduesprojekt` | vinduesudskiftning, nye vinduer, forsatsruder | VP |
| `facade_maling` | facaderenovering, opmaling, pudsning | MAL |
| `gaardprojekt` | gårdlaug, gårdrenovering, byfornyelse, beplantning | AG |
| `udbud_serviceaftale` | indhente tilbud, opsige aftale, ny leverandør, udbud | ALLE |
| `snerydning_klage` | snerydning, glatførebekæmpelse, saltning | **SR** |
| `graesslaaning` | græsslåning, hækklipning, vedligehold af udearealer | **AG** |
| `vandskade_kloak` | kloak, rotter, vandskade, TV-inspektion | KLO |
| `oekonomi_sund` | henlæggelser, opsparing, gældfri | ALLE |
| `administratorskifte` | ny administrator, opsagt administrationsaftale | ALLE |

> Signaler med dato er langt mere værd end statiske data. "Generalforsamling
> 14. marts besluttede at indhente tilbud på snerydning" er et lead man kan tage
> 5.000 kr. for. Et CVR-nummer er 2 kr. værd.

---

## 8. Provenance (`kilde_reference`) — på hver eneste værdi

| Felt | Beskrivelse |
|---|---|
| `entitet`, `entitet_id`, `felt` | Hvad værdien hører til |
| `kilde` | `cvr`, `bbr`, `matrikel`, `ejf`, `dawa`, `emo`, `dhm`, `website` |
| `kilde_url` | Præcis URL/endpoint |
| `hentet_tidspunkt` | Timestamp |
| `gyldig_fra` / `gyldig_til` | Kildens egen gyldighedsperiode |
| `metode` | `direkte`, `afledt`, `estimeret`, `manuelt` |
| `usikkerhed` | For estimater |
| `licens` | Kildens licens — afgør om værdien må videresælges |

Provenance er ikke bureaukrati. Det er **produktet**: når en køber spørger
"hvor ved I det fra?", er svaret forskellen på en datavirksomhed og en liste.
Og `licens`-feltet er dét der gør det muligt at generere et lovligt eksportudtræk
automatisk i stedet for at vurdere det i hånden hver gang.

---

## 9. Prioriteret minimumsprodukt (MVP)

Sælgbart datasæt med kun **P0-felter fra fase 1–5** (ingen crawl, ingen EMO, ingen DHM):

```
cvr_nummer, navn, foreningstype, status, reklamebeskyttet,
adresse, postnr, by, kommune, lat, lon,
email, telefon, hjemmeside,
antal_boliger, antal_bygninger,
grundareal_m2, bebygget_areal_m2, boligareal_m2,
antal_etager, opfoerelsesaar, tagdaekningsmateriale,
tagareal_m2_est, befaestet_areal_m2
```

≈ 20.000 rækker · 25 kolonner · kan leveres 2–3 uger efter CVR-adgang er på plads.
