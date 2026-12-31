# Potensi Pasar Ekspor Indonesia

Akuisisi data perdagangan, penilaian potensi ekspor, clustering, dashboard, dan asisten AI.
Partner: China, Jepang, India, Amerika Serikat, Korea Selatan.

> **Status data.** Hasil yang disertakan memakai file Trade Map 2021–2024 (disediakan peserta, format
> unduhan). Ketentuan soal (API/scraping, 2020–2025) dipenuhi setelah langkah 2 dijalankan.

## Menjalankan
Python 3.12+.
```bash
pip install -r requirements.txt

# 1. Data awal dari file Trade Map
python -m src.load_trademap

# 2. Akuisisi resmi UN Comtrade (60 permintaan tanpa key, beberapa menit)
python -m src.acquire_comtrade
#    opsional, semua HS4:  export COMTRADE_API_KEY=...   (PowerShell: $env:COMTRADE_API_KEY="...")

# 3. Analisis -> data/processed/
python -m src.run_pipeline

# 4. Dashboard + chatbot
streamlit run app.py

# Tes
python -m pytest
```
`run_pipeline` otomatis memakai data Comtrade bila mencakup 5 negara dan minimal 4 tahun.
Paksa dengan `DATA_SOURCE=comtrade` atau `trademap`. Periksa `meta.json` / judul dashboard untuk memastikan.

PostgreSQL: `export DATABASE_URL=postgresql+psycopg2://user:pass@host:5432/trade` (default: SQLite `data/trade.db`).

## Deploy (Streamlit Community Cloud)
1. Jalankan langkah 2–3 lebih dulu, lalu `git push` ke repo GitHub Anda (termasuk `data/processed/`).
2. Buka https://share.streamlit.io → New app → pilih repo, file `app.py`.
3. Opsional, di *Secrets*: `LLM_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL` (API kompatibel OpenAI).
   Hati-hati: aplikasi publik akan memakai kuota key Anda.

Alternatif Docker: `docker build -t ekspor . && docker run -p 8501:8501 ekspor`

## Database (`sql/schema.sql`)
| Tabel | Isi | Kunci unik |
|---|---|---|
| `trade_data` | Reporter, Partner, HS_Code, Produk, Year, Trade_Flow, Trade_Value (USD), Source, Retrieved_At | reporter+partner+hs_code+year+trade_flow+source |
| `market_data` | Impor/ekspor partner dari dunia; ekspor/impor Indonesia ke dunia | partner+hs_code+year+trade_flow |
| `acquisition_log` | Status tiap potongan akuisisi | id |
| `hasil_*` | Keluaran analisis | - |

## Akuisisi (soal 1)
- **Otomatis:** satu permintaan per negara × tahun × arus × kelompok 40 kode HS (`data/hs_codes.csv`:
  40 komoditas dengan ekspor terbesar ke 5 partner).
- **Tanpa duplikasi:** *upsert* pada kunci unik; potongan yang sudah berhasil dilewati.
  `--force` mengambil ulang (nilai direvisi ikut diperbarui).
- **Kegagalan sebagian:** timeout/429/5xx diulang 4x dengan jeda eksponensial; 400/401/403 langsung
  gagal. Potongan gagal dicatat dan proses lanjut. `FAILED` dan `EMPTY` dicoba lagi pada run berikutnya;
  `PARTIAL` (sebagian HS tidak ada data) dicatat dan tidak diulang otomatis.
- **Log:** `logs/acquisition.log` dan tabel `acquisition_log`.

## Metode (soal 2)
**Kandidat:** kombinasi produk-negara dengan ekspor tahun terakhir ≥ US$ 10 juta dan data ≥ 75% tahun;
HS 9999 dikeluarkan.

| Indikator | Bobot | Definisi |
|---|---|---|
| Nilai | 35% | persentil rata-rata ekspor 2 tahun terakhir |
| Pertumbuhan | 25% | persentil CAGR (dibatasi −50% s.d. 100%) |
| Konsistensi | 25% | persentil dari 0,5×proporsi tahun naik + 0,5/(1+volatilitas YoY) |
| Kelengkapan | 15% | proporsi tahun dengan nilai > 0 |

Bobot adalah **pilihan analis**, karena itu diuji dengan 2.000 variasi bobot.

**K-Means:** fitur log nilai, CAGR, konsistensi, volatilitas, pangsa pasar, pertumbuhan permintaan
partner (dua terakhir hanya pada data Trade Map). Preprocessing: median untuk nilai kosong, pemangkasan
persentil 2–98, standardisasi. k=3–6 dipilih lewat silhouette; stabilitas lewat bootstrap (ARI).
Keterbatasan: pemisahan lemah, mengasumsikan cluster membulat, bukan model prediksi.

**Skenario:** (1) tahun terakhir dihapus; (2) satu nilai ekspor digandakan (kandidat peringkat 15, plus
uji satu per satu semua kandidat di luar Top-5); (3) tiap indikator dihapus bergantian.

## Keterbatasan
- **HS 2603 (konsentrat tembaga, peringkat 2)** terkena larangan ekspor sejak 2025; pengganti yang disarankan
  adalah peringkat berikutnya (HS 8543 ke AS). Catatan kebijakan diisi manual di `src/config.py`.
- Hanya 5 partner; deret pendek; nilai nominal USD (harga dan volume tidak dipisahkan).
- CAGR dari basis kecil terlihat sangat besar (ditandai di alasan rekomendasi).
- Skor belum memperhitungkan tarif, daya saing negara lain, atau kebijakan hilirisasi/larangan ekspor.

Lihat juga `docs/evaluasi_ai.md` dan `docs/penggunaan_ai.md`.
