"""Akuisisi data UN Comtrade lewat API resmi (tanpa fitur download).

  python -m src.acquire_comtrade                 # ambil yang belum berhasil
  python -m src.acquire_comtrade --force         # ambil ulang semuanya
  python -m src.acquire_comtrade --partners China Japan --years 2024 2025

Tanpa kunci : endpoint preview publik (maks. 500 baris/permintaan), daftar HS di data/hs_codes.csv
Dengan kunci: set COMTRADE_API_KEY -> seluruh komoditas HS 4 digit (AG4)
"""
import argparse
import csv
import logging
import os
import sys
import time
import uuid
from datetime import datetime, timezone

import requests
from sqlalchemy import select

from . import config, db

PUBLIC_URL = "https://comtradeapi.un.org/public/v1/preview/C/A/HS"
KEY_URL = "https://comtradeapi.un.org/data/v1/get/C/A/HS"
BATCH = 40
RETRY_STATUS = {429, 500, 502, 503, 504}
log = logging.getLogger("acquisition")


def setup_logging():
    config.LOGS.mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    log.setLevel(logging.INFO)
    if not log.handlers:
        for h in (logging.StreamHandler(),
                  logging.FileHandler(config.LOGS / "acquisition.log", encoding="utf-8")):
            h.setFormatter(fmt)
            log.addHandler(h)


def load_codes() -> dict[str, str]:
    with open(config.DATA / "hs_codes.csv", encoding="utf-8") as f:
        return {r["hs_code"]: r["produk"] for r in csv.DictReader(f)}


def request_json(session, url, params, headers, max_retries=4, sleep=time.sleep):
    """GET dengan retry + exponential backoff. Return (json, jumlah_percobaan)."""
    for attempt in range(1, max_retries + 1):
        try:
            r = session.get(url, params=params, headers=headers, timeout=60)
            if r.status_code in RETRY_STATUS:
                raise requests.HTTPError(f"HTTP {r.status_code}")
            if r.status_code != 200:   # 400/401/403: tidak ada gunanya diulang
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
            body = r.json()
            if body.get("error"):
                raise RuntimeError(f"API error: {body['error']}")
            return body, attempt
        except (requests.RequestException, ValueError) as e:
            if attempt == max_retries:
                raise RuntimeError(f"gagal setelah {attempt} percobaan: {e}") from e
            wait = 2 ** attempt
            log.warning("percobaan %d gagal (%s); tunggu %ss", attempt, e, wait)
            sleep(wait)


def done_chunks(engine) -> set:
    """Potongan yang status TERAKHIR-nya berhasil. EMPTY/FAILED akan dicoba lagi."""
    t = db.acquisition_log
    with engine.connect() as con:
        rows = con.execute(select(t.c.partner, t.c.year, t.c.trade_flow, t.c.hs_codes, t.c.status)
                           .where(t.c.source == config.SOURCE_API).order_by(t.c.id)).all()
    last = {(p, y, f, c): s for p, y, f, c, s in rows}
    return {k for k, s in last.items() if s in ("SUCCESS", "PARTIAL")}


def run(partners, years, force=False, engine=None, session=None, pause=1.5, sleep=time.sleep):
    setup_logging()
    engine = engine or db.get_engine()
    session = session or requests.Session()
    key = os.getenv("COMTRADE_API_KEY")
    labels = load_codes()
    codes = list(labels)
    batches = ["AG4"] if key else [",".join(codes[i:i + BATCH]) for i in range(0, len(codes), BATCH)]
    url = KEY_URL if key else PUBLIC_URL
    headers = {"Ocp-Apim-Subscription-Key": key} if key else {}
    skip = set() if force else done_chunks(engine)
    run_id = uuid.uuid4().hex[:12]
    summary = {"SUCCESS": 0, "PARTIAL": 0, "EMPTY": 0, "FAILED": 0, "SKIPPED": 0}
    log.info("run %s mulai (%s)", run_id, "dengan API key" if key else "preview publik")

    for partner in partners:
        for year in years:
            for flow, flow_name in config.FLOWS.items():
                for batch in batches:
                    tag = f"{partner} {year} {flow_name}"
                    if (partner, year, flow_name, batch) in skip:
                        summary["SKIPPED"] += 1
                        continue
                    params = dict(reporterCode=config.REPORTER_CODE, period=year,
                                  partnerCode=config.PARTNERS[partner][0], flowCode=flow,
                                  cmdCode=batch, partner2Code=0, customsCode="C00", motCode=0,
                                  includeDesc="true")
                    saved, attempts, msg = 0, 0, ""
                    try:
                        body, attempts = request_json(session, url, params, headers, sleep=sleep)
                        data = body.get("data") or []
                        if not key and len(data) >= 500:
                            raise RuntimeError("respons mencapai batas 500 baris (terpotong)")
                        now = datetime.now(timezone.utc)
                        rows = {}
                        for d in data:
                            code = str(d["cmdCode"])
                            if len(code) != 4:
                                continue
                            rows[code] = dict(
                                reporter=config.REPORTER, partner=partner, hs_code=code, year=year,
                                trade_flow=flow_name, source=config.SOURCE_API,
                                produk=d.get("cmdDesc") or labels.get(code, code),
                                trade_value=d.get("primaryValue"), retrieved_at=now)
                        saved = db.upsert(engine, db.trade_data, list(rows.values()))
                        missing = [] if key else sorted(set(batch.split(",")) - set(rows))
                        status = "EMPTY" if not saved else "PARTIAL" if missing else "SUCCESS"
                        if missing:
                            msg = f"tanpa data untuk HS: {','.join(missing)}"
                    except Exception as e:  # satu potongan gagal tidak menghentikan run
                        status, msg = "FAILED", str(e)
                    with engine.begin() as con:
                        con.execute(db.acquisition_log.insert().values(
                            run_id=run_id, source=config.SOURCE_API, partner=partner, year=year,
                            trade_flow=flow_name, hs_codes=batch, status=status, rows_saved=saved,
                            attempts=attempts, message=msg[:2000], logged_at=datetime.now(timezone.utc)))
                    summary[status] += 1
                    log.log(logging.ERROR if status == "FAILED" else logging.INFO,
                            "%s -> %s (%d baris) %s", tag, status, saved, msg[:200])
                    sleep(pause)
    log.info("run %s selesai: %s", run_id, summary)
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--partners", nargs="+", default=list(config.PARTNERS), choices=list(config.PARTNERS))
    ap.add_argument("--years", nargs="+", type=int, default=config.YEARS)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    summary = run(a.partners, a.years, a.force)
    sys.exit(1 if summary["FAILED"] else 0)


if __name__ == "__main__":
    main()
