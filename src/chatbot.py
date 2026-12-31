"""Asisten AI: (1) mesin berbasis aturan yang menjawab dari tabel hasil hitung,
(2) opsional LLM yang hanya boleh memakai fakta dari (1); angkanya diverifikasi ulang."""
import json
import os
import re

import pandas as pd
import requests

from . import config
from .analysis import usd

PARTNER_ALIAS = {
    "China": ["china", "cina", "tiongkok"], "Japan": ["japan", "jepang"], "India": ["india"],
    "United States": ["united states", "amerika", "usa", "as"], "South Korea": ["korea", "korsel"],
}
PRODUCT_ALIAS = {
    "batu bara": "2701", "batubara": "2701", "lignit": "2702", "kokas": "2704", "sawit": "1511",
    "cpo": "1511", "feronikel": "7202", "ferro": "7202", "nikel matte": "7501", "tembaga": "2603",
    "semikonduktor": "8541", "baterai": "8507", "aki": "8507", "karet": "4001", "kopi": "0901",
    "udang": "0306", "alas kaki": "6403", "sepatu": "6403", "stainless": "7219", "gas": "2711",
}
HELP = ("Saya bisa menjawab: rekomendasi (mis. 'produk prioritas ke Jepang'), alasan "
        "('mengapa 7501 ke China direkomendasikan?'), tren ('tren sawit ke India'), total ekspor/impor "
        "dan neraca, serta keandalan hasil ('seberapa bisa dipercaya?').")


class Data:
    def __init__(self, folder=None):
        folder = folder or config.PROCESSED
        read = lambda n: pd.read_csv(folder / f"{n}.csv", dtype={"hs_code": str})
        self.skor = read("skor")
        self.hs = read("perdagangan_hs")
        self.ringkasan = read("ringkasan")
        self.skenario = read("skenario_ringkas")
        self.meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        self.years = self.meta["tahun"]
        self.labels = dict(zip(self.hs.hs_code, self.hs.produk))


def find_partner(q: str):
    return next((p for p, a in PARTNER_ALIAS.items()
                 if any(re.search(rf"\b{x}\b", q) for x in a if x != "as")
                 or (p == "United States" and re.search(r"\bke as\b|\bdari as\b", q))), None)


