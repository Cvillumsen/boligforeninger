import pytest

from boligdata.klassifikation import Foreningstype, klassificer


@pytest.mark.parametrize(
    "navn,branche,forventet",
    [
        ("Andelsboligforeningen Solgården", "682020", Foreningstype.ANDEL),
        ("A/B Havnehuset", "682020", Foreningstype.ANDEL),
        ("AB Møllevangen", "682020", Foreningstype.ANDEL),
        ("Boligforeningen Ringgården", "682010", Foreningstype.ALMEN_ORG),
        ("Fyns Almennyttige Boligselskab", "682010", Foreningstype.ALMEN_ORG),
        ("Ejerforeningen Strandvejen 12", "682030", Foreningstype.EJER),
        ("E/F Nørrebrogade 45", "682030", Foreningstype.EJER),
        ("Grundejerforeningen Bakkedraget", "682030", Foreningstype.GRUNDEJER),
    ],
)
def test_genkender_foreningstyper(navn, branche, forventet):
    k = klassificer(navn, branche)
    assert k.type is forventet
    assert k.relevant


def test_andelsboligforening_slaar_generisk_boligforening():
    """'andelsboligforening' indeholder 'boligforening' — rækkefølgen skal holde."""
    assert klassificer("Andelsboligforeningen Nord", "682020").type is Foreningstype.ANDEL


def test_navn_redder_fejlkodet_forening():
    """10-20 % af foreningerne er fejlkodede i CVR. Navnet skal vinde."""
    k = klassificer("Andelsboligforeningen Søparken", "681000")
    assert k.type is Foreningstype.ANDEL
    assert k.relevant


def test_navn_tilsidesaetter_uenig_branchekode():
    k = klassificer("Ejerforeningen Amagerbro", "682020")
    assert k.type is Foreningstype.EJER
    assert "tilsidesætter" in k.begrundelse


@pytest.mark.parametrize(
    "navn",
    [
        "DEAS Ejendomsadministration A/S",
        "Boligexperten Administration A/S",
        "Nordisk Ejendomsinvest ApS",
        "Byggeselskabet Nord A/S",
        "Solgården Holding ApS",
    ],
)
def test_udelukker_virksomheder_i_ejendomsbranchen(navn):
    """Uden dette filter forurenes universet af administratorer og developere."""
    assert not klassificer(navn, "682030").relevant


def test_amba_er_ikke_et_selskab():
    """A.M.B.A. bruges legitimt af andelsforeninger og må ikke filtreres væk."""
    k = klassificer("Andelsboligforeningen Vesterbro A.M.B.A.", "682020")
    assert k.type is Foreningstype.ANDEL


def test_konfidens_hoejest_naar_navn_og_branche_er_enige():
    enige = klassificer("Andelsboligforeningen Solgården", "682020")
    kun_navn = klassificer("Andelsboligforeningen Solgården", None)
    assert enige.konfidens > kun_navn.konfidens


def test_ukendt_uden_signal():
    k = klassificer("Bagerens Venner", "561010")
    assert k.type is Foreningstype.UKENDT
    assert not k.relevant


def test_tomt_navn():
    assert not klassificer("", "682020").relevant
