"""Skor potensi ekspor, clustering, dan uji konsistensi."""
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score
from sklearn.preprocessing import StandardScaler

from . import config

KEY = ["partner", "hs_code"]


def export_panel(trade: pd.DataFrame) -> pd.DataFrame:
    """Matriks (partner, hs) x tahun berisi nilai ekspor USD; NaN = tidak ada data."""
    ex = trade[trade.trade_flow == "Export"]
    panel = ex.pivot_table(index=KEY, columns="year", values="trade_value",
                           aggfunc=lambda s: s.sum(min_count=1), dropna=False)
    return panel.dropna(how="all").sort_index(axis=1)


def features(panel: pd.DataFrame) -> pd.DataFrame:
    years = list(panel.columns)
    v = panel.to_numpy(dtype=float)
    out = []
    for row in v:
        pos = [(y, x) for y, x in zip(years, row) if np.isfinite(x) and x > 0]
        cagr = np.nan
        if len(pos) >= 2:
            (y0, x0), (y1, x1) = pos[0], pos[-1]
            cagr = (x1 / x0) ** (1 / (y1 - y0)) - 1
        yoy = [b / a - 1 for a, b in zip(row[:-1], row[1:]) if np.isfinite(a) and np.isfinite(b) and a > 0]
        yoy = np.clip(yoy, -1, 2)
        share_up = float(np.mean(yoy > 0)) if len(yoy) else 0.0
        vol = float(np.std(yoy)) if len(yoy) >= 2 else 1.0
        recent = row[-2:][np.isfinite(row[-2:])]
        out.append(dict(
            nilai_terakhir=row[-1], nilai_rata2=recent.mean() if len(recent) else 0.0,
            cagr=cagr, proporsi_naik=share_up, volatilitas=vol,
            konsistensi=0.5 * share_up + 0.5 / (1 + vol),
            kelengkapan=len(pos) / len(years)))
    return pd.DataFrame(out, index=panel.index)


def score(panel: pd.DataFrame, weights: dict | None = None) -> pd.DataFrame:
    return score_features(features(panel), weights)


def score_features(f: pd.DataFrame, weights: dict | None = None) -> pd.DataFrame:
    weights = weights or config.WEIGHTS
    f = f[(f.nilai_terakhir >= config.MIN_VALUE_USD)
          & (f.kelengkapan >= config.MIN_COMPLETENESS)
          & ~f.index.get_level_values("hs_code").isin(config.EXCLUDE_HS)].copy()
    f["s_nilai"] = f.nilai_rata2.rank(pct=True)
    f["s_pertumbuhan"] = f.cagr.clip(-0.5, 1.0).rank(pct=True)
    f["s_konsistensi"] = f.konsistensi.rank(pct=True)
    f["s_kelengkapan"] = f.kelengkapan
    total = sum(weights.values())
    f["skor"] = sum(f[f"s_{k}"] * w for k, w in weights.items()) / total * 100
    f = f.sort_values(["skor", "nilai_rata2"], ascending=False)
    f["peringkat"] = np.arange(1, len(f) + 1)
    return f


def market_context(market: pd.DataFrame, panel: pd.DataFrame) -> pd.DataFrame:
    """Pangsa Indonesia di pasar partner & pertumbuhan permintaan partner."""
    m = market[market.trade_flow == "Export"]
    if m.empty:
        return pd.DataFrame(index=panel.index, columns=["pangsa_pasar", "cagr_permintaan"], dtype=float)
    world = m.pivot_table(index=KEY, columns="year", values="partner_world_value").reindex(
        index=panel.index, columns=panel.columns)
    last, first = world.iloc[:, -1], world.iloc[:, 0]
    n = panel.columns[-1] - panel.columns[0]
    return pd.DataFrame({
        "pangsa_pasar": (panel.iloc[:, -1] / last.where(last > 0)).clip(upper=1),
        "cagr_permintaan": (last.where(last > 0) / first.where(first > 0)) ** (1 / max(n, 1)) - 1,
    }, index=panel.index)