def find_hs(q: str, d: Data):
    for m in re.findall(r"\b\d{4}\b", q):
        if m in d.labels and not (2015 <= int(m) <= 2035):
            return m
    for word, code in sorted(PRODUCT_ALIAS.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{word}\b", q) and code in d.labels:
            return code
    return None


def short(label: str, n: int = 60) -> str:
    return label if len(label) <= n else label[:n].rstrip() + "…"


def answer(question: str, d: Data) -> str:
    q = question.lower()
    partner, hs = find_partner(q), find_hs(q, d)
    ym = [int(y) for y in re.findall(r"\b(20\d\d)\b", q)]
    year = ym[0] if ym else d.years[-1]
    if ym and year not in d.years:
        return f"Data {year} tidak tersedia. Cakupan data: {d.years[0]}–{d.years[-1]}."

    if re.search(r"percaya|andal|skenario|keyakinan|keterbatasan|akurat", q):
        lines = [f"- {r.skenario}: {r.top5_tetap}/5 Top-5 tetap, korelasi peringkat {r.spearman}"
                 for r in d.skenario.iloc[1:].itertuples()]
        return ("Hasil uji konsistensi:\n" + "\n".join(lines) +
                "\nSkor adalah alat penyaringan awal, bukan kepastian peluang ekspor.")

    if hs and re.search(r"mengapa|kenapa|alasan|rekomendasi|direkomendasikan|prioritas|layak", q):
        s = d.skor[d.skor.hs_code == hs]
        if partner:
            s = s[s.partner == partner]
        if s.empty:
            return (f"HS {hs} {'ke ' + partner if partner else ''} tidak masuk kandidat: nilai ekspor tahun "
                    f"terakhir di bawah {usd(config.MIN_VALUE_USD)} atau data kurang lengkap.")
        r = s.sort_values("peringkat").iloc[0]
        head = f"HS {hs} ({short(r.produk)}) ke {r.partner}. "
        if r.peringkat > 10:
            head += "Kombinasi ini TIDAK termasuk 10 prioritas utama. "
        return head + r.alasan

    if re.search(r"neraca|total|impor|berapa.*ekspor|ekspor.*berapa", q) and not hs:
        s = d.ringkasan[d.ringkasan.year == year]
        if partner:
            s = s[s.partner == partner]
        t = s.groupby("trade_flow").trade_value.sum()
        ex, im = t.get("Export", float("nan")), t.get("Import", float("nan"))
        who = partner or "kelima negara partner"
        return (f"{year}, Indonesia dengan {who}: ekspor {usd(ex)}, impor {usd(im)}, "
                f"neraca {usd(ex - im)} (ekspor − impor, cakupan dataset).")

    if hs and re.search(r"tren|nilai|ekspor|impor|pertumbuhan|berapa", q):
        flow = "Import" if "impor" in q else "Export"
        s = d.hs[(d.hs.hs_code == hs) & (d.hs.trade_flow == flow)]
        if partner:
            s = s[s.partner == partner]
        t = s.groupby("year").trade_value.sum(min_count=1)
        series = "; ".join(f"{y}: {usd(v)}" for y, v in t.items())
        return (f"{'Ekspor' if flow == 'Export' else 'Impor'} HS {hs} ({short(d.labels[hs])}) "
                f"{partner or '(5 partner)'} — {series}.")

    if re.search(r"rekomendasi|prioritas|potensi|terbaik|top|unggul", q) or partner:
        s = d.skor[d.skor.partner == partner] if partner else d.skor
        lines = [f"{i}. HS {r.hs_code} {short(r.produk, 45)} → {r.partner}: skor {r.skor:.1f}, "
                 f"ekspor {usd(r.nilai_terakhir)}, CAGR {r.cagr:+.1%}, keyakinan {r.keyakinan}"
                 for i, r in enumerate(s.sort_values("peringkat").head(5).itertuples(), 1)]
        return "Prioritas menurut skor:\n" + "\n".join(lines)
    return HELP


# ---------- LLM opsional ----------
def llm_available() -> bool:
    return bool(os.getenv("LLM_API_KEY") and os.getenv("LLM_MODEL"))


def _numbers(text: str) -> list[float]:
    out = []
    for tok in re.findall(r"\d[\d.,]*", text):
        tok = tok.rstrip(".,")
        if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", tok):      # format Indonesia
            tok = tok.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d+,\d{1,2}", tok):
            tok = tok.replace(",", ".")
        else:
            tok = tok.replace(",", "")
        try:
            out.append(float(tok))
        except ValueError:
            pass
    return out


def unverified_numbers(reply: str, facts: str) -> list[float]:
    """Angka pada jawaban LLM yang tidak ada di fakta (toleransi pembulatan 0,5%).
    Keterbatasan: tidak mendeteksi angka benar yang ditempelkan ke produk yang salah."""
    known = _numbers(facts)
    return [x for x in _numbers(reply)
            if x > 10 and not any(abs(x - k) <= max(abs(k) * 0.005, 0.05) for k in known)]


def ask_llm(question: str, facts: str) -> str:
    """API kompatibel OpenAI (OpenAI, Gemini, Groq, OpenRouter, Ollama, Anthropic)."""
    base = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    system = ("Anda asisten analisis perdagangan. Jawab dalam bahasa Indonesia, HANYA berdasarkan FAKTA. "
              "Jangan menghitung atau menambah angka baru. Jika fakta tidak cukup, katakan tidak tahu.")
    r = requests.post(
        f"{base}/chat/completions", timeout=60,
        headers={"Authorization": f"Bearer {os.environ['LLM_API_KEY']}"},
        json={"model": os.environ["LLM_MODEL"], "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": f"FAKTA:\n{facts}\n\nPERTANYAAN: {question}"}]})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def respond(question: str, d: Data, use_llm: bool = False) -> dict:
    facts = answer(question, d)
    if not (use_llm and llm_available()) or facts == HELP:
        return dict(jawaban=facts, fakta=facts, mode="aturan", tidak_terverifikasi=[])
    try:
        reply = ask_llm(question, facts)
    except Exception as e:
        return dict(jawaban=facts, fakta=facts, mode=f"aturan (LLM gagal: {type(e).__name__})",
                    tidak_terverifikasi=[])
    return dict(jawaban=reply, fakta=facts, mode="LLM",
                tidak_terverifikasi=unverified_numbers(reply, facts + " " + question))
