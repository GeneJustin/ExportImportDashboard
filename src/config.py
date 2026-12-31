"""Konfigurasi bersama untuk seluruh pipeline."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PROCESSED = DATA / "processed"
LOGS = ROOT / "logs"
DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{DATA / 'trade.db'}"

REPORTER = "Indonesia"
REPORTER_CODE = 360
# nama partner -> (kode M49 UN Comtrade, nama file Trade Map)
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

# Bobot skor potensi ekspor (total 1.0)
WEIGHTS = {"nilai": 0.35, "pertumbuhan": 0.25, "konsistensi": 0.25, "kelengkapan": 0.15}
MIN_VALUE_USD = 10_000_000     # ambang nilai ekspor tahun terakhir
MIN_COMPLETENESS = 0.75        # minimal 75% tahun terisi
EXCLUDE_HS = {"9999"}          # "komoditas tidak dirinci" bukan produk

# Catatan kebijakan yang tidak terlihat dari data (cek ulang sebelum dipakai)
POLICY_NOTES = {
    "2603": "Ekspor konsentrat tembaga dilarang sejak 1 Januari 2025 (Permen ESDM 20/2024), "
            "hanya dibuka lewat relaksasi sementara. Jangan jadikan target pengembangan tanpa cek aturan terbaru.",
}
