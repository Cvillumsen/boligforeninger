"""Test af eksportfilteret.

Reklamebeskyttelse er et kontraktligt vilkår for CVR-adgangen, ikke en
anbefaling. Hvis dette filter går i stykker, mister vi adgangen til kilden.
Se docs/05-jura.md §1.
"""

import csv
import json

import pytest

from boligdata import cli

FORENINGER = [
    {
        "cvr_nummer": 1, "navn": "A/B Solgården", "type": "andelsboligforening",
        "adresse_raa": "Solgårdsvej 12, 2300 København S", "postnr": "2300",
        "postby": "København S", "kommune": "København", "telefon": "33445566",
        "hjemmeside": "https://ab-solgaarden.dk", "reklamebeskyttet": False, "aktiv": True,
    },
    {
        "cvr_nummer": 2, "navn": "A/B Beskyttet", "type": "andelsboligforening",
        "adresse_raa": "Skjulvej 1, 2200 København N", "postnr": "2200",
        "postby": "København N", "kommune": "København", "telefon": "11223344",
        "hjemmeside": None, "reklamebeskyttet": True, "aktiv": True,
    },
    {
        "cvr_nummer": 3, "navn": "A/B Ophørt", "type": "andelsboligforening",
        "adresse_raa": "Gammelvej 3, 8000 Aarhus C", "postnr": "8000",
        "postby": "Aarhus C", "kommune": "Aarhus", "telefon": None,
        "hjemmeside": None, "reklamebeskyttet": False, "aktiv": False,
    },
    {
        "cvr_nummer": 4, "navn": "A/B Bitte Lille", "type": "andelsboligforening",
        "adresse_raa": "Smalvej 2, 5000 Odense C", "postnr": "5000",
        "postby": "Odense C", "kommune": "Odense", "telefon": None,
        "hjemmeside": None, "reklamebeskyttet": False, "aktiv": True,
    },
]

EJENDOMME = [
    {
        "cvr_nummer": 1, "bfe_nummer": 100, "grundareal_m2": 2400, "antal_boliger": 48,
        "befaestet_areal_m2": 900, "groent_areal_m2": 600,
        "bygninger": [{
            "bebygget_areal_m2": 900, "antal_etager": 5, "opfoerelsesaar": 1932,
            "tagareal_m2": 990.0, "tagareal_usikkerhed_pct": 25.0,
            "antal_vinduer": 180, "vinduespudsning_metode": "lift",
        }],
    },
    {
        "cvr_nummer": 2, "bfe_nummer": 200, "grundareal_m2": 1800, "antal_boliger": 30,
        "befaestet_areal_m2": 700, "groent_areal_m2": 400, "bygninger": [
            {"bebygget_areal_m2": 700, "antal_etager": 4}
        ],
    },
    {
        "cvr_nummer": 4, "bfe_nummer": 400, "grundareal_m2": 300, "antal_boliger": 4,
        "befaestet_areal_m2": 100, "groent_areal_m2": 80, "bygninger": [
            {"bebygget_areal_m2": 120, "antal_etager": 2}
        ],
    },
]


@pytest.fixture
def datamappe(tmp_path):
    def skriv(navn, poster):
        sti = tmp_path / navn
        sti.write_text(
            "\n".join(json.dumps(p, ensure_ascii=False) for p in poster) + "\n",
            encoding="utf-8",
        )

    skriv("foreninger.jsonl", FORENINGER)
    skriv("ejendomme.jsonl", EJENDOMME)
    return tmp_path


def _koer_export(datamappe, segment="alle"):
    ud = datamappe / "udtraek.csv"
    kode = cli.main(["--data", str(datamappe), "export", "--segment", segment, "--ud", str(ud)])
    assert kode == 0
    with ud.open(encoding="utf-8") as f:
        return list(csv.DictReader(f)), ud


def test_reklamebeskyttet_forening_forlader_aldrig_systemet(datamappe):
    raekker, _ = _koer_export(datamappe)
    cvr_numre = {r["cvr_nummer"] for r in raekker}
    assert "2" not in cvr_numre
    assert "A/B Beskyttet" not in {r["navn"] for r in raekker}


def test_ophoert_forening_udelades(datamappe):
    raekker, _ = _koer_export(datamappe)
    assert "3" not in {r["cvr_nummer"] for r in raekker}


def test_bygningsdata_flettes_ind(datamappe):
    raekker, _ = _koer_export(datamappe)
    solgaarden = next(r for r in raekker if r["cvr_nummer"] == "1")
    assert solgaarden["antal_etager"] == "5"
    assert solgaarden["tagareal_m2"] == "990.0"
    assert solgaarden["vinduespudsning_metode"] == "lift"
    assert solgaarden["grundareal_m2"] == "2400"


def test_estimat_leveres_med_sin_usikkerhed(datamappe):
    """Et estimat uden usikkerhed er en påstand. Se docs/03-datapunkter.md §5."""
    raekker, _ = _koer_export(datamappe)
    solgaarden = next(r for r in raekker if r["cvr_nummer"] == "1")
    assert solgaarden["tagareal_usikkerhed_pct"] == "25.0"


def test_segmentfilter_fjerner_for_smaa_foreninger(datamappe):
    raekker, _ = _koer_export(datamappe, segment="vinduespudser")
    cvr_numre = {r["cvr_nummer"] for r in raekker}
    assert cvr_numre == {"1"}  # nr. 4 har kun 4 boliger


def test_kildeangivelse_skrives_ved_siden_af(datamappe):
    """CC BY 4.0 kræver kildeangivelse ved videredistribution."""
    _, ud = _koer_export(datamappe)
    kilder = ud.with_suffix(".kilder.txt")
    assert kilder.exists()
    tekst = kilder.read_text(encoding="utf-8")
    assert "CC BY 4.0" in tekst
    assert "BEREGNEDE estimater" in tekst


def test_forening_uden_ejendomsdata_haandteres(datamappe, tmp_path):
    (tmp_path / "ejendomme.jsonl").write_text("", encoding="utf-8")
    raekker, _ = _koer_export(datamappe)
    assert all(r["cvr_nummer"] != "2" for r in raekker)
