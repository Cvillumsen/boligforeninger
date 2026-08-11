-- Boligforeninger — datamodel
-- Postgres 15+. Kan køres direkte i Supabases SQL Editor, med psql,
-- eller via: boligdata init-db
--
-- SIKKERHEDSMODEL (se docs/05-jura.md):
-- Alt ligger i skemaet `boligdata`, som IKKE er eksponeret via Supabases
-- Data API. `anon` og `authenticated` har ingen adgang overhovedet. Pipelinen
-- forbinder som ejer/service role og forbigår derfor RLS.
-- RLS er slået til på alle tabeller uden permissive policies som ekstra
-- forsvarslag: skulle skemaet ved en fejl blive eksponeret, lækker der
-- stadig ingenting. Se afsnittet "adgangskontrol" nederst i filen.

-- ------------------------------------------------------------------ udvidelser
-- PostGIS til jordstykke-geometri og arealberegninger (fortovslængde, grønt
-- areal). pg_trgm til fuzzy navnesøgning på foreningsnavne.
-- Supabase installerer udvidelser i skemaet `extensions`; ved en almindelig
-- Postgres havner de typisk i `public`. Begge dækkes af search_path nedenfor.

CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA extensions;
CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA extensions;

CREATE SCHEMA IF NOT EXISTS boligdata;
SET search_path TO boligdata, extensions, public;

-- ---------------------------------------------------------------- opslagstyper

DO $$ BEGIN
    CREATE TYPE foreningstype AS ENUM (
    'andelsboligforening',
    'almen_boligorganisation',
    'almen_afdeling',
    'ejerforening',
    'grundejerforening',
    'ukendt'
);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE kontakttype AS ENUM (
    'funktionspostkasse',  -- bestyrelsen@..., info@...  -> ikke persondata
    'person',              -- navngiven fysisk person    -> persondata, se docs/05-jura.md
    'administrator'
);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE metode AS ENUM ('direkte', 'afledt', 'estimeret', 'manuelt');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE dokumenttype AS ENUM (
    'referat', 'vedtaegter', 'husorden', 'aarsrapport',
    'budget', 'vedligeholdelsesplan', 'nyhedsbrev', 'andet'
);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

-- ------------------------------------------------------------------- forening

CREATE TABLE IF NOT EXISTS forening (
    cvr_nummer          integer PRIMARY KEY,
    navn                text NOT NULL,
    binavne             text[],
    type                foreningstype NOT NULL DEFAULT 'ukendt',
    branchekode         text,
    branchetekst        text,
    virksomhedsform     text,
    status              text,
    aktiv               boolean NOT NULL DEFAULT true,
    stiftet_dato        date,
    ophoert_dato        date,
    antal_ansatte       integer,

    -- Kontraktligt vilkår for CVR-adgang. Filtreres hårdt i eksport.
    reklamebeskyttet    boolean NOT NULL DEFAULT false,

    telefon             text,
    email               text,
    hjemmeside          text,

    adresse_raa         text,
    adgangsadresse_id   uuid,
    vejnavn             text,
    husnr               text,
    postnr              text,
    postby              text,
    kommunekode         text,
    kommune             text,
    geo_lat             double precision,
    geo_lon             double precision,

    -- Afledte felter (opdateres af beregningstrinnet)
    antal_boliger       integer,
    antal_bygninger     integer,
    antal_ejendomme     integer,

    administrator_navn  text,
    administrator_cvr   integer,
    abf_medlem          boolean,

    foerst_set          timestamptz NOT NULL DEFAULT now(),
    sidst_verificeret   timestamptz NOT NULL DEFAULT now(),
    cvr_opdateret       timestamptz
);

CREATE INDEX IF NOT EXISTS forening_type_idx        ON forening (type) WHERE aktiv;
CREATE INDEX IF NOT EXISTS forening_kommune_idx     ON forening (kommunekode);
CREATE INDEX IF NOT EXISTS forening_postnr_idx      ON forening (postnr);
CREATE INDEX IF NOT EXISTS forening_boliger_idx     ON forening (antal_boliger DESC NULLS LAST);
CREATE INDEX IF NOT EXISTS forening_navn_trgm_idx   ON forening USING gin (navn gin_trgm_ops);

