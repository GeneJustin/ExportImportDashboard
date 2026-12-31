"""ETL file Trade Map (.xls) yang disediakan -> tabel trade_data & market_data.

Susunan 12 kolom nilai (ribu USD), masing-masing 4 tahun 2021-2024:
  blok 1: perdagangan Indonesia <-> partner
  blok 2: ekspor  -> impor partner dari dunia | impor -> ekspor partner ke dunia
  blok 3: ekspor/impor Indonesia ke/dari dunia
"""
import re
from datetime import datetime, timezone

import pandas as pd

from . import config, db

RAW = config.DATA / "raw" / "trademap"


def parse_file(path, partner: str, flow: str):
    df = pd.read_excel(path, engine="xlrd", dtype={0: str})
    years = [int(re.search(r"\d{4}", str(c)).group()) for c in df.columns[2:6]]
    if df.shape[1] != 14 or years != sorted(years):
        raise ValueError(f"Struktur file tidak sesuai: {path.name}")
    codes = df.iloc[:, 0].str.strip().str.lstrip("'")
    if not codes.str.fullmatch(r"\d{4}").all():
        raise ValueError(f"Kode HS tidak valid di {path.name}")
    if codes.duplicated().any():
        raise ValueError(f"Kode HS ganda di {path.name}")
    values = df.iloc[:, 2:14].apply(pd.to_numeric, errors="coerce") * 1000  # -> USD
    now = datetime.now(timezone.utc)
    trade, market = [], []
    for i, (code, label) in enumerate(zip(codes, df.iloc[:, 1])):
        row = values.iloc[i].tolist()
        row = [None if pd.isna(v) else float(v) for v in row]
        for j, year in enumerate(years):
            trade.append(dict(reporter=config.REPORTER, partner=partner, hs_code=code, year=year,
                              trade_flow=config.FLOWS[flow], source=config.SOURCE_TM,
                              produk=str(label).strip(), trade_value=row[j], retrieved_at=now))
            market.append(dict(partner=partner, hs_code=code, year=year, trade_flow=config.FLOWS[flow],
                               partner_world_value=row[4 + j], indonesia_world_value=row[8 + j]))
    return trade, market


def main(engine=None):
    engine = engine or db.get_engine()
    total = 0
    for partner, (_, fname) in config.PARTNERS.items():
        for flow, folder in (("X", "export"), ("M", "import")):
            path = RAW / folder / f"{fname}_{folder}_clean.xls"
            if not path.exists():
                print(f"[LEWATI] {path} tidak ada")
                continue
            trade, market = parse_file(path, partner, flow)
            total += db.upsert(engine, db.trade_data, trade)
            db.upsert(engine, db.market_data, market)
            print(f"[OK] {path.name}: {len(trade)} baris")
    print(f"Total baris diproses: {total}")


if __name__ == "__main__":
    main()
