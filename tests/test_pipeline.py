import pandas as pd
import pytest
from sqlalchemy import func, select

from src import acquire_comtrade as acq
from src import analysis, chatbot, config, db


class Resp:
    def __init__(self, status, body=None):
        self.status_code, self._body, self.text = status, body, ""

    def json(self):
        return self._body


class FakeAPI:
    """Tiruan format respons Comtrade. fail = set (partnerCode, year) yang selalu HTTP 500."""
    def __init__(self, fail=()):
        self.fail, self.calls = set(fail), 0

    def get(self, url, params, headers, timeout):
        self.calls += 1
        if (params["partnerCode"], params["period"]) in self.fail:
            return Resp(500)
        return Resp(200, {"error": "", "data": [
            {"cmdCode": c, "cmdDesc": "x", "primaryValue": 1000.0} for c in params["cmdCode"].split(",")]})


@pytest.fixture
def engine(tmp_path, monkeypatch):
    monkeypatch.delenv("COMTRADE_API_KEY", raising=False)
    monkeypatch.setattr(config, "LOGS", tmp_path)
    return db.get_engine(f"sqlite:///{tmp_path / 't.db'}")


def count(engine):
    with engine.connect() as c:
        return c.execute(select(func.count()).select_from(db.trade_data)).scalar()


def test_idempotent_and_resume(engine):
    kw = dict(partners=["China", "Japan"], years=[2024], engine=engine, pause=0, sleep=lambda s: None)
    api = FakeAPI(fail={(392, 2024)})
    first = acq.run(session=api, **kw)
    assert first["SUCCESS"] == 2 and first["FAILED"] == 2
    n = count(engine)
    assert n == 80
    retry = FakeAPI()
    second = acq.run(session=retry, **kw)          # hanya yang gagal yang diambil
    assert retry.calls == 2 and second["SKIPPED"] == 2 and count(engine) == 160
    acq.run(session=FakeAPI(), force=True, **kw)   # ambil ulang semua: tidak ada duplikasi
    assert count(engine) == 160


def panel():
    idx = pd.MultiIndex.from_tuples([("China", f"{i:04d}") for i in range(101, 121)],
                                    names=["partner", "hs_code"])
    return pd.DataFrame([[20e6 + i * 1e6 * t for t in range(4)] for i in range(20)],
                        index=idx, columns=[2021, 2022, 2023, 2024])


def test_scoring():
    s = analysis.score(panel())
    assert s.skor.between(0, 100).all() and list(s.peringkat) == list(range(1, 21))
    assert s.index[0][1] == "0120"                 # nilai & pertumbuhan tertinggi


def test_features_hand_calculation():
    p = pd.DataFrame([[100.0, 200.0, float("nan"), 400.0]], columns=[2021, 2022, 2023, 2024])
    f = analysis.features(p).iloc[0]
    assert f.cagr == pytest.approx(4 ** (1 / 3) - 1) and f.kelengkapan == 0.75


def test_chatbot_and_number_check():
    if not (config.PROCESSED / "meta.json").exists():
        pytest.skip("jalankan pipeline dulu")
    d = chatbot.Data()
    assert "Data 2019 tidak tersedia" in chatbot.answer("total ekspor 2019", d)
    top = d.skor.sort_values("peringkat").iloc[0]
    a = chatbot.answer(f"mengapa {top.hs_code} ke {top.partner} direkomendasikan?", d)
    assert f"{top.skor:.1f}" in a
    assert chatbot.unverified_numbers("skor 99,9", "skor 50.0") == [99.9]
