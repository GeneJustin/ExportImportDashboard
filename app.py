"""Dashboard Streamlit:  streamlit run app.py"""
import os

import pandas as pd
import plotly.express as px
import streamlit as st

from src import chatbot, config
from src.analysis import usd

st.set_page_config(page_title="Potensi Ekspor Indonesia", layout="wide")

for key in ("LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL"):
    try:
        if key in st.secrets:
            os.environ.setdefault(key, str(st.secrets[key]))
    except FileNotFoundError:
        break


@st.cache_data
def load():
    d = chatbot.Data()
    read = lambda n: pd.read_csv(config.PROCESSED / f"{n}.csv", dtype={"hs_code": str})
    return d, read("cluster_profil"), read("cluster_k"), read("skenario_top10"), read("log_akuisisi")


if not (config.PROCESSED / "meta.json").exists():
    st.error("Data olahan belum ada. Jalankan: python -m src.load_trademap && python -m src.run_pipeline")
    st.stop()

d, profil, kdf, sc_top, logs = load()
years, meta, skor = d.years, d.meta, d.skor


def label(code):
    return f"{code} · {chatbot.short(d.labels[code], 55)}"


st.title("Potensi Pasar Ekspor Indonesia")
st.caption(f"Sumber: {meta['sumber']} · {years[0]}–{years[-1]} · 5 negara partner · "
           f"{meta['jumlah_hs']} komoditas HS4")
if years[0] > config.YEARS[0] or years[-1] < config.YEARS[-1]:
    st.warning(f"Data yang tampil hanya {years[0]}–{years[-1]}, belum mencakup seluruh periode "
               f"{config.YEARS[0]}–{config.YEARS[-1]}. Jalankan akuisisi API untuk melengkapinya.")

sel = st.sidebar.multiselect("Negara partner", list(config.PARTNERS), default=list(config.PARTNERS))
sel = sel or list(config.PARTNERS)
view = skor[skor.partner.isin(sel)].sort_values("peringkat")

tabs = st.tabs(["Ringkasan", "Tren ekspor", "Potensi ekspor", "Data mining",
                "Rekomendasi", "Uji konsistensi", "Asisten AI", "Data & log"])

with tabs[0]:
    r = d.ringkasan[d.ringkasan.partner.isin(sel)]
    year = st.selectbox("Tahun", years, index=len(years) - 1)
    tot = r.groupby(["year", "trade_flow"]).trade_value.sum().unstack()
    ex, im = tot.loc[year, "Export"], tot.loc[year, "Import"]
    prev = year - 1 if year - 1 in tot.index else None
    c = st.columns(3)
    c[0].metric("Ekspor", usd(ex), f"{ex / tot.loc[prev, 'Export'] - 1:+.1%}" if prev else None)
    c[1].metric("Impor", usd(im), f"{im / tot.loc[prev, 'Import'] - 1:+.1%}" if prev else None,
                delta_color="off")
    c[2].metric("Neraca", usd(ex - im))
    by = r[r.year == year].pivot_table(index="partner", columns="trade_flow", values="trade_value")
    bal = by.Export - by.Import
    st.markdown(f"**Surplus terbesar:** {bal.idxmax()} ({usd(bal.max())}). "
                f"**Neraca terendah:** {bal.idxmin()} ({usd(bal.min())}).")
    left, right = st.columns(2)
    long = tot.reset_index().melt("year", value_name="USD", var_name="Arus")
    left.plotly_chart(px.bar(long, x="year", y="USD", color="Arus", barmode="group",
                             title="Ekspor vs impor per tahun"), width="stretch")
    right.plotly_chart(px.bar(r[r.year == year], x="partner", y="trade_value", color="trade_flow",
                              barmode="group", title=f"Per negara, {year}",
                              labels={"trade_value": "USD", "trade_flow": "Arus"}), width="stretch")

with tabs[1]:
    ex = d.hs[(d.hs.trade_flow == "Export") & d.hs.partner.isin(sel)]
    order = ex.groupby("hs_code").trade_value.sum().sort_values(ascending=False).index.tolist()
    codes = st.multiselect("Produk (diurutkan dari nilai terbesar)", order, default=order[:5],
                           format_func=label)
    if codes:
        s = ex[ex.hs_code.isin(codes)]
        a = s.groupby(["year", "hs_code"], as_index=False).trade_value.sum(min_count=1)
        st.plotly_chart(px.line(a, x="year", y="trade_value", color="hs_code", markers=True,
                                title="Tren ekspor per produk", labels={"trade_value": "USD"}),
                        width="stretch")
        b = s.groupby(["year", "partner"], as_index=False).trade_value.sum(min_count=1)
        st.plotly_chart(px.line(b, x="year", y="trade_value", color="partner", markers=True,
                                title="Tren ekspor produk terpilih per negara",
                                labels={"trade_value": "USD"}), width="stretch")

