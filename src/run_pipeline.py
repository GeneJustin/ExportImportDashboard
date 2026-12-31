"""Baca database -> hitung indikator, ML, skenario -> data/processed/*.csv dan tabel hasil_*.

  python -m src.run_pipeline                 # pilih sumber otomatis
  DATA_SOURCE=trademap|comtrade python -m src.run_pipeline
"""
import json
import os
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import select

from . import analysis, config, db


def pick_source(trade: pd.DataFrame) -> str:
    want = os.getenv("DATA_SOURCE", "auto").lower()
    if want == "trademap":
        return config.SOURCE_TM
    if want == "comtrade":
        return config.SOURCE_API
    api = trade[(trade.source == config.SOURCE_API) & (trade.trade_flow == "Export")]
    ok = api.partner.nunique() == len(config.PARTNERS) and api.year.nunique() >= 4
    return config.SOURCE_API if ok else config.SOURCE_TM


def main(engine=None, out=None):
    engine = engine or db.get_engine()
    out = out or config.PROCESSED
    out.mkdir(parents=True, exist_ok=True)
    with engine.connect() as con:
        trade = pd.read_sql(select(db.trade_data), con)
        market = pd.read_sql(select(db.market_data), con)
        logs = pd.read_sql(select(db.acquisition_log), con)
    if trade.empty:
        raise SystemExit("Database kosong. Jalankan load_trademap atau acquire_comtrade dulu.")
    source = pick_source(trade)
    trade = trade[trade.source == source]
    if trade.empty:
        raise SystemExit(f"Tidak ada data dari sumber: {source}")
    if source == config.SOURCE_API:
        market = market.iloc[0:0]   # konteks pasar hanya ada di file Trade Map

    panel = analysis.export_panel(trade)
    scored = analysis.score(panel)
    if len(scored) < 10:
        raise SystemExit("Kandidat kurang dari 10; data belum cukup untuk dianalisis.")
    scored = scored.join(analysis.market_context(market, panel))
    clusters, profile, trials, ml_info = analysis.cluster(scored)
    scored = scored.join(clusters).join(analysis.robustness(scored))
    scored = analysis.add_confidence(scored, panel)
    scored["alasan"] = [analysis.reason(r, list(panel.columns)) for r in scored.reset_index().to_dict("records")]
    labels = trade.sort_values("year").groupby("hs_code").produk.last()
    scored["produk"] = scored.index.get_level_values("hs_code").map(labels)
    sc_sum, sc_top, sc_detail = analysis.scenarios(panel, analysis.score(panel))
    for d in (sc_top,):
        d["produk"] = d.hs_code.map(labels)
    sc_detail["produk"] = labels[sc_detail["hs_code"]]

    summary = (trade.groupby(["partner", "year", "trade_flow"], as_index=False)
               .trade_value.sum(min_count=1))
    yearly_hs = trade[["partner", "hs_code", "produk", "year", "trade_flow", "trade_value"]]

    tables = {
        "ringkasan": summary, "perdagangan_hs": yearly_hs, "skor": scored.reset_index(),
        "cluster_profil": profile, "cluster_k": trials, "skenario_ringkas": sc_sum,
        "skenario_top10": sc_top,
    }
    for name, df in tables.items():
        df.to_csv(out / f"{name}.csv", index=False)
        df.to_sql(f"hasil_{name}", engine, if_exists="replace", index=False)
    logs.to_csv(out / "log_akuisisi.csv", index=False)
    cols = ["reporter", "partner", "hs_code", "produk", "year", "trade_flow", "trade_value",
            "source", "retrieved_at"]
    trade[cols].to_csv(out / "dataset_akuisisi.csv.gz", index=False)

    meta = dict(sumber=source, tahun=[int(y) for y in panel.columns],
                jumlah_baris=int(len(trade)), jumlah_hs=int(trade.hs_code.nunique()),
                baris_kosong=int(trade.trade_value.isna().sum()), kandidat=int(len(scored)),
                dibuat=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                ml=ml_info, skenario2=sc_detail)
    (out / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Sumber: {source} | tahun {meta['tahun']} | {meta['jumlah_baris']} baris | "
          f"{meta['kandidat']} kandidat")
    print(scored.head(10)[["produk", "nilai_terakhir", "cagr", "konsistensi", "skor", "frekuensi_top5"]]
          .to_string())


if __name__ == "__main__":
    main()
