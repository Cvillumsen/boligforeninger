from boligdata.web.discover import _afvist, _kerne, _normaliser_url, domaenekandidater


class TestKerne:
    def test_fjerner_foreningstypeord(self):
        assert _kerne("Andelsboligforeningen Solgården") == "solgaarden"
        assert _kerne("Boligforeningen Ringgården") == "ringgaarden"

    def test_translittererer_danske_bogstaver(self):
        """Danske domæner staves næsten altid uden æøå."""
        assert _kerne("A/B Søgården") == "soegaarden"
        assert _kerne("A/B Ægirsgade") == "aegirsgade"

    def test_fjerner_forkortelser(self):
        assert _kerne("A/B Havnehuset") == "havnehuset"
        assert _kerne("EF Nørrebro") == "noerrebro"

    def test_bevarer_husnummer(self):
        assert _kerne("Ejerforeningen Strandvejen 12") == "strandvejen-12"


class TestDomaenekandidater:
    def test_genererer_plausible_domaener(self):
        k = domaenekandidater("Andelsboligforeningen Solgården")
        assert k[0] == "solgaarden.dk"
        assert "ab-solgaarden.dk" in k

    def test_ingen_dubletter(self):
        k = domaenekandidater("A/B Nord")
        assert len(k) == len(set(k))

    def test_alle_er_gyldig_laengde(self):
        k = domaenekandidater("Andelsboligforeningen Frederiksberg Have Vest Syd")
        assert all(len(d) <= 63 for d in k)

    def test_for_kort_kerne_giver_ingen_kandidater(self):
        assert domaenekandidater("Andelsboligforeningen") == []
        assert domaenekandidater("") == []


class TestAfvisning:
    def test_afviser_sociale_medier_og_opslagsvaerker(self):
        assert _afvist("https://www.facebook.com/absolgaarden")
        assert _afvist("https://proff.dk/firma/x")
        assert _afvist("https://datacvr.virk.dk/enhed/virksomhed/12345678")

    def test_accepterer_foreningens_eget_domaene(self):
        assert not _afvist("https://ab-solgaarden.dk")
        assert not _afvist("https://probo.dk/ab-solgaarden")

    def test_normaliserer_url(self):
        assert _normaliser_url("ab-nord.dk/") == "https://ab-nord.dk"
        assert _normaliser_url("https://ab-nord.dk") == "https://ab-nord.dk"
        assert _normaliser_url(None) is None
