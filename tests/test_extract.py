from datetime import date

import pytest

from boligdata.extract.dokument import Dokumenttype, html_tekst, klassificer_dokument
from boligdata.extract.kontakt import (
    Kontakttype,
    find_administrator,
    find_emails,
    find_navn,
    find_rolle,
    find_telefoner,
)
from boligdata.extract.redact import indeholder_foelsomt, redigér_citat
from boligdata.extract.signal import find_moededato, find_signaler


class TestKontakter:
    def test_funktionspostkasse_maa_eksporteres(self):
        (k,) = find_emails("Skriv til bestyrelsen@ab-solgaarden.dk")
        assert k.type is Kontakttype.FUNKTIONSPOSTKASSE
        assert k.maa_eksporteres

    def test_personpostkasse_maa_ikke_eksporteres(self):
        """Navngivne personer er persondata. Se docs/05-jura.md §3."""
        (k,) = find_emails("Formand Peter Hansen, peter.hansen@gmail.com")
        assert k.type is Kontakttype.PERSON
        assert not k.maa_eksporteres

    def test_sammensat_funktionslokaldel(self):
        (k,) = find_emails("kontakt: info.bestyrelsen@ab-nord.dk")
        assert k.type is Kontakttype.FUNKTIONSPOSTKASSE

    def test_stoej_frasorteres(self):
        assert find_emails("noreply@ab-nord.dk og webmaster@ab-nord.dk") == []

    def test_dubletter_fjernes(self):
        assert len(find_emails("info@ab.dk står her og info@ab.dk igen")) == 1

    def test_rolle_fra_kontekst(self):
        (k,) = find_emails("Formand: formanden@ab-solgaarden.dk")
        assert k.rolle == "formand"

    @pytest.mark.parametrize(
        "tekst,forventet",
        [
            ("Ring på 12 34 56 78", ["12345678"]),
            ("Tlf: +45 33 44 55 66", ["33445566"]),
            ("Mobil 20304050", ["20304050"]),
            ("Kontakt 12345678 eller 87654321", ["12345678", "87654321"]),
        ],
    )
    def test_telefonnumre(self, tekst, forventet):
        assert find_telefoner(tekst) == forventet

    def test_cvr_nummer_er_ikke_et_telefonnummer(self):
        """8 cifre er både CVR og telefon — kontekstløst kan vi ikke skelne."""
        assert find_telefoner("Postnummer 2200 og år 2024") == []

    def test_finder_rolle(self):
        assert find_rolle("Kasserer i foreningen") == "kasserer"
        assert find_rolle("Ingen roller nævnt her") is None

    def test_navn_ignorerer_stopord(self):
        assert find_navn("Ordinær Generalforsamling blev afholdt") is None
        assert find_navn("Mødet blev ledet af Peter Hansen") == "Peter Hansen"

    def test_finder_administrator(self):
        assert find_administrator("Foreningen administreres af Boligexperten A/S") == (
            "Boligexperten"
        )

    def test_ingen_administrator(self):
        assert find_administrator("Der er ingen administrator nævnt") is None


class TestSignaler:
    def test_finder_snerydningssignal(self):
        tekst = "Bestyrelsen indhenter tilbud på snerydning til næste sæson."
        typer = {s.type for s in find_signaler(tekst)}
        assert "snerydning" in typer
        assert "udbud_serviceaftale" in typer

    def test_beslutning_hoejner_sikkerhed(self):
        besluttet = find_signaler("Generalforsamlingen besluttede tagudskiftning.")
        naevnt = find_signaler("Der blev talt lidt om tagudskiftning på mødet.")
        assert besluttet[0].sikkerhed > naevnt[0].sikkerhed

    def test_negation_saenker_sikkerhed(self):
        vedtaget = find_signaler("Tagudskiftning blev vedtaget af generalforsamlingen.")
        afvist = find_signaler("Forslaget om tagudskiftning blev ikke vedtaget.")
        assert afvist[0].sikkerhed < vedtaget[0].sikkerhed

    def test_afsluttet_projekt_er_ikke_et_lead(self):
        signaler = find_signaler("Vinduesudskiftningen er afsluttet og betalt.")
        assert all(s.sikkerhed < 0.7 for s in signaler)

    def test_finder_moededato(self):
        tekst = "Referat af ordinær generalforsamling den 14. marts 2024 i A/B Solgården."
        assert find_moededato(tekst) == date(2024, 3, 14)

    def test_moededato_talformat(self):
        assert find_moededato("Generalforsamling 05/04/2023 kl. 19") == date(2023, 4, 5)

    def test_ugyldig_dato_ignoreres(self):
        assert find_moededato("Den 31. februar 2024 skete intet") is None

    def test_signaler_faar_moededatoen(self):
        tekst = (
            "Referat af generalforsamling den 14. marts 2024. "
            "Det blev besluttet at indhente tilbud på vinduespudsning."
        )
        signaler = find_signaler(tekst)
        assert signaler and all(s.signaldato == date(2024, 3, 14) for s in signaler)

    def test_sorteret_efter_sikkerhed(self):
        tekst = (
            "Bestyrelsen besluttede at indhente tilbud på snerydning. "
            "Foreningen har en solid opsparing."
        )
        sikkerheder = [s.sikkerhed for s in find_signaler(tekst)]
        assert sikkerheder == sorted(sikkerheder, reverse=True)

    def test_tom_tekst(self):
        assert find_signaler("") == []


