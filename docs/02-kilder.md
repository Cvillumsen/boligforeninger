# 02 — Kildekatalog

Hver kilde vurderes på: **dækning** (hvor stor del af universet), **kvalitet**,
**adgangsform**, **pris**, **licens/genbrugsret** og **egnethed til videresalg**.

Legend for videresalgsret:
- 🟢 = fri kommerciel videreanvendelse (typisk CC BY 4.0 / Basic Data-vilkår)
- 🟡 = tilladt, men med betingelser (kildeangivelse, ingen videresalg af rådata, aftale kræves)
- 🔴 = må ikke videresælges / kræver særskilt licens

---

## A. Sådan finder vi universet af foreninger

### A1. CVR — System-til-system adgang (Erhvervsstyrelsen) ⭐ PRIMÆRKILDE

Den eneste kilde der giver et **komplet** register. Alle andelsboligforeninger er
lovpligtigt CVR-registrerede, og almene boligorganisationer + deres afdelinger er det også.

| | |
|---|---|
| Adgang | Skriv til `cvrselvbetjening@erst.dk`. Gratis. Ingen manuel sagsbehandling. Kræver underskrevet erklæring om overholdelse af reklamebeskyttelse. |
| Teknik | Elasticsearch over HTTPS + Basic Auth. `distribution.virk.dk/cvr-permanent/virksomhed/_search`, samt `.../deltager/_search` og `.../produktionsenhed/_search`. Scroll API til fuldudtræk. |
| Opdatering | Nær-realtid |
| Indhold | CVR-nr, navn, adresse, branchekode, virksomhedsform, start/ophør, status, telefon, e-mail, hjemmeside, **deltagerrelationer (bestyrelse, formand, direktion)**, fuld historik |
| Videresalg | 🟡 Åbne offentlige data — men **reklamebeskyttelse skal respekteres** (kontraktligt vilkår) |

**Afgrænsning af universet — branchekoder (DB07):**

| Kode | Betegnelse | Est. antal aktive | Segment |
|---|---|---|---|
| `682020` | Private andelsboligforeninger | ~8.000 | **Kernemålgruppe** |
| `682010` | Almennyttige boligselskaber | ~600 organisationer / ~7.000 afdelinger | **Kernemålgruppe** |
| `682030` | Anden udlejning af boliger | ~15.000 | Delvis (ejerforeninger, private udlejere) |
| `681000` | Køb og salg af egen fast ejendom | ~20.000 | Støj — kun via navnefilter |

**Branchekode alene er ikke nok.** Erfaringsmæssigt er 10–20 % af foreningerne
fejlkodede (typisk under `682030` eller `681000`). Kombinér derfor:

1. **Branchekodefilter** (primært signal)
2. **Navnemønster** (sekundært): regex på `andelsboligforening`, `a/b `, `ab `,
   `boligforening`, `boligselskab`, `ejerforening`, `e/f `, `grundejerforening`,
   `andelsforening`. Se `src/boligdata/sources/cvr.py::NAVNE_MOENSTRE`.
3. **Virksomhedsform** (tertiært): foreninger, A.M.B.A./F.M.B.A. Kodelisten skal
   hentes fra CVR's egen stamdata-kodeliste ved kørsel — hardcode ikke koderne,
   de er ikke stabilt dokumenteret offentligt.
4. **Negativ-filter**: udelukk administrationsselskaber, ejendomsmæglere og
   developere der matcher navnemønstre (ApS/A/S-endelser + branchekode).

Forventet resultat: **~15.000–20.000 relevante foreninger** hvoraf ~8.000 er
andelsboligforeninger og ~7.000 er almene afdelinger.

### A2. Apollo.io — ❌ ikke egnet til at finde universet

Apollo indekserer virksomheder med web-/LinkedIn-fodaftryk og ansatte. En typisk
dansk andelsboligforening har **0 ansatte, ingen LinkedIn-side og ofte ingen
hjemmeside** — den findes udelukkende i CVR. Forventet dækning i Apollo:
lav encifret procent, og det man finder vil være administrationsselskaberne, ikke
foreningerne.

