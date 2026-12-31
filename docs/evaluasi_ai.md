# Evaluasi jawaban AI terhadap perhitungan aktual

## Uji 1 — LLM menghitung sendiri (31-12-2026)
Model: Claude Haiku (dijalankan sebagai agen terpisah, tanpa tool). Diberi nilai ekspor tahunan
5 kombinasi produk-negara dan total ekspor 2023-2024. Jawaban dibandingkan dengan pandas.

| Pertanyaan | Jawaban AI | Hasil hitung | Status |
|---|---|---|---|
| CAGR 7501 ke China | 166,3% | 166,3% | Benar |
| CAGR 2704 ke India | 266,0% | 266,0% | Benar |
| CAGR 8541 ke AS | 173,0% | 173,0% | Benar |
| Total ekspor 2024, pertumbuhan | 140,60 miliar; 0,71% | 140,60; 0,71% | Benar |
| Pangsa China 2024 | 44,41% | 44,41% | Benar |
| CAGR tertinggi / terendah | 2704 India / 2711 Jepang | sama | Benar |
| Nilai 2025 | menolak menjawab | data tidak ada | Benar |
| Alasan prioritas 7501 | lihat catatan | - | Sebagian lemah |

Catatan jawaban terakhir: AI memakai **pangsa China dalam total ekspor (44%)** sebagai alasan
memprioritaskan nikel matte. Angkanya benar tetapi tidak relevan untuk produk tersebut; indikator
yang tepat adalah pangsa Indonesia di impor China atas HS 7501 (75,5%), yang tidak diberikan ke AI.
Risiko konsentrasi dan basis 2021 yang kecil disebut dengan benar.

Ini hanya satu kali uji dengan 8 pertanyaan; tidak membuktikan AI selalu benar.

## Kemungkinan kesalahan AI dan mitigasinya
| Kesalahan | Mitigasi di prototipe |
|---|---|
| Salah hitung / mengarang angka | LLM hanya menerima fakta hasil hitung; angka yang tidak ada di fakta diberi peringatan |
| Mengarang data tahun di luar cakupan | Ditolak oleh mesin aturan sebelum sampai ke LLM |
| Angka benar ditempelkan ke produk/negara salah | **Tidak terdeteksi** otomatis; fakta asli ditampilkan untuk dicek |
| Penalaran sebab-akibat tanpa dasar | Tidak terdeteksi otomatis; perlu telaah manusia |
| Salah paham pertanyaan (mesin aturan) | Hanya mengenali kata kunci dan alias terbatas |

## Belum diuji
Jalur LLM di aplikasi (`src/chatbot.py: ask_llm`) belum dicoba ke API sungguhan karena tidak ada API key.