-- -------------------------------------------------------------------- kontakt

CREATE TABLE IF NOT EXISTS kontakt (
    id                  bigserial PRIMARY KEY,
    cvr_nummer          integer NOT NULL REFERENCES forening ON DELETE CASCADE,
    type                kontakttype NOT NULL,

    navn                text,          -- NULL for funktionspostkasser
    rolle               text,          -- formand, kasserer, bestyrelsesmedlem, ...
    email               text,
    telefon             text,

    cvr_deltager_id     bigint,        -- CVR enhedsnummer, til stabil identitet
    rolle_fra           date,
    rolle_til           date,
    er_aktiv            boolean NOT NULL DEFAULT true,

    -- GDPR-styring
    beskyttet           boolean NOT NULL DEFAULT false,  -- adressebeskyttelse i CVR
    maa_eksporteres     boolean NOT NULL DEFAULT false,  -- default: nej for type='person'
    slettes_efter       date,                            -- karensperiode ved rolleophør

    kilde               text NOT NULL,
    kilde_url           text,
    hentet              timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS kontakt_forening_idx ON kontakt (cvr_nummer) WHERE er_aktiv;
CREATE INDEX IF NOT EXISTS kontakt_eksport_idx  ON kontakt (cvr_nummer) WHERE maa_eksporteres AND er_aktiv;
CREATE UNIQUE INDEX IF NOT EXISTS kontakt_unik_idx
    ON kontakt (cvr_nummer, type, coalesce(email, ''), coalesce(navn, ''), coalesce(rolle, ''));

COMMENT ON COLUMN kontakt.maa_eksporteres IS
    'Sættes kun til true for funktionspostkasser, eller for personer efter '
    'selvstændig juridisk vurdering. Se docs/05-jura.md §3.';

-- ------------------------------------------------------------------- ejendom

CREATE TABLE IF NOT EXISTS ejendom (
    bfe_nummer          bigint PRIMARY KEY,
    cvr_nummer          integer REFERENCES forening ON DELETE SET NULL,

    ejer_navn           text,
    ejer_cvr            integer,
    ejer_er_person      boolean,       -- persondata hvis true
    ejerforhold         text,

    matrikelnummer      text,
    ejerlav_kode        text,
    ejerlav_navn        text,

    grundareal_m2       integer,
    vejareal_m2         integer,
    ejendomsvurdering   bigint,
    vurderingsaar       integer,

    kommunekode         text,
    geometri            extensions.geometry(MultiPolygon, 25832),  -- ETRS89 / UTM32N

    hentet              timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ejendom_forening_idx ON ejendom (cvr_nummer);
CREATE INDEX IF NOT EXISTS ejendom_geom_idx     ON ejendom USING gist (geometri);

-- ------------------------------------------------------------------- bygning

CREATE TABLE IF NOT EXISTS bygning (
    id                          uuid PRIMARY KEY,       -- BBR id_lokalId
    bfe_nummer                  bigint REFERENCES ejendom ON DELETE CASCADE,
    cvr_nummer                  integer REFERENCES forening ON DELETE SET NULL,

    anvendelse_kode             text,
    anvendelse_tekst            text,
    opfoerelsesaar              integer,
    ombygningsaar               integer,

    bebygget_areal_m2           integer,   -- byg041
    samlet_bygningsareal_m2     integer,   -- byg038
    boligareal_m2               integer,   -- byg039
    erhvervsareal_m2            integer,   -- byg040
    antal_etager                integer,   -- byg054
    antal_boliger               integer,
    antal_opgange               integer,

    tagdaekning_kode            text,      -- byg033
    tagdaekning_tekst           text,
    ydervaeg_kode               text,      -- byg032
    ydervaeg_tekst              text,
    varmeinstallation_kode      text,      -- byg056
    elevator                    boolean,

    adgangsadresse_id           uuid,
    geo_lat                     double precision,
    geo_lon                     double precision,

    hentet                      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS bygning_forening_idx ON bygning (cvr_nummer);
CREATE INDEX IF NOT EXISTS bygning_ejendom_idx  ON bygning (bfe_nummer);

-- --------------------------------------------------- afledte salgsdatapunkter

-- Adskilt fra bygning, fordi disse værdier er BEREGNEDE og skal bære deres
-- usikkerhed med sig. Et estimat må aldrig sælges som en måling.
CREATE TABLE IF NOT EXISTS bygning_beregnet (
    bygning_id              uuid PRIMARY KEY REFERENCES bygning ON DELETE CASCADE,

    tagareal_m2             numeric(10,1),
    tagareal_metode         metode,
    tagareal_usikkerhed_pct numeric(4,1),
    taghaeldning_grader     numeric(4,1),

    antal_vinduer           integer,
    antal_vinduer_metode    metode,
    vinduesareal_m2         numeric(10,1),
    facadeareal_m2          numeric(10,1),
    vinduespudsning_metode  text,          -- stige | reachpole | lift | stillads
    bygningshoejde_m        numeric(5,1),

    beregnet                timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ejendom_beregnet (
    bfe_nummer              bigint PRIMARY KEY REFERENCES ejendom ON DELETE CASCADE,

    befaestet_areal_m2      integer,
    groent_areal_m2         integer,
    fortovslaengde_m        numeric(8,1),
    antal_traeer            integer,
    p_pladser               integer,

    metode_note             text,
    beregnet                timestamptz NOT NULL DEFAULT now()
);

-- --------------------------------------------------------------- energimærke

CREATE TABLE IF NOT EXISTS energimaerke (
    id                  bigserial PRIMARY KEY,
    bygning_id          uuid REFERENCES bygning ON DELETE CASCADE,
    bfe_nummer          bigint,
    emo_serienummer     bigint UNIQUE,

    maerke              text,          -- A2020 .. G
    udstedt             date,
    gyldig_til          date,
    varmeforbrug_kwh    numeric(12,1),

    -- Klimaskærm fra EMO-XML. JSONB fordi strukturen varierer mellem versioner.
    vinduer             jsonb,         -- [{areal_m2, orientering, type, u_vaerdi}]
    tagkonstruktion     jsonb,
    ydervaegge          jsonb,
    forbedringsforslag  jsonb,         -- [{tiltag, investering_kr, besparelse_kr_aar}]

    hentet              timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS energimaerke_bygning_idx ON energimaerke (bygning_id);

-- ------------------------------------------------------- dokumenter og signaler

CREATE TABLE IF NOT EXISTS dokument (
    id              bigserial PRIMARY KEY,
    cvr_nummer      integer NOT NULL REFERENCES forening ON DELETE CASCADE,

    type            dokumenttype NOT NULL DEFAULT 'andet',
    titel           text,
    url             text NOT NULL,
    filtype         text,
    moededato       date,
    sha256          text NOT NULL,

    -- Fuldtekst eksporteres ALDRIG (ophavsret + persondata). Kun til udtræk af
    -- signaler internt. Se docs/05-jura.md §3.4.
    tekst           text,
    tekst_redigeret boolean NOT NULL DEFAULT false,

    hentet          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (cvr_nummer, sha256)
);

CREATE INDEX IF NOT EXISTS dokument_forening_idx ON dokument (cvr_nummer, moededato DESC);

CREATE TABLE IF NOT EXISTS signal (
    id              bigserial PRIMARY KEY,
    cvr_nummer      integer NOT NULL REFERENCES forening ON DELETE CASCADE,
    dokument_id     bigint REFERENCES dokument ON DELETE CASCADE,

    signaltype      text NOT NULL,     -- tagrenovering, vinduesprojekt, ...
    sikkerhed       numeric(3,2) NOT NULL,
    citat           text,              -- kort, redigeret uddrag — aldrig personnavne
    signaldato      date,              -- mødedato: gør signalet salgbart

    kilde_url       text,
    fundet          timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS signal_forening_idx ON signal (cvr_nummer, signaldato DESC);
CREATE INDEX IF NOT EXISTS signal_type_idx     ON signal (signaltype, signaldato DESC);
-- Postgres indekserer ikke fremmednøgler automatisk. Uden denne bliver
-- ON DELETE CASCADE fra dokument en fuld scanning af signal-tabellen.
CREATE INDEX IF NOT EXISTS signal_dokument_idx ON signal (dokument_id);

-- ----------------------------------------------------------------- provenance

CREATE TABLE IF NOT EXISTS kilde_reference (
    id              bigserial PRIMARY KEY,
    entitet         text NOT NULL,     -- 'forening', 'bygning', ...
    entitet_id      text NOT NULL,
    felt            text NOT NULL,

    kilde           text NOT NULL,     -- cvr | bbr | matrikel | ejf | dawa | emo | dhm | website
    kilde_url       text,
    licens          text,              -- afgør om værdien må videresælges
    metode          metode NOT NULL DEFAULT 'direkte',
    usikkerhed      text,

    gyldig_fra      date,
    gyldig_til      date,
    hentet          timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS kilde_reference_entitet_idx ON kilde_reference (entitet, entitet_id, felt);

-- --------------------------------------------------------------- raw-lag / drift

-- Uændrede kildesvar. Gør parsefejl genafspilbare uden at genhente.
CREATE TABLE IF NOT EXISTS raw_svar (
    id          bigserial PRIMARY KEY,
    kilde       text NOT NULL,
    noegle      text NOT NULL,         -- fx cvr:12345678, bbr:<uuid>, url
    http_status integer,
    indhold     bytea NOT NULL,        -- gzip
    sha256      text NOT NULL,
    hentet      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (kilde, noegle, sha256)
);

CREATE INDEX IF NOT EXISTS raw_svar_opslag_idx ON raw_svar (kilde, noegle, hentet DESC);

-- Foreninger der har bedt om at blive fjernet. Tjekkes i eksport OG i crawl.
CREATE TABLE IF NOT EXISTS opt_out (
    cvr_nummer  integer PRIMARY KEY,
    domaene     text,
    aarsag      text,
    oprettet    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS koersel (
    id          bigserial PRIMARY KEY,
    trin        text NOT NULL,
    startet     timestamptz NOT NULL DEFAULT now(),
    afsluttet   timestamptz,
    status      text NOT NULL DEFAULT 'koerer',
    antal_ok    integer NOT NULL DEFAULT 0,
    antal_fejl  integer NOT NULL DEFAULT 0,
    note        text
);

-- ------------------------------------------------------------------ eksportview
--
-- Det eneste view der må bruges til markedsføringsudtræk.
-- Håndhæver reklamebeskyttelse og opt-out i selve datalaget, så det ikke
-- afhænger af, at nogen husker at filtrere.

CREATE OR REPLACE VIEW eksport_forening AS
SELECT
    f.cvr_nummer, f.navn, f.type,
    f.adresse_raa, f.postnr, f.postby, f.kommune,
    f.geo_lat, f.geo_lon,
    f.telefon, f.hjemmeside,
    f.antal_boliger, f.antal_bygninger,
    f.administrator_navn,
    e.grundareal_m2,
    b.bebygget_areal_m2, b.boligareal_m2, b.antal_etager,
    b.opfoerelsesaar, b.tagdaekning_tekst,
    bb.tagareal_m2, bb.tagareal_usikkerhed_pct,
    bb.antal_vinduer, bb.vinduespudsning_metode,
    eb.befaestet_areal_m2, eb.groent_areal_m2, eb.fortovslaengde_m
FROM forening f
LEFT JOIN ejendom          e  ON e.cvr_nummer = f.cvr_nummer
LEFT JOIN bygning          b  ON b.bfe_nummer = e.bfe_nummer
LEFT JOIN bygning_beregnet bb ON bb.bygning_id = b.id
LEFT JOIN ejendom_beregnet eb ON eb.bfe_nummer = e.bfe_nummer
WHERE f.aktiv
  AND NOT f.reklamebeskyttet
  AND f.cvr_nummer NOT IN (SELECT cvr_nummer FROM opt_out);

COMMENT ON VIEW eksport_forening IS
    'Markedsføringsudtræk. Reklamebeskyttede og opt-out-foreninger er filtreret '
    'væk her, ikke i applikationskoden. E-mail er bevidst udeladt — se '
    'docs/05-jura.md §2 om markedsføringslovens §10.';

-- --------------------------------------------------------- adgangskontrol
--
-- Primær spærring: `boligdata` er ikke et eksponeret skema i Supabase, og
-- adgangen tilbagekaldes eksplicit her. Uden USAGE på skemaet kan `anon` og
-- `authenticated` ikke nå nogen tabel, uanset RLS.

REVOKE ALL ON SCHEMA boligdata FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA boligdata FROM PUBLIC;

DO $$
BEGIN
    -- Rollerne findes kun i Supabase, ikke i en almindelig Postgres.
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON SCHEMA boligdata FROM anon, authenticated;
        REVOKE ALL ON ALL TABLES IN SCHEMA boligdata FROM anon, authenticated;
        REVOKE ALL ON ALL SEQUENCES IN SCHEMA boligdata FROM anon, authenticated;
    END IF;
END $$;

-- Sekundær spærring (forsvar i dybden): RLS slået til uden permissive
-- policies. Skulle skemaet ved en fejl blive eksponeret via Data API'et,
-- ser klientrollerne nul rækker.
--
-- Bemærk: FORCE ROW LEVEL SECURITY bruges bevidst IKKE. Ejerrollen skal
-- kunne forbigå RLS, ellers kan pipelinen ikke skrive.

ALTER TABLE forening          ENABLE ROW LEVEL SECURITY;
ALTER TABLE kontakt           ENABLE ROW LEVEL SECURITY;
ALTER TABLE ejendom           ENABLE ROW LEVEL SECURITY;
ALTER TABLE bygning           ENABLE ROW LEVEL SECURITY;
ALTER TABLE bygning_beregnet  ENABLE ROW LEVEL SECURITY;
ALTER TABLE ejendom_beregnet  ENABLE ROW LEVEL SECURITY;
ALTER TABLE energimaerke      ENABLE ROW LEVEL SECURITY;
ALTER TABLE dokument          ENABLE ROW LEVEL SECURITY;
ALTER TABLE signal            ENABLE ROW LEVEL SECURITY;
ALTER TABLE kilde_reference   ENABLE ROW LEVEL SECURITY;
ALTER TABLE raw_svar          ENABLE ROW LEVEL SECURITY;
ALTER TABLE opt_out           ENABLE ROW LEVEL SECURITY;
ALTER TABLE koersel           ENABLE ROW LEVEL SECURITY;

COMMENT ON TABLE kontakt IS
    'Indeholder personoplysninger. Må aldrig eksponeres via Data API. '
    'Se docs/05-jura.md §3.';
COMMENT ON TABLE dokument IS
    'Referatfuldtekst. Ophavsretligt beskyttet og indeholder beboernavne. '
    'Eksporteres aldrig. Se docs/05-jura.md §3.4.';

-- ----------------------------------------------------------------------------
-- NÅR KUNDEPORTALEN SKAL BYGGES (fase 5)
--
-- Eksponér kun eksportviewet, aldrig tabellerne. To muligheder:
--
-- A) Server-side læsning (anbefalet): din Worker/backend forbinder med
--    service role og kalder boligdata.eksport_forening direkte. Intet skal
--    eksponeres, og ingen nøgle når browseren. Kræver ingen ændringer her.
--
-- B) Direkte klientadgang via Data API: opret et view i `public` med
--    security_invoker, så RLS på de underliggende tabeller gælder — og skriv
--    så de læsepolicies der matcher din faktiske adgangsmodel:
--
--    CREATE VIEW public.eksport_forening
--        WITH (security_invoker = true) AS
--        SELECT * FROM boligdata.eksport_forening;
--    GRANT USAGE ON SCHEMA boligdata TO authenticated;
--    GRANT SELECT ON boligdata.forening, boligdata.ejendom, boligdata.bygning,
--                    boligdata.bygning_beregnet, boligdata.ejendom_beregnet
--        TO authenticated;
--    CREATE POLICY forening_laes ON boligdata.forening FOR SELECT
--        TO authenticated USING (aktiv AND NOT reklamebeskyttet);
--    -- ... tilsvarende policies på de øvrige tabeller
--
-- Uden security_invoker kører et view med ejerens rettigheder og FORBIGÅR
-- RLS på de underliggende tabeller. Det er den klassiske lækage.
-- Giv aldrig `anon` adgang: udtrækket er et betalt produkt, og selv uden
-- personnavne er det ikke tiltænkt offentligheden.
