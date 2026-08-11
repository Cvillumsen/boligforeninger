import pytest

from boligdata.beregn import (
    Adgangsmetode,
    antal_vinduer,
    befaestet_areal,
    er_relevant_for,
    facadeareal,
    groent_areal,
    tagareal,
    vinduespudsning_metode,
)


class TestTagareal:
    def test_fladt_tag_er_naesten_fodaftrykket(self):
        e = tagareal(1000, tagdaekning_kode="1")
        assert e is not None
        assert e.vaerdi == pytest.approx(1020, rel=0.01)
        assert e.usikkerhed_pct == 10.0

    def test_tegltag_er_stoerre_end_fodaftrykket(self):
        e = tagareal(1000, tagdaekning_kode="6")
        assert e is not None
        assert e.vaerdi > 1200

    def test_ukendt_materiale_giver_hoejere_usikkerhed(self):
        kendt = tagareal(1000, tagdaekning_kode="6")
        ukendt = tagareal(1000, tagdaekning_kode=None)
        assert ukendt.usikkerhed_pct > kendt.usikkerhed_pct

    def test_hoej_bygning_antages_at_have_lavt_tag(self):
        """Tegl på en 8-etagers ejendom sidder på en kvist, ikke på hele taget."""
        lav = tagareal(1000, tagdaekning_kode="6", antal_etager=2)
        hoej = tagareal(1000, tagdaekning_kode="6", antal_etager=8)
        assert hoej.vaerdi < lav.vaerdi

    @pytest.mark.parametrize("input_", [None, 0, -5])
    def test_intet_areal_giver_intet_estimat(self, input_):
        assert tagareal(input_, "6") is None

    def test_estimatet_baerer_sin_metode(self):
        e = tagareal(500, "6")
        assert "bebygget_areal" in e.metode and "tagkode 6" in e.metode


class TestVinduer:
    def test_energimaerke_slaar_estimat(self):
        fra_emo = antal_vinduer(boligareal_m2=2000, vinduesareal_m2=300)
        estimeret = antal_vinduer(boligareal_m2=2000)
        assert fra_emo.usikkerhed_pct < estimeret.usikkerhed_pct
        assert "energimærke" in fra_emo.metode

    def test_estimat_fra_boligareal(self):
        e = antal_vinduer(boligareal_m2=1800)
        assert e is not None
        assert 100 <= e.vaerdi <= 200

    def test_erhvervsareal_taeller_med(self):
        uden = antal_vinduer(boligareal_m2=1000)
        med = antal_vinduer(boligareal_m2=1000, erhvervsareal_m2=1000)
        assert med.vaerdi > uden.vaerdi

    def test_intet_areal(self):
        assert antal_vinduer(None) is None


class TestAdgangsmetode:
    @pytest.mark.parametrize(
        "etager,forventet",
        [
            (1, Adgangsmetode.STIGE),
            (2, Adgangsmetode.STIGE),
            (4, Adgangsmetode.REACHPOLE),
            (6, Adgangsmetode.LIFT),
            (12, Adgangsmetode.STILLADS),
        ],
    )
    def test_metode_efter_etager(self, etager, forventet):
        assert vinduespudsning_metode(etager) is forventet

    def test_ukendt_etageantal_antages_lavt(self):
        assert vinduespudsning_metode(None) is Adgangsmetode.STIGE


class TestArealer:
    def test_befaestet_plus_groent_giver_ubebygget(self):
        b = befaestet_areal(2000, 800)
        g = groent_areal(2000, 800)
        assert b.vaerdi + g.vaerdi == pytest.approx(1200, rel=0.01)

    def test_maalt_groent_areal_giver_lavere_usikkerhed(self):
        antaget = befaestet_areal(2000, 800)
        maalt = befaestet_areal(2000, 800, groent_areal_m2=400)
        assert maalt.usikkerhed_pct < antaget.usikkerhed_pct
        assert maalt.vaerdi == 800

    def test_bygning_stoerre_end_grund_giver_ikke_negativt_areal(self):
        assert befaestet_areal(500, 900).vaerdi == 0

    def test_ndvi_slaar_antagelse(self):
        e = groent_areal(2000, 800, ndvi_areal_m2=650)
        assert e.vaerdi == 650
        assert "NDVI" in e.metode

    def test_facadeareal(self):
        e = facadeareal(120, 4)
        assert e.vaerdi == pytest.approx(120 * 4 * 2.8)

    def test_facadeareal_uden_omkreds(self):
        assert facadeareal(None, 4) is None


class TestSegmentering:
    def test_lille_forening_er_ikke_snerydningskunde(self):
        assert not er_relevant_for("snerydning", antal_boliger=6, antal_etager=2)

    def test_stor_etageejendom_er_vinduespudserkunde(self):
        assert er_relevant_for("vinduespudser", antal_boliger=48, antal_etager=5)

    def test_villa_i_et_plan_er_ikke_vinduespudserkunde(self):
        assert not er_relevant_for("vinduespudser", antal_boliger=40, antal_etager=1)