with tabs[2]:
    w = config.WEIGHTS
    st.markdown("**Skor** = " + " + ".join(f"{v:.0%} {k}" for k, v in w.items()) +
                f". Kandidat: ekspor tahun terakhir ≥ {usd(config.MIN_VALUE_USD)} dan data ≥ "
                f"{config.MIN_COMPLETENESS:.0%}. Nilai, pertumbuhan, konsistensi dinilai sebagai persentil.")
    st.plotly_chart(px.scatter(view, x="cagr", y="nilai_terakhir", color="skor", size="konsistensi",
                               log_y=True, hover_data=["partner", "hs_code", "peringkat"],
                               range_x=[-0.5, 2], title="Nilai vs pertumbuhan (CAGR > 200% di luar grafik)",
                               labels={"nilai_terakhir": "Nilai ekspor (USD)", "cagr": "CAGR"}),
                    width="stretch")
    st.dataframe(view[["peringkat", "partner", "hs_code", "produk", "skor", "nilai_terakhir", "cagr",
                       "konsistensi", "kelengkapan", "pangsa_pasar", "keyakinan"]],
                 hide_index=True, width="stretch")

with tabs[3]:
    ml = meta["ml"]
    st.markdown(f"**K-Means** mengelompokkan {ml['n']} kandidat berdasarkan pola yang mirip. "
                f"k = {ml['k']} (silhouette {ml['silhouette']:.2f}); stabilitas bootstrap ARI "
                f"{ml['ari_bootstrap']:.2f}. Silhouette ini menunjukkan pemisahan yang **lemah**: "
                "gunakan cluster sebagai gambaran tipe pasar, bukan batas tegas.")
    st.plotly_chart(px.scatter(view, x="cagr", y="nilai_rata2", color="nama_cluster", log_y=True,
                               range_x=[-0.5, 2], hover_data=["partner", "hs_code"],
                               labels={"nilai_rata2": "Rata-rata ekspor 2 tahun (USD)", "cagr": "CAGR"}),
                    width="stretch")
    st.dataframe(profil, hide_index=True, width="stretch")
    st.plotly_chart(px.line(kdf, x="k", y="silhouette", markers=True, title="Pemilihan jumlah cluster"),
                    width="stretch")

with tabs[4]:
    n = st.slider("Jumlah rekomendasi", 5, 20, 5)
    for i, r in enumerate(view.head(n).itertuples(), 1):
        with st.expander(f"{i}. {label(r.hs_code)} → {r.partner} · skor {r.skor:.1f} · "
                         f"keyakinan {r.keyakinan}", expanded=i <= 5):
            st.write(r.produk)
            st.write(r.alasan)

with tabs[5]:
    st.dataframe(d.skenario, hide_index=True, width="stretch")
    s2 = meta["skenario2"]
    st.markdown(f"**Skenario 2:** ekspor {s2['tahun']} HS {s2['hs_code']} → {s2['partner']} digandakan; "
                f"peringkat {s2['peringkat_awal']} → {s2['peringkat_baru']}. Diuji satu per satu pada "
                f"{s2['sweep_diuji']} kandidat di luar Top-5: {s2['sweep_masuk_top5']} masuk Top-5.")
    pick = st.selectbox("Top-10 pada skenario", sc_top.skenario.unique())
    st.dataframe(sc_top[sc_top.skenario == pick].drop(columns="skenario"), hide_index=True,
                 width="stretch")

with tabs[6]:
    use_llm = False
    if chatbot.llm_available():
        use_llm = st.toggle("Gunakan LLM (angka tetap diverifikasi)", value=True)
    else:
        st.info("Mode berbasis aturan: jawaban langsung dari hasil hitung. Set LLM_API_KEY dan "
                "LLM_MODEL untuk mengaktifkan LLM.")
    st.caption("Contoh: “mengapa 7501 ke China direkomendasikan?” · “produk prioritas ke Jepang” · "
               "“tren sawit ke India” · “neraca dengan China 2023” · “seberapa bisa dipercaya?”")
    chat = st.session_state.setdefault("chat", [])
    with st.form("tanya", clear_on_submit=True):
        q = st.text_input("Pertanyaan")
        if st.form_submit_button("Kirim") and q:
            chat.append((q, chatbot.respond(q, d, use_llm)))
    for q, res in reversed(chat):
        st.chat_message("user").write(q)
        with st.chat_message("assistant"):
            st.text(res["jawaban"])
            if res["tidak_terverifikasi"]:
                st.warning(f"Angka tidak ditemukan di fakta: {res['tidak_terverifikasi']}")
            if res["mode"] == "LLM":
                with st.expander("Fakta hasil hitung"):
                    st.text(res["fakta"])
            st.caption(f"Mode: {res['mode']}")

with tabs[7]:
    st.markdown(f"{meta['jumlah_baris']:,} baris · {meta['baris_kosong']} nilai kosong · "
                f"diolah {meta['dibuat']}")
    st.download_button("Unduh dataset (csv.gz)",
                       (config.PROCESSED / "dataset_akuisisi.csv.gz").read_bytes(),
                       "dataset_akuisisi.csv.gz")
    st.subheader("Log akuisisi API")
    if logs.empty:
        st.write("Belum ada akuisisi API yang dijalankan pada database ini.")
    else:
        st.dataframe(logs, hide_index=True, width="stretch")
