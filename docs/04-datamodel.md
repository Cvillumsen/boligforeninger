# 04 — Datamodel og entitetsopløsning

DDL: [`schema/schema.sql`](../schema/schema.sql)

## Entiteter

```
forening (CVR-nr) ──┬── kontakt          (bestyrelse, funktionspostkasser, administrator)
                    ├── dokument ──── signal
                    └── ejendom (BFE-nr) ──┬── bygning (BBR-uuid) ──┬── bygning_beregnet
                                           │                        └── energimaerke
                                           └── ejendom_beregnet
```

En forening kan eje flere ejendomme; en ejendom kan bære flere bygninger. Store
almene afdelinger har typisk 5–40 bygninger på 1–3 matrikler.

## Nøgler

| Entitet | Nøgle | Stabilitet |
|---|---|---|
| Forening | `cvr_nummer` | Permanent |
| Ejendom | `bfe_nummer` | Permanent (afløste ejendomsnummer/ESR) |
| Bygning | BBR `id_lokalId` (uuid) | Permanent |
| Adresse | DAWA `adgangsadresse_id` (uuid) | Stabil, kan udgå ved sammenlægning |
| Person | CVR `enhedsnummer` | Stabil |

**Brug aldrig adressetekst som join-nøgle.** Den er upræcis og ustabil. Adressen
vaskes til et uuid, som derefter bruges.

## Entitetsopløsning: forening → ejendom

Det er her pipelinen kan gå galt, og hvor kvaliteten afgøres.

```
CVR-adressetekst
   │  (1) DAWA datavask, konfidens ≥ 0,9
   ▼
adgangsadresse_id
   │  (2) DAWA jordstykke-opslag
   ▼
BFE-nummer  ─────(3) Ejerfortegnelsen: ejer_cvr == forening.cvr_nummer ?
   │                    ├─ ja  → bekræftet (høj konfidens)
   │                    └─ nej → kandidat, flag til gennemgang
   ▼
(4) Matriklen: grundareal, geometri
(5) BBR: alle bygninger på BFE
```

**Fælderne:**

1. **CVR-adressen er ofte administrators adresse**, ikke foreningens ejendom.
   Det gælder anslået 20–30 % af foreningerne, og er den vigtigste fejlkilde i
   hele projektet. Detekteres ved at trin (3) fejler: ejeren af ejendommen på
   den adresse er ikke foreningen. **Fald tilbage til at slå op i
   Ejerfortegnelsen på foreningens CVR-nr** og finde ejendommene den vej — det
   er faktisk den mere robuste primærvej.

   > **Anbefaling:** brug adressevask som *sekundær* vej, og
   > Ejerfortegnelsen-opslag på CVR-nr som *primær*. Det vender pipelinen om,
   > men fjerner den største systematiske fejl.

2. **Foreningen ejer flere matrikler.** Aggregér altid; antag aldrig én.
3. **Almene afdelinger deler CVR-nr med organisationen.** Afdelingen er ofte
   ikke selvstændigt CVR-registreret. Ejerfortegnelsen viser organisationen som
   ejer af alle afdelingernes ejendomme. Afdelingsgrænsen må hentes fra LBF eller
   udledes af ejendomsgrupper.
4. **Blandet ejerskab.** Nogle ejendomme har flere ejere (fx andelsforening +
   erhvervsejer). `ejerforhold`-feltet skal tjekkes.

## Provenance

Hver værdi kan spores i `kilde_reference`: kilde, URL, hentetidspunkt, metode
(direkte/afledt/estimeret), usikkerhed og **licens**.

Licensfeltet er ikke dokumentation — det er eksekverbart. Eksportlaget kan afgøre
maskinelt om en værdi må indgå i en leverance, i stedet for at det afhænger af
menneskelig hukommelse.

## Opdateringskadence

| Data | Kadence | Metode |
|---|---|---|
| CVR | Ugentligt | Delta på `sidstOpdateret` |
| BBR / Matriklen | Kvartalsvis | Fuld genindlæsning fra fildownload |
| Ejerfortegnelsen | Kvartalsvis | Med BBR |
| Energimærker | Halvårligt | Delta |
| Hjemmesider | Halvårligt, dog kvartalsvis for foreninger >50 boliger | Gencrawl |
| Beregnede felter | Efter hver kildeopdatering | Genberegning |
| DHM / GeoDanmark | Årligt | Kilden opdateres sjældnere |

**Foreninger uden ændringer i 24 måneder markeres til verifikation** — en
forening der er ophørt uden at blive afmeldt i CVR er et dødt lead, og døde leads
er dét kunderne klager over.
