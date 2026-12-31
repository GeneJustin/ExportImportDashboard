"""Skema database dan upsert idempoten (SQLite atau PostgreSQL)."""
from sqlalchemy import (Column, DateTime, Float, Integer, MetaData, String, Table,
                        create_engine)
from . import config

meta = MetaData()

trade_data = Table(
    "trade_data", meta,
    Column("reporter", String(60), primary_key=True),
    Column("partner", String(60), primary_key=True),
    Column("hs_code", String(6), primary_key=True),
    Column("year", Integer, primary_key=True),
    Column("trade_flow", String(6), primary_key=True),
    Column("source", String(60), primary_key=True),
    Column("produk", String(500)),
    Column("trade_value", Float),              # USD; NULL = data tidak tersedia
    Column("retrieved_at", DateTime(timezone=True), nullable=False),
)

# Konteks pasar (hanya tersedia pada file Trade Map), USD
market_data = Table(
    "market_data", meta,
    Column("partner", String(60), primary_key=True),
    Column("hs_code", String(6), primary_key=True),
    Column("year", Integer, primary_key=True),
    Column("trade_flow", String(6), primary_key=True),
    Column("partner_world_value", Float),      # impor/ekspor partner dari/ke dunia
    Column("indonesia_world_value", Float),    # ekspor/impor Indonesia ke/dari dunia
)

acquisition_log = Table(
    "acquisition_log", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String(40)),
    Column("source", String(60)),
    Column("partner", String(60)),
    Column("year", Integer),
    Column("trade_flow", String(6)),
    Column("hs_codes", String(2000)),
    Column("status", String(10)),              # SUCCESS / PARTIAL / EMPTY / FAILED
    Column("rows_saved", Integer),
    Column("attempts", Integer),
    Column("message", String(2000)),
    Column("logged_at", DateTime(timezone=True)),
)


def get_engine(url: str | None = None):
    url = url or config.DATABASE_URL
    if url.startswith("sqlite:///"):
        config.DATA.mkdir(exist_ok=True)
    engine = create_engine(url)
    meta.create_all(engine)
    return engine


def upsert(engine, table, rows: list[dict], chunk: int = 500) -> int:
    """Insert, atau update bila primary key sudah ada -> aman dijalankan ulang."""
    if not rows:
        return 0
    if engine.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    keys = [c.name for c in table.primary_key]
    with engine.begin() as con:
        for i in range(0, len(rows), chunk):
            stmt = insert(table).values(rows[i:i + chunk])
            stmt = stmt.on_conflict_do_update(
                index_elements=keys,
                set_={c.name: stmt.excluded[c.name] for c in table.columns if c.name not in keys})
            con.execute(stmt)
    return len(rows)
