# 05 — Jura: GDPR, markedsføring og licenser

> Dette er en teknisk arbejdsnote, ikke juridisk rådgivning. Forretningsmodellen
> — indsamling og **videresalg** af data om foreninger og deres bestyrelser — er
> netop den type behandling, hvor Datatilsynet har givet bøder til andre. Få en
> advokat med databeskyttelseserfaring til at gennemgå modellen, **før** første
> salg. Det koster en dagsløn og fjerner den største enkeltrisiko i projektet.

Fire regelsæt gælder samtidigt. Overholdelse af det ene fritager ikke for de andre.

---

## 1. Reklamebeskyttelse i CVR — kontraktligt vilkår

Adgang til CVR system-til-system kræver en **underskrevet erklæring** om, at
reklamebeskyttelse respekteres. Det er ikke en anbefaling; det er en betingelse
for fortsat adgang.

**Implementering:**
- `forening.reklamebeskyttet` hentes ved hver eneste CVR-opdatering
- Eksportlaget filtrerer **hårdt** — reklamebeskyttede rækker forlader aldrig systemet
  i et markedsføringsudtræk (`src/boligdata/export.py`)
- Køberkontrakten viderefører forpligtelsen
- Markeringen kan ændre sig: en forening kan slå beskyttelse til i morgen.
  **Genkontrollér ved hver leverance, ikke kun ved indsamling.**

---

## 2. Markedsføringsloven § 10 — også B2B

Forbuddet mod uanmodet elektronisk markedsføring gælder **uanset om modtageren er
forbruger, virksomhed, forening eller myndighed**. Der er ingen B2B-undtagelse i
dansk ret — det er en udbredt misforståelse.

**Konsekvens for forretningsmodellen:**

Vi sælger data. Køberen sender e-mails. Uden forudgående samtykke er den e-mail
ulovlig — og køberen får bøden, ikke os. Det er stadig vores problem: et produkt
der ikke kan bruges lovligt, kan ikke sælges to gange.

**Det der er lovligt:**

| Kanal | Lovligt uden samtykke? |
|---|---|
| E-mail / SMS til forening | ❌ Nej — § 10, stk. 1 |
| Telefonopkald til forening (juridisk person) | ✅ Ja — § 10, stk. 3 undtager erhvervsdrivende ved telefonisk henvendelse |
| Fysisk post til foreningen | ✅ Ja (Robinsonlisten gælder fysiske personer) |
| Personligt fremmøde | ✅ Ja |
| Målrettet annoncering | ✅ Ja |

**Anbefaling til produktpositionering:** sælg det som **markeds- og
segmenteringsdata til telefonisk og postal opsøgning**, ikke som e-maillister.
Det er både lovligt og faktisk mere effektivt i dette segment — en foreningsformand
læser ikke kold e-mail, men tager telefonen.

