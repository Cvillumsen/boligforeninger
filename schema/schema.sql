-- Boligforeninger — datamodel
-- Postgres 14+. PostGIS er valgfri (geometrikolonner udelades uden).
-- Kør: psql -f schema/schema.sql  eller: boligdata init-db

CREATE SCHEMA IF NOT EXISTS boligdata;
SET search_path TO boligdata, public;

-- ---------------------------------------------------------------- opslagstyper

CREATE TYPE foreningstype AS ENUM (
    'andelsboligforening',
    'almen_boligorganisation',
    'almen_afdeling',
    'ejerforening',
    'grundejerforening',
    'ukendt'
);

CREATE TYPE kontakttype AS ENUM (
    'funktionspostkasse',  -- bestyrelsen@..., info@...  -> ikke persondata
    'person',              -- navngiven fysisk person    -> persondata, se docs/05-jura.md
    'administrator'
);

CREATE TYPE metode AS ENUM ('direkte', 'afledt', 'estimeret', 'manuelt');

CREATE TYPE dokumenttype AS ENUM (
    'referat', 'vedtaegter', 'husorden', 'aarsrapport',
    'budget', 'vedligeholdelsesplan', 'nyhedsbrev', 'andet'
);

-- ------------------------------------------------------------------- forening

CREATE TABLE forening (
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

CREATE INDEX forening_type_idx        ON forening (type) WHERE aktiv;
CREATE INDEX forening_kommune_idx     ON forening (kommunekode);
CREATE INDEX forening_postnr_idx      ON forening (postnr);
CREATE INDEX forening_boliger_idx     ON forening (antal_boliger DESC NULLS LAST);
CREATE INDEX forening_navn_trgm_idx   ON forening USING gin (navn gin_trgm_ops);
-- kræver: CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- -------------------------------------------------------------------- kontakt

CREATE TABLE kontakt (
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

CREATE INDEX kontakt_forening_idx ON kontakt (cvr_nummer) WHERE er_aktiv;
CREATE INDEX kontakt_eksport_idx  ON kontakt (cvr_nummer) WHERE maa_eksporteres AND er_aktiv;
CREATE UNIQUE INDEX kontakt_unik_idx
    ON kontakt (cvr_nummer, type, coalesce(email, ''), coalesce(navn, ''), coalesce(rolle, ''));

COMMENT ON COLUMN kontakt.maa_eksporteres IS
    'Sættes kun til true for funktionspostkasser, eller for personer efter '
    'selvstændig juridisk vurdering. Se docs/05-jura.md §3.';

-- ------------------------------------------------------------------- ejendom

CREATE TABLE ejendom (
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
    geometri            geometry(MultiPolygon, 25832),  -- ETRS89 / UTM32N; kræver PostGIS

    hentet              timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX ejendom_forening_idx ON ejendom (cvr_nummer);
CREATE INDEX ejendom_geom_idx     ON ejendom USING gist (geometri);

-- ------------------------------------------------------------------- bygning

CREATE TABLE bygning (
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

CREATE INDEX bygning_forening_idx ON bygning (cvr_nummer);
CREATE INDEX bygning_ejendom_idx  ON bygning (bfe_nummer);

-- --------------------------------------------------- afledte salgsdatapunkter

-- Adskilt fra bygning, fordi disse værdier er BEREGNEDE og skal bære deres
-- usikkerhed med sig. Et estimat må aldrig sælges som en måling.
CREATE TABLE bygning_beregnet (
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

CREATE TABLE ejendom_beregnet (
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

CREATE TABLE energimaerke (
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

CREATE INDEX energimaerke_bygning_idx ON energimaerke (bygning_id);

-- ------------------------------------------------------- dokumenter og signaler

CREATE TABLE dokument (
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

CREATE INDEX dokument_forening_idx ON dokument (cvr_nummer, moededato DESC);

CREATE TABLE signal (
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

CREATE INDEX signal_forening_idx ON signal (cvr_nummer, signaldato DESC);
CREATE INDEX signal_type_idx     ON signal (signaltype, signaldato DESC);

-- ----------------------------------------------------------------- provenance

CREATE TABLE kilde_reference (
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

CREATE INDEX kilde_reference_entitet_idx ON kilde_reference (entitet, entitet_id, felt);

-- --------------------------------------------------------------- raw-lag / drift

-- Uændrede kildesvar. Gør parsefejl genafspilbare uden at genhente.
CREATE TABLE raw_svar (
    id          bigserial PRIMARY KEY,
    kilde       text NOT NULL,
    noegle      text NOT NULL,         -- fx cvr:12345678, bbr:<uuid>, url
    http_status integer,
    indhold     bytea NOT NULL,        -- gzip
    sha256      text NOT NULL,
    hentet      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (kilde, noegle, sha256)
);

CREATE INDEX raw_svar_opslag_idx ON raw_svar (kilde, noegle, hentet DESC);

-- Foreninger der har bedt om at blive fjernet. Tjekkes i eksport OG i crawl.
CREATE TABLE opt_out (
    cvr_nummer  integer PRIMARY KEY,
    domaene     text,
    aarsag      text,
    oprettet    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE koersel (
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

CREATE VIEW eksport_forening AS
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