def cluster(scored: pd.DataFrame, seed: int = 42):
    """K-Means pada kandidat. k dipilih lewat silhouette; stabilitas diuji dengan bootstrap."""
    cols = ["log_nilai", "cagr", "konsistensi", "volatilitas", "pangsa_pasar", "cagr_permintaan"]
    d = scored.copy()
    d["log_nilai"] = np.log10(d.nilai_rata2)
    cols = [c for c in cols if c in d and d[c].notna().any()]
    x = d[cols].astype(float)
    x = x.fillna(x.median()).clip(x.quantile(0.02), x.quantile(0.98), axis=1)  # redam outlier
    z = StandardScaler().fit_transform(x)

    trials = []
    for k in range(3, 7):
        lab = KMeans(k, n_init=20, random_state=seed).fit_predict(z)
        trials.append(dict(k=k, silhouette=float(silhouette_score(z, lab)),
                           ukuran_terkecil=int(np.bincount(lab).min())))
    trials = pd.DataFrame(trials)
    best = int(trials.loc[trials.silhouette.idxmax(), "k"])
    model = KMeans(best, n_init=20, random_state=seed).fit(z)

    rng = np.random.default_rng(seed)
    ari = []
    for _ in range(30):
        idx = rng.integers(0, len(z), len(z))
        m = KMeans(best, n_init=10, random_state=seed).fit(z[idx])
        ari.append(adjusted_rand_score(model.labels_, m.predict(z)))

    d["cluster"] = model.labels_
    profile = d.groupby("cluster").agg(
        anggota=("skor", "size"), nilai_median=("nilai_rata2", "median"), cagr_median=("cagr", "median"),
        konsistensi_median=("konsistensi", "median"), volatilitas_median=("volatilitas", "median"),
        pangsa_median=("pangsa_pasar", "median"), permintaan_median=("cagr_permintaan", "median"),
        skor_median=("skor", "median"))
    names = {}
    for c, r in profile.iterrows():
        size = "besar" if r.nilai_median >= d.nilai_rata2.median() else "kecil"
        g = ("tumbuh cepat" if r.cagr_median > 0.15 else "tumbuh moderat" if r.cagr_median > 0.0 else "menurun")
        stab = "stabil" if r.volatilitas_median <= d.volatilitas.median() else "fluktuatif"
        names[c] = f"C{c + 1}: nilai {size}, {g}, {stab}"
    profile["nama_cluster"] = pd.Series(names)
    d["nama_cluster"] = d.cluster.map(names)
    info = dict(k=best, silhouette=float(trials.silhouette.max()), ari_bootstrap=float(np.mean(ari)),
                fitur=cols, n=len(d))
    return d[["cluster", "nama_cluster"]], profile.reset_index(), trials, info


# ---------- Uji konsistensi ----------
def compare(base: pd.DataFrame, new: pd.DataFrame, name: str) -> dict:
    common = base.index.intersection(new.index)
    rho = base.loc[common, "skor"].rank().corr(new.loc[common, "skor"].rank())
    return dict(skenario=name,
                top5_tetap=len(set(base.index[:5]) & set(new.index[:5])),
                top10_tetap=len(set(base.index[:10]) & set(new.index[:10])),
                spearman=round(float(rho), 3), kandidat=len(new))


def scenarios(panel: pd.DataFrame, base: pd.DataFrame, target_rank: int = 15):
    rows, tops = [], []

    def add(name, new):
        rows.append(compare(base, new, name))
        for pos, idx in enumerate(new.index[:10], 1):
            tops.append(dict(skenario=name, peringkat=pos, partner=idx[0], hs_code=idx[1],
                             skor=round(float(new.loc[idx, "skor"]), 2),
                             peringkat_awal=int(base.peringkat.get(idx, -1))))

    add("Dasar", base)
    last = panel.columns[-1]
    add(f"1. Tahun {last} tidak tersedia", score(panel.drop(columns=last)))

    target = base.index[min(target_rank, len(base)) - 1]
    bumped = panel.copy()
    bumped.loc[target, last] *= 2
    after = score(bumped)
    add("2. Satu nilai ekspor naik 100%", after)
    detail = dict(partner=target[0], hs_code=target[1], tahun=int(last),
                  nilai_awal=float(panel.loc[target, last]),
                  peringkat_awal=int(base.loc[target, "peringkat"]), skor_awal=float(base.loc[target, "skor"]),
                  peringkat_baru=int(after.loc[target, "peringkat"]), skor_baru=float(after.loc[target, "skor"]))

    for k in config.WEIGHTS:
        add(f"3. Tanpa indikator {k}", score(panel, {a: b for a, b in config.WEIGHTS.items() if a != k}))

    # Sweep skenario 2: gandakan tiap kandidat di luar Top-5 satu per satu
    entered = 0
    others = base.index[5:]
    feats = features(panel)
    for idx in others:
        f = feats.copy()
        row = panel.loc[[idx]].copy()
        row[last] *= 2
        f.loc[[idx]] = features(row)   # hanya baris yang berubah yang dihitung ulang
        entered += idx in score_features(f).index[:5]
    detail.update(sweep_diuji=len(others), sweep_masuk_top5=int(entered))
    return pd.DataFrame(rows), pd.DataFrame(tops), detail


