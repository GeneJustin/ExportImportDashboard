import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PROCESSED = DATA / "processed"
LOGS = ROOT / "logs"
DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{DATA / 'trade.db'}"

REPORTER = "Indonesia"
REPORTER_CODE = 360
PARTNERS = {
    "China": (156, "China"),
    "Japan": (392, "Japan"),
    "India": (699, "India"),
    "United States": (842, "United_States_of_America"),
    "South Korea": (410, "Korea__Republic_of"),
}
YEARS = list(range(2020, 2026))
FLOWS = {"X": "Export", "M": "Import"}

SOURCE_API = "UN Comtrade API"
SOURCE_TM = "Trade Map (file disediakan peserta)"

WEIGHTS = {"nilai": 0.35, "pertumbuhan": 0.25, "konsistensi": 0.25, "kelengkapan": 0.15}
MIN_VALUE_USD = 10_000_000     
MIN_COMPLETENESS = 0.75        
EXCLUDE_HS = {"9999"}          

POLICY_NOTES = {"2603": "Ekspor konsentrat tembaga dilarang sejak 1 Januari 2025 (Permen ESDM 20/2024), "
"hanya dibuka lewat relaksasi sementara. Jangan jadikan target pengembangan tanpa cek aturan terbaru.",
}
