"""Konfiguration fra miljøvariabler. Se .env.example."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    cvr_bruger: str | None
    cvr_kode: str | None
    cvr_base_url: str
    datafordeler_bruger: str | None
    datafordeler_kode: str | None
    emo_api_noegle: str | None
    soege_api_noegle: str | None
    soege_udbyder: str
    database_url: str
    crawler_kontakt_url: str
    raw_dir: Path

    @classmethod
    def fra_miljoe(cls) -> Config:
        try:
            from dotenv import load_dotenv

            load_dotenv()
        except ImportError:
            pass

        return cls(
            cvr_bruger=os.getenv("CVR_BRUGER"),
            cvr_kode=os.getenv("CVR_KODE"),
            cvr_base_url=os.getenv("CVR_BASE_URL", "https://distribution.virk.dk"),
            datafordeler_bruger=os.getenv("DATAFORDELER_BRUGER"),
            datafordeler_kode=os.getenv("DATAFORDELER_KODE"),
            emo_api_noegle=os.getenv("EMO_API_NOEGLE"),
            soege_api_noegle=os.getenv("SOEGE_API_NOEGLE"),
            soege_udbyder=os.getenv("SOEGE_UDBYDER", "brave"),
            database_url=os.getenv("DATABASE_URL", "postgresql://localhost/boligdata"),
            crawler_kontakt_url=os.getenv("CRAWLER_KONTAKT_URL", "https://example.dk/bot"),
            raw_dir=Path(os.getenv("RAW_DIR", "./data/raw")),
        )

    def kraev_cvr(self) -> tuple[str, str]:
        if not self.cvr_bruger or not self.cvr_kode:
            raise SystemExit(
                "CVR_BRUGER/CVR_KODE mangler. Ansøg om system-til-system adgang "
                "hos cvrselvbetjening@erst.dk — se docs/02-kilder.md §A1."
            )
        return self.cvr_bruger, self.cvr_kode

    def kraev_datafordeler(self) -> tuple[str, str]:
        if not self.datafordeler_bruger or not self.datafordeler_kode:
            raise SystemExit(
                "DATAFORDELER_BRUGER/DATAFORDELER_KODE mangler. Opret tjenestebruger "
                "på datafordeler.dk/administration — se docs/02-kilder.md §B1."
            )
        return self.datafordeler_bruger, self.datafordeler_kode