class TestRedigering:
    def test_bevarer_forretningsrelevant_citat(self):
        citat = "Bestyrelsen indhenter tilbud på snerydning."
        assert redigér_citat(citat) == citat

    def test_kasserer_foelsomt_emne(self):
        assert redigér_citat("Peter Hansen er i restance med 12.000 kr.") is None
        assert redigér_citat("Sagen om eksklusion blev drøftet.") is None

    def test_maskerer_personnavn(self):
        ud = redigér_citat("Peter Hansen fremlagde tilbuddet på tagrenovering.")
        assert ud is not None
        assert "Peter Hansen" not in ud
        assert "tagrenovering" in ud

    def test_maskerer_cpr_og_telefon(self):
        ud = redigér_citat("Kontakt sekretariatet på 12345678 om tagrenovering.")
        assert ud is not None and "12345678" not in ud

    def test_maskerer_lejlighedsnummer(self):
        ud = redigér_citat("Vandskaden i lejlighed 12 er udbedret af foreningen.")
        assert ud is None or "lejlighed 12" not in ud

    def test_kasserer_citat_der_er_overvejende_maske(self):
        citat = "Anders And, Mickey Mouse, Fedtmule Olsen og Andersine And deltog."
        assert redigér_citat(citat) is None

    def test_bevarer_foreningsord(self):
        ud = redigér_citat("Bestyrelsen og Generalforsamlingen godkendte budgettet.")
        assert ud is not None and "Bestyrelsen" in ud

    def test_foelsomhedsdetektion(self):
        assert indeholder_foelsomt("Der er restance på andel 4")
        assert not indeholder_foelsomt("Taget skal skiftes til foråret")

    def test_tomt_citat(self):
        assert redigér_citat("") is None


class TestDokumenter:
    @pytest.mark.parametrize(
        "url,titel,forventet",
        [
            ("/dok/referat-gf-2024.pdf", None, Dokumenttype.REFERAT),
            ("/filer/x.pdf", "Vedtægter for A/B Solgården", Dokumenttype.VEDTAEGTER),
            ("/om/husorden", None, Dokumenttype.HUSORDEN),
            ("/aarsrapport-2023.pdf", None, Dokumenttype.AARSRAPPORT),
            ("/dokumenter/vedligeholdelsesplan.pdf", None, Dokumenttype.VEDLIGEHOLDELSESPLAN),
            ("/kontakt", None, Dokumenttype.ANDET),
        ],
    )
    def test_klassificerer_dokumenter(self, url, titel, forventet):
        assert klassificer_dokument(url, titel) is forventet

    def test_vedligeholdelsesplan_slaar_regnskab(self):
        """Rækkefølgen i mønsterlisten skal holde."""
        assert (
            klassificer_dokument("/vedligeholdelsesplan-og-budget.pdf")
            is Dokumenttype.VEDLIGEHOLDELSESPLAN
        )

    def test_html_til_tekst(self):
        html = (
            "<html><head><style>p{color:red}</style></head><body>"
            "<h1>A/B Solgården</h1><script>alert(1)</script>"
            "<p>Kontakt&nbsp;bestyrelsen</p></body></html>"
        )
        tekst = html_tekst(html)
        assert "A/B Solgården" in tekst
        assert "Kontakt bestyrelsen" in tekst
        assert "alert" not in tekst
        assert "color:red" not in tekst

    def test_danske_entiteter(self):
        assert "Søgården" in html_tekst("<p>S&oslash;g&aring;rden</p>")