def robustness(base: pd.DataFrame, n: int = 2000, seed: int = 7) -> pd.Series:
    """Monte Carlo bobot: seberapa sering tiap kandidat masuk Top-5."""
    rng = np.random.default_rng(seed)
    w0 = np.array(list(config.WEIGHTS.values()))
    s = base[[f"s_{k}" for k in config.WEIGHTS]].to_numpy()
    w = rng.dirichlet(w0 * 20, size=n)
    top = np.argsort(-(s @ w.T), axis=0, kind="stable")[:5]
    freq = np.bincount(top.ravel(), minlength=len(base)) / n
    return pd.Series(freq, index=base.index, name="frekuensi_top5")


# ---------- Rekomendasi & alasan ----------
def add_confidence(scored: pd.DataFrame, panel: pd.DataFrame) -> pd.DataFrame:
    """Tingkat keyakinan dari dua uji: tanpa tahun terakhir dan perubahan bobot."""
    d = scored.copy()
    old = score(panel.drop(columns=panel.columns[-1]))
    d["peringkat_tanpa_tahun_akhir"] = old.peringkat.reindex(d.index)
    tahan = d.peringkat_tanpa_tahun_akhir <= 10
    bobot = d.frekuensi_top5 >= 0.5
    d["keyakinan"] = np.select([tahan & bobot, tahan | bobot], ["Tinggi", "Sedang"], "Rendah")
    first = panel.iloc[:, 0].reindex(d.index)
    d["basis_rendah"] = ~(first >= config.MIN_VALUE_USD)
    return d


def usd(x) -> str:
    if x is None or not np.isfinite(x):
        return "tidak tersedia"
    if abs(x) >= 1e9:
        return f"US$ {x / 1e9:,.2f} miliar"
    return f"US$ {x / 1e6:,.1f} juta"


def reason(r, years) -> str:
    """Alasan rekomendasi, seluruhnya diturunkan dari angka hasil hitung."""
    parts = [
        f"Peringkat {int(r['peringkat'])} dengan skor {r['skor']:.1f}/100.",
        f"Nilai ekspor {years[-1]}: {usd(r['nilai_terakhir'])}.",
        f"Pertumbuhan rata-rata (CAGR) {r['cagr']:+.1%} per tahun sejak {years[0]}.",
        f"Naik pada {r['proporsi_naik']:.0%} pergantian tahun (volatilitas {r['volatilitas']:.2f}).",
        f"Data terisi {r['kelengkapan']:.0%}.",
    ]
    if pd.notna(r.get("pangsa_pasar")):
        parts.append(f"Pangsa Indonesia {r['pangsa_pasar']:.1%} dari impor partner; "
                     f"impor partner atas produk ini tumbuh {r['cagr_permintaan']:+.1%} per tahun.")
    old = r.get("peringkat_tanpa_tahun_akhir")
    old = f"peringkat {int(old)}" if pd.notna(old) else "tidak lolos ambang"
    parts.append(f"Keyakinan {r['keyakinan']}: tanpa data {years[-1]} menjadi {old}; "
                 f"masuk Top-5 pada {r['frekuensi_top5']:.0%} variasi bobot.")
    if r["basis_rendah"]:
        parts.append(f"Perhatian: nilai {years[0]} masih di bawah {usd(config.MIN_VALUE_USD)}, "
                     "sehingga CAGR terlihat sangat besar (basis rendah).")
    code = r.get("hs_code")
    if code in config.POLICY_NOTES:
        parts.append("KEBIJAKAN: " + config.POLICY_NOTES[code])
    return " ".join(parts)