> **Skal valideres**: kør én testsøgning i Apollo på
> `organization_locations: ["Denmark"]` + `q_organization_name: "andelsboligforening"`
> og sammenlign med CVR-tallet. Vurderingen ovenfor er en velbegrundet antagelse,
> ikke et målt tal.

**Apollo er derimod relevant på købersiden**: til at finde og kontakte de
vinduespudser-, snerydnings- og anlægsgartnerfirmaer vi skal *sælge* data til.
Det er den rigtige brug af det abonnement.

### A3. Kommercielle CVR-API'er (cvrapi.dk, cvr.dev, SelskabsInfo)

Nemme at komme i gang med, men uegnede til fuldudtræk (per-opslag-prissætning,
rate limits) og de tilføjer ikke data ud over CVR. **Brug til: hurtig prototype
og løbende delta-opslag. Brug ikke til: initial indlæsning af 20.000 foreninger.**

### A4. Landsbyggefonden — Det Almene Datavarehus

Dækker de almene boligorganisationer og afdelinger med data der ikke findes andre
steder: huslejeniveau, vedligeholdelsesplaner (!), energidata, bygningsdata,
renoveringsstøtte.

| | |
|---|---|
| Adgang | `almendatavarehus.lbf.dk`. CSV-abonnement + API. |
| Begrænsning | Adgang er beregnet på **boligorganisationer, kommuner og deres rådgivere** — ikke frit tilgængelig for en kommerciel dataforhandler. |
| Videresalg | 🔴 Antag nej indtil andet er afklaret |

**Handling:** ring til LBF og afklar om en kommerciel aktør kan få adgang, og på
hvilke vilkår. Vedligeholdelsesplaner er guld værd for køberne — det er det
datapunkt der fortæller *hvornår* en afdeling skal have malet, tag skiftet osv.

### A5. Brancheorganisationer (medlemslister)

| Kilde | Indhold | Note |
|---|---|---|
| ABF (`abf-rep.dk`) | ~5.450 medlemsforeninger | Medlemsliste ikke offentligt udstillet; ~68 % dækning af andelsuniverset |
| BL — Danmarks Almene Boliger | ~500 boligorganisationer | Medlemsoversigt offentlig |
| EjendomDanmark | Administratorliste | **Vigtig** — kobler forening → administrator |

Brug som **kryds-validering og berigelse**, ikke som primærkilde.

---

## B. Bygning, grund og ejerskab

### B1. Datafordeleren — BBR (Bygnings- og Boligregistret) ⭐

| | |
|---|---|
| Adgang | Opret bruger + IT-system + tjenestebruger på `datafordeler.dk/administration`. Gratis. |
| Teknik | REST (`services.datafordeler.dk/BBR/BBRPublic/1/rest/...`), GraphQL, eller **fildownload af hele registret** |
| Tjenester | `bygning`, `enhed`, `grund`, `ejendomsrelation`, `tekniskanlaeg`, `bbrsag` |
| Videresalg | 🟢 CC BY 4.0 (Grunddata) |
| ⚠️ | REST-tjenesten **udfases ultimo 2026**. Byg mod fildownload + GraphQL, ikke mod den gamle REST. |

**Til 20.000 foreninger med hver flere bygninger: brug fildownload af det fulde
register og join lokalt.** Per-opslag mod REST er både langsomt og skrøbeligt.

### B2. Datafordeleren — Matriklen (MAT2)

Leverer **grundareal** (det BBR ikke gør): `Jordstykke.registreretAreal`,
vejareal, matrikelnummer, ejerlav, geometri. Nøgle: BFE-nummer.

`services.datafordeler.dk/MATRIKLEN2/Matrikel/2.0.0/REST/BestemtFastEjendom?BFEnr=...`

Videresalg: 🟢

### B3. Datafordeleren — Ejerfortegnelsen (EJF) ⭐