Overvej at bygge en samtykkekanal: en gratis portal for foreninger ("se dine
bygningsdata"), hvor de kan opt-in til tilbud. Det er langsomt, men det gør
e-mailkanalen lovlig og datasættet dobbelt så værdifuldt.

---

## 3. GDPR — bestyrelsesmedlemmer er fysiske personer

En forening er en juridisk person; **formanden er ikke**. Navn, rolle, e-mail og
telefon på et bestyrelsesmedlem er personoplysninger, også når de stammer fra CVR
eller fra foreningens egen hjemmeside.

### 3.1 Behandlingsgrundlag

Realistisk grundlag er **legitim interesse** (art. 6, stk. 1, litra f). Det kræver
en dokumenteret interesseafvejning. Argumenterne for og imod:

| For | Imod |
|---|---|
| Data er offentliggjort af den registrerede selv/CVR | Formålet — videresalg — er ikke det, personen offentliggjorde dem til |
| Erhvervsmæssig rolle, ikke privatsfære | Bestyrelsesposten er ubetalt frivilligt arbejde, tættere på privat end erhverv |
| Begrænset indgriben (én kontakt) | Videresalg til ubestemt kreds af købere øger indgriben markant |

**Nøgtern vurdering: afvejningen er svær at vinde for navngivne privatpersoner
solgt videre til tredjemand.** Den er væsentligt nemmere for funktionspostkasser
(`bestyrelsen@ab-solgaarden.dk`), som ikke identificerer en fysisk person.

**Derfor det arkitektoniske valg:** `kontakt.type` skelner mellem
`funktionspostkasse` og `person`, og standardeksporten indeholder **kun**
funktionspostkasser. Personkontakter kræver eksplicit flag og selvstændig
juridisk vurdering pr. anvendelse.

### 3.2 Oplysningspligt (art. 14)

Når personoplysninger indsamles fra andre end den registrerede, **skal** vi
oplyse den registrerede — senest inden for en måned, eller ved første
videregivelse. Dette er den mest oversete pligt i leaddatabranchen.

Praktisk: en offentlig privatlivspolitik på eget domæne + en oplysnings-e-mail
til foreningens officielle adresse ved optagelse. Undtagelsen for
"uforholdsmæssigt stor indsats" (art. 14, stk. 5, litra b) kan ikke påberåbes,
når vi netop har kontaktoplysningerne.

### 3.3 Øvrige pligter

- **Fortegnelse** over behandlingsaktiviteter (art. 30) — obligatorisk
- **Indsigt, sletning, indsigelse** (art. 15–21) — mekanisme og postkasse skal findes.
  Indsigelse mod direkte markedsføring er ubetinget (art. 21, stk. 2): **skal** efterkommes
- **Sletning ved rolleophør** — når et bestyrelsesmedlem udtræder, slettes
  personkontakten. Pipelinen skal håndhæve dette automatisk (`kontakt.er_aktiv = false` → slet efter karensperiode)
- **Databehandleraftaler** med købere hvor relevant
- **Konsekvensanalyse (DPIA)** — bør overvejes: systematisk og omfattende
  indsamling om et stort antal personer til videresalg

### 3.4 Referater er et minefelt

Generalforsamlingsreferater indeholder ofte navne på beboere, restanceoplysninger,
nabostridigheder, sygdom og andre **potentielt følsomme** oplysninger om personer
der ikke er bestyrelsesmedlemmer.

**Regel:** fra referater udtrækkes **kun** (a) bestyrelsessammensætning og
(b) aggregerede købssignaler. Referatets fuldtekst gemmes i raw-laget med
adgangsbegrænsning og **eksporteres aldrig**. Signal-udtræk må gerne citere en
sætning om "tilbud på tagrenovering", men aldrig en sætning der nævner en beboer.

Se `src/boligdata/extract/redact.py`.

---

## 4. Licenser på kilderne

| Kilde | Licens | Videresalg af rådata | Videresalg af afledt data |
|---|---|---|---|
| CVR | Åbne offentlige data | ✅ (minus reklamebeskyttede) | ✅ |
| BBR (Datafordeler) | CC BY 4.0 | ✅ med kildeangivelse | ✅ |
| Matriklen | CC BY 4.0 | ✅ med kildeangivelse | ✅ |
| DAWA / DAR | CC BY 4.0 | ✅ | ✅ |
| GeoDanmark / DHM | CC BY 4.0 | ✅ med kildeangivelse | ✅ |
| Ejerfortegnelsen | Grunddata | ✅ for CVR-ejere · ⚠️ personejere = persondata | ✅ |
| **EMO** | **Uafklaret** | ❓ | ❓ |
| **LBF Datavarehus** | **Antag nej** | ❌ | ❓ |
| Foreningers hjemmesider | Ophavsret hos foreningen | ❌ (fuldtekst) | ✅ (fakta og afledte signaler) |

**Kildeangivelse** ved CC BY 4.0 er en betingelse, ikke en høflighed. Enhver
leverance skal bære en kildeliste. Implementeret i `src/boligdata/export.py`.

**To afklaringer skal på plads før fase 4:**
1. EMO — spørg eksplicit om kommerciel videreanvendelse i ansøgningen til `emo-info@ens.dk`
2. LBF — afklar om en kommerciel aktør overhovedet kan få adgang

---

## 5. Crawling af foreningernes hjemmesider

Fakta må gerne udtrækkes; **fuldtekst må ikke videresælges** (ophavsret).

Tekniske regler, håndhævet i `src/boligdata/web/crawl.py`:

- `robots.txt` respekteres — altid, også når den er restriktiv
- Maks. **1 request pr. 2 sekunder pr. domæne**, maks. 3 samtidige domæner
- Identificerbar user-agent med kontakt-URL:
  `boligdata-bot/0.1 (+https://<domæne>/bot)`
- `Retry-After` og 429/503 respekteres med eksponentiel backoff
- Ingen omgåelse af login, betalingsmure, CAPTCHA eller adgangsbegrænsning
- Opt-out-side hvor en forening kan bede om at blive fjernet — og det virker
- Crawlbudget pr. domæne: maks. 200 sider

Foreninger er ikke virksomheder med driftsteams. En aggressiv crawler kan reelt
lægge en frivilligdrevet side ned. Vær langsom.

---

## 6. Databasen (Supabase)

Sikkerhedsmodellen er implementeret i `schema/schema.sql` og verificeret mod
Postgres 16:

1. **Alt ligger i skemaet `boligdata`**, som ikke er eksponeret via Supabases
   Data API. `USAGE` er eksplicit tilbagekaldt fra `anon` og `authenticated`.
   Uden adgang til skemaet kan klientrollerne ikke nå nogen tabel — det er den
   primære spærring, og den er testet: `anon` får `permission denied for
   schema boligdata` på både `kontakt`, `forening` og eksportviewet.
2. **RLS er slået til på alle 13 tabeller uden permissive policies** som
   forsvar i dybden. Bliver skemaet ved en fejl eksponeret, ser klientrollerne
   nul rækker. `FORCE ROW LEVEL SECURITY` bruges bevidst ikke — ejerrollen
   skal kunne skrive.
3. **Et view forbigår RLS som standard.** Skal eksportviewet en dag eksponeres
   til en browser, skal det oprettes med `security_invoker = true`, ellers
   læser det gennem RLS på de underliggende tabeller. Fremgangsmåden ligger
   udkommenteret nederst i `schema/schema.sql`.

**Vælg EU-region** (`eu-central-1`) ved oprettelse af projektet, ikke den
generelle "Europe"-gruppe, og **underskriv Supabases DPA** — en
databehandleraftale er et krav efter art. 28, når en tredjepart behandler
persondata på dine vegne.

Bemærk at Supabase er amerikansk inkorporeret. Data i Frankfurt kan stadig
rammes af en amerikansk retskendelse under CLOUD Act. Det er formentlig
acceptabelt for dette projekt, men bør være et bevidst valg.

## 7. Tjekliste før første salg

- [ ] Advokatgennemgang af forretningsmodellen
- [ ] Fortegnelse over behandlingsaktiviteter (art. 30)
- [ ] Interesseafvejning dokumenteret skriftligt
- [ ] DPIA vurderet (og gennemført hvis nødvendig)
- [ ] Privatlivspolitik offentliggjort
- [ ] Proces for indsigt/sletning/indsigelse — med bemandet postkasse
- [ ] Oplysningspligt efter art. 14 implementeret
- [ ] Eksportfilter for reklamebeskyttelse testet
- [ ] Kildeangivelse (CC BY) med i alle leverancer
- [ ] Standardkontrakt til købere med videreførte forpligtelser
- [ ] EMO- og LBF-licenser afklaret skriftligt
- [ ] Opt-out-mekanisme for foreninger live
- [ ] Supabase-projekt i EU-region, DPA underskrevet
- [ ] Verificér efter deployment at `anon` ikke kan nå skemaet `boligdata`
