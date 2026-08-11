"""Test af CVR-parsing mod et repræsentativt kildedokument.

Fixturen efterligner strukturen i CVR's Elasticsearch-svar (Vrvirksomhed).
Den er konstrueret, ikke hentet — skal erstattes af et rigtigt gemt svar,
så snart system-til-system adgangen er på plads.
"""

import json
from pathlib import Path

import pytest

from boligdata.klassifikation import Foreningstype
from boligdata.sources.cvr import parse_virksomhed

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def andelsforening():
    return json.loads((FIXTURES / "cvr_andelsboligforening.json").read_text(encoding="utf-8"))


def test_parser_grundfelter(andelsforening):
    f = parse_virksomhed(andelsforening)
    assert f is not None
    assert f.cvr_nummer == 12345678
    assert f.navn == "Andelsboligforeningen Solgården"
    assert f.type is Foreningstype.ANDEL
    assert f.branchekode == "682020"
    assert f.aktiv


def test_reklamebeskyttelse_hentes(andelsforening):
    """Kontraktligt vilkår for CVR-adgangen — må aldrig tabes i parsing."""
    assert parse_virksomhed(andelsforening).reklamebeskyttet is False

    andelsforening["Vrvirksomhed"]["reklamebeskyttet"] = True
    assert parse_virksomhed(andelsforening).reklamebeskyttet is True


def test_tager_nyeste_gyldige_kontaktoplysning(andelsforening):
    """CVR leverer historik. En udløbet e-mail må ikke ende i et salgsudtræk."""
    f = parse_virksomhed(andelsforening)
    assert f.email == "bestyrelsen@ab-solgaarden.dk"
    assert f.telefon == "33445566"


def test_formaterer_adresse(andelsforening):
    f = parse_virksomhed(andelsforening)
    assert f.adresse_raa == "Solgårdsvej 12, 2300 København S"
    assert f.postnr == "2300"
    assert f.kommune == "København"


def test_udtraekker_bestyrelse(andelsforening):
    f = parse_virksomhed(andelsforening)
    roller = {d["rolle"] for d in f.deltagere}
    assert "formand" in roller
    aktive = [d for d in f.deltagere if d["aktiv"]]
    assert len(aktive) == 1
    assert aktive[0]["navn"] == "Peter Hansen"


def test_udtraadt_medlem_markeres_inaktivt(andelsforening):
    f = parse_virksomhed(andelsforening)
    udtraadt = [d for d in f.deltagere if not d["aktiv"]]
    assert udtraadt and udtraadt[0]["navn"] == "Mette Jensen"


def test_afviser_ikke_forening(andelsforening):
    andelsforening["Vrvirksomhed"]["virksomhedMetadata"]["nyesteNavn"]["navn"] = (
        "DEAS Ejendomsadministration A/S"
    )
    assert parse_virksomhed(andelsforening) is None


def test_haandterer_manglende_felter():
    minimal = {"Vrvirksomhed": {
        "cvrNummer": 99999999,
        "virksomhedMetadata": {"nyesteNavn": {"navn": "A/B Testgården"}},
    }}
    f = parse_virksomhed(minimal)
    assert f is not None
    assert f.cvr_nummer == 99999999
    assert f.email is None
    assert f.adresse_raa is None
    assert f.deltagere == []


def test_afviser_dokument_uden_cvr_nummer():
    assert parse_virksomhed({"Vrvirksomhed": {"virksomhedMetadata": {}}}) is None