**Autoritativt svar på "hvem ejer bygningen".** Indeholder de faktiske ejere
(personer og virksomheder) pr. BFE-nummer, samt administrator-/kontaktadresse.

For en andelsboligforening vil ejeren typisk *være* foreningen selv (CVR-nr) —
og det er netop krydsvalideringen der bekræfter, at forening ↔ ejendom er koblet
rigtigt. For almene afdelinger er ejeren boligorganisationen.

Videresalg: 🟢 for virksomhedsejere. 🔴/🟡 for **fysiske personer** — persondata,
se `docs/05-jura.md`.

### B4. DAWA / Danmarks Adresseregister

Adressevask og geokodning: CVR-adressetekst → `adgangsadresse_id` → `jordstykke`
→ `BFE-nummer`. Det er **limen** i hele pipelinen.

| | |
|---|---|
| Adgang | `api.dataforsyningen.dk` — fri, ingen nøgle, ingen hård rate limit |
| ⚠️ | DAWA lukker **17. august 2026** og migreres til Datafordeleren/Dataforsyningen. Isolér DAWA bag et interface (`src/boligdata/sources/dawa.py`) så udskiftning er ét modul. |
| Videresalg | 🟢 |

### B5. OIS.dk — Den Offentlige Informationsserver

Samler BBR + ESR + ejendomsvurdering. Kan give bulkudtræk, men er i praksis
overflødiggjort af Datafordeleren for vores formål, og prisen for fuldt udtræk er
ikke offentligt oplyst. **Lav prioritet — brug Datafordeleren.**

### B6. Vurderingsstyrelsen / ejendomsvurdering

Offentlig ejendomsvurdering pr. BFE. Nyttigt som proxy for foreningens
betalingsevne (segmentering: hvilke foreninger har budget?).

### B7. Tinglysning (tinglysning.dk)

Adkomst, hæftelser, servitutter. Ejerfortegnelsen dækker vores behov billigere.
**Kun relevant hvis vi senere vil se på gæld/refinansiering.** Adgang kræver
aftale og er betalt pr. opslag.

---

## C. De datapunkter køberne faktisk betaler for

Her ligger den reelle værdi. Registrene giver ikke "tagareal" og "antal vinduer"
direkte — de skal **udledes**.

### C1. Energimærkning (EMO) — Energistyrelsen ⭐ UNDERVURDERET KILDE

Bag hver energimærke-PDF ligger en XML med **tusindvis** af felter om
klimaskærmen: **vinduesarealer og -typer pr. facade/orientering**, tagkonstruktion
og -areal, ydervægsarealer, isoleringstykkelser, varmeanlæg.

Det er præcis dét vinduespudseren og tagfirmaet skal bruge — og det findes
allerede, gratis, for stort set alle etageejendomme (energimærkning er lovpligtig
ved salg og for større bygninger, og gyldig i 10 år).

| | |
|---|---|
| Adgang | EMOData-servicen. Ansøg via `emo-info@ens.dk` med navn, e-mail, telefon. Rettet mod erhverv og forskning. |
| Volumen | ~700.000 energimærker, ~70.000 nye/år |
| Videresalg | 🟡 Afklar vilkår i ansøgningen — dette er den vigtigste licensafklaring i projektet |

### C2. GeoDanmark + Danmarks Højdemodel (DHM) — beregnet tagareal ⭐

BBR's `byg041BebyggetAreal` er bygningens fodaftryk, ikke tagarealet. For et
sadeltag er det reelle tagareal 15–40 % større.

**Præcis metode:** GeoDanmark bygningspolygon ∩ DHM/Overflade (0,4 m LiDAR-grid)
→ segmentér tagflader → beregn hældning og areal pr. flade. Samme metode som
solcelle-potentialeberegninger bruger.

**Billig metode (start her):** `tagareal ≈ byg041BebyggetAreal × hældningsfaktor`,
hvor faktoren slås op på `byg033Tagdækningsmateriale` + `byg054AntalEtager`
(fladt tag ≈ 1,0; sadeltag ≈ 1,15–1,30).

| | |
|---|---|
| Adgang | Dataforsyningen — download + WCS/WMS. Gratis. |
| Videresalg | 🟢 |

### C3. Afledte arealer — snerydning og anlægsgartner

| Datapunkt | Beregning |
|---|---|
| Befæstet areal (P-plads, gårdareal) | Matrikelareal − bebygget areal − grønt areal, evt. via ortofoto-klassifikation |
| Grønt areal | NDVI fra Dataforsyningens ortofoto, eller GeoDanmark arealtyper |
| **Fortovslængde** (snerydningspligt) | Længde af GeoDanmark vejmidte-segmenter der grænser op til jordstykkets polygon — det er præcis dét meterantal, snerydningsfirmaet prissætter |
| Antal opgange / indgangsdøre | BBR `enhed` grupperet pr. adgangsadresse |
| Etager (→ lift/stillads ved vinduespudsning) | BBR `byg054AntalEtager` |

Disse er projektets reelle differentiator. Alle konkurrenter sælger CVR-lister;
ingen sælger "1.240 m² tagflade, 340 løbende meter fortov, 186 vinduer".

---

## D. Foreningens egen hjemmeside — referater og kontakter

Ikke et register, men en scraping-opgave. Værdien:

- **Bestyrelsens navne, roller, e-mail og telefon** (mere aktuelt end CVR)
- **Administrator** (hvem der faktisk træffer indkøbsbeslutningen)
- **Generalforsamlingsreferater** → *købssignaler*: "tagrenovering",
  "vinduesudskiftning", "tilbud på snerydning indhentes", "gårdlaug", "vandskade"
- Vedtægter, husorden, vedligeholdelsesplan, årsrapport

**Sådan findes hjemmesiden:**
1. CVR-feltet `hjemmeside` (findes for anslået 20–30 %)
2. Deterministisk domænegæt: `ab<navn>.dk`, `<navn>.dk`, `abf<navn>.dk` + DNS-tjek
3. Søgemaskine-opslag på `"<navn>" <postnr>` (kræver betalt søge-API — Brave/Bing)
4. Kendte platforme: `probo.dk`, `voresforening.dk`, `ebas.dk`,
   `andelsportal.dk`, `min-forening.dk`. Mange foreninger ligger på samme
   CMS — én parser dækker hundredvis af foreninger.
5. Administratorernes portaler (DEAS, Newsec Datea, Boligexperten, CEJ,
   Cobblestone) — >1.000 foreninger pr. stor administrator

**Forventet dækning: 40–55 % med hjemmeside.** Resten må dækkes via CVR + BBR alene.

Se `docs/05-jura.md` for robots.txt, hastighedsbegrænsning og persondata i referater.

---

## E. Prioriteret rækkefølge

| Fase | Kilde | Indsats | Værdi |
|---|---|---|---|
| 1 | CVR system-til-system | Lav | ⭐⭐⭐ Hele universet |
| 2 | DAWA adressevask → BFE | Lav | ⭐⭐⭐ Nøglen til alt bygningsdata |
| 3 | BBR fildownload | Middel | ⭐⭐⭐ Bygningsdata |
| 4 | Matriklen | Lav | ⭐⭐ Grundareal |
| 5 | Ejerfortegnelsen | Lav | ⭐⭐ Ejerbekræftelse |
| 6 | Website discovery + crawl | **Høj** | ⭐⭐⭐ Kontakter + købssignaler |
| 7 | EMO energimærkedata | Middel | ⭐⭐⭐ Vinduer, tag, facade |
| 8 | GeoDanmark + DHM | Høj | ⭐⭐ Præcise arealer |
| 9 | LBF Datavarehus | Middel (juridisk) | ⭐⭐ Vedligeholdelsesplaner |

**Fase 1–5 kan være i drift på 2–3 uger og giver allerede et sælgbart produkt.**
