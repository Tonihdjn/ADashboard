"""Builds the test sets for the two LLM-judge metrics from the gold data in Supabase:

  evals/data/answer_relevance.jsonl  (Standard and Deep Dive)
  evals/data/completeness.jsonl      (Multi Task)

Reference numbers are computed here, never typed by hand, from the same tables the agent reads:
the gold sales frame (Gen BI), dim_produk, dim_pelanggan and gold_target_vs_aktual (db_rag).
The CSVs in data/ are dirty on purpose (duplicate receipt lines), so they are not the reference.
Rerun after a new upload: `python evals/build_judge_sets.py`. SOP references are quoted from
data/sop/*.pdf and are checked against the extracted PDF text.
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "data"
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from backend import db  # noqa: E402
from pipelines import sales as sales_pipeline  # noqa: E402
from pipelines import select_all  # noqa: E402

sales = sales_pipeline.load_gold()  # the frame Gen BI answers from
with db._use(None) as http:
    products = pd.DataFrame(select_all(http, "dim_produk", {"select": "*"})).rename(
        columns={"nama_produk": "Nama Produk", "harga_list": "Harga List", "hpp": "HPP"}
    )
    targets_db = pd.DataFrame(select_all(http, "gold_target_vs_aktual", {"select": "*"}))
    customers = pd.DataFrame(select_all(http, "dim_pelanggan", {"select": "*"}))
targets = pd.DataFrame(
    {
        "Periode": targets_db["periode"].str[:7],
        "Kategori": targets_db["kategori"],
        "Nama Produk": targets_db["nama_produk"],
        "Target Omset": targets_db["target_omset"],
        "Aktual Omset": targets_db["aktual_omset"],
    }
)
sales["ts"] = pd.to_datetime(sales["Tanggal & Waktu"])
sales["total"] = sales["Total_harga"]
sales["bulan"] = sales["ts"].dt.strftime("%Y-%m")
LAST_MONTH = sales["bulan"].max()


def rp(n) -> str:
    return "Rp " + f"{round(n):,}".replace(",", ".")


def pct(x) -> str:
    return f"{x:.1f}".replace(".", ",") + "%"


def month(m: str) -> pd.DataFrame:
    return sales[sales["bulan"] == m]


def receipts(df) -> int:
    return df["ID Struk"].nunique()


def top(series: pd.Series, n: int) -> list[str]:
    return [f"{k} ({v})" for k, v in series.sort_values(ascending=False).head(n).items()]


# ---- reference facts ------------------------------------------------------------------
mar = month("2026-03")
omset_mar = mar["total"].sum()
monthly = sales.groupby("bulan")["total"].sum()
qty_by_product = sales.groupby("Nama Produk")["Jumlah Produk"].sum()
omset_by_cat = sales.groupby("Kategori")["total"].sum().sort_values(ascending=False)
pay = sales.groupby("Metode Pembayaran")["ID Struk"].nunique().sort_values(ascending=False)
receipt_total = sales.groupby("ID Struk")["total"].sum()
by_customer = sales.groupby("Nama Pelanggan")["total"].sum().sort_values(ascending=False)
best_customer = by_customer.index[0]
first_receipt = sales[sales["ID Struk"] == "INV-202603-0001"]
matcha = products[products["Nama Produk"] == "Matcha Latte"].iloc[0]
by_type = sales.groupby("Tipe Penjualan")["total"].sum().sort_values(ascending=False)


def target_row(period: str, category: str) -> float:
    t = targets[(targets["Periode"] == period) & (targets["Kategori"] == category) & targets["Nama Produk"].isna()]
    return float(t["Target Omset"].iloc[0])


def achievement(period: str, category: str) -> tuple[float, float, float]:
    actual = month(period).query("Kategori == @category")["total"].sum()
    target = target_row(period, category)
    return actual, target, actual / target * 100


jan_min = achievement("2026-01", "Minuman")
gap = []
for period in sorted(sales["bulan"].unique()):
    for cat in ("Makanan", "Minuman", "Snack", "Dessert"):
        try:
            a, t, p = achievement(period, cat)
            gap.append((p, period, cat, a, t))
        except IndexError:
            pass  # no target row for that month and category
worst = min(gap)
mar_gap = sorted((achievement("2026-03", c)[2], c) for c in ("Makanan", "Minuman", "Snack", "Dessert"))

weekday = sales.groupby(sales["ts"].dt.day_name())["total"].sum().sort_values(ascending=False)
hour = sales.groupby(sales["ts"].dt.hour)["total"].sum().sort_values(ascending=False)
visits = sales.groupby("Nama Pelanggan")["ID Struk"].nunique()
margins = ((products["Harga List"] - products["HPP"]) / products["Harga List"] * 100).round(1)
low_sellers = qty_by_product.sort_values().head(3)
hpp_top = products.sort_values("HPP", ascending=False).iloc[0]
aug = month("2026-08")
days_aug = aug["ts"].dt.date.nunique()

SOP = {
    "cash_diff": "Selisih kas di atas IDR 50.000 harus dilaporkan ke Supervisor pada hari yang sama (SOP-01 bagian 6).",
    "croissant": "Croissant dan makanan siap saji disimpan tertutup dan paling lama 2 hari setelah dipanggang (SOP-02 bagian 3).",
    "refund": "Refund setelah produk diproses harus disetujui Supervisor dan dicatat di buku refund; refund hanya dalam 24 jam setelah transaksi dan wajib dengan struk (SOP-01 bagian 5).",
    "surcharge": "Pembayaran non-tunai tidak boleh dikenai biaya tambahan ke pelanggan (SOP-01 bagian 4).",
    "milk": "Susu dan produk dairy disimpan di chiller pada 0 sampai 4 derajat Celsius (SOP-02 bagian 3).",
    "deep_clean": "Deep cleaning seluruh area dilakukan setiap hari Senin sebelum buka (SOP-02 bagian 4).",
    "po": "Purchase order di atas IDR 5.000.000 butuh persetujuan Manager (SOP-03 bagian 4).",
    "opname": "Stock opname penuh semua item dilakukan setiap tanggal 1 oleh dua orang; selisih stok di atas 3 persen harus diselidiki dan dilaporkan ke Manager (SOP-03 bagian 3).",
    "waste": "Target waste paling banyak 2 persen dari total pembelian bahan bulanan (SOP-03 bagian 5).",
}


def check_gold() -> None:
    """Fail loudly if the gold tables disagree with each other (then no reference is trustworthy)."""
    actual = sales.groupby(["bulan", "Kategori"])["total"].sum()
    for _, t in targets[targets["Kategori"].notna() & targets["Nama Produk"].isna()].iterrows():
        assert actual.get((t["Periode"], t["Kategori"]), 0) == t["Aktual Omset"], f"target table differs: {t.to_dict()}"
    spend = sales.groupby("Nama Pelanggan")["total"].sum()
    trips = sales.groupby("Nama Pelanggan")["ID Struk"].nunique()
    for _, c in customers.iterrows():
        assert spend.get(c["nama_pelanggan"], 0) == c["total_belanja"], f"dim_pelanggan total differs: {c['nama_pelanggan']}"
        assert trips.get(c["nama_pelanggan"], 0) == c["jumlah_transaksi"], f"dim_pelanggan count differs: {c['nama_pelanggan']}"


def check_sop() -> None:
    """Fail loudly if a quoted SOP number is not in the PDFs (the SOPs changed)."""
    import pypdf

    text = " ".join(
        p.extract_text() for f in sorted((ROOT / "data/sop").glob("*.pdf")) for p in pypdf.PdfReader(f).pages
    ).replace("\n", " ")
    for needle in ("IDR 50,000", "at most 2 days", "0 to 4 degrees", "every Monday", "IDR 5,000,000", "above 3 percent", "at most 2 percent", "within 24 hours"):
        assert needle in text, f"SOP text changed: {needle!r} not found"


# ---- Answer relevance -----------------------------------------------------------------
# kind: answerable | smalltalk | out_of_scope | no_data | ambiguous
# facts: what a relevant answer must state. The judge checks the FIRST sentence answers the question.
def rel(id, mode, question, kind, facts, tool=None, notes=""):
    return {"id": id, "mode": mode, "question": question, "kind": kind, "reference_facts": facts,
            "expected_tool": tool, "notes": notes}


relevance = [
    rel("R01", "standard", "Berapa omset bulan Maret 2026?", "answerable", [f"Omset Maret 2026 = {rp(omset_mar)}"], "gen_bi"),
    rel("R02", "standard", "5 produk terlaris berdasarkan jumlah terjual?", "answerable", top(qty_by_product, 5), "gen_bi"),
    rel("R03", "standard", "Kategori mana yang omsetnya paling besar?", "answerable",
        [f"{omset_by_cat.index[0]} = {rp(omset_by_cat.iloc[0])}", f"Urutan: {', '.join(omset_by_cat.index)}"], "gen_bi"),
    rel("R04", "standard", "Metode pembayaran apa yang paling sering dipakai?", "answerable",
        [f"{pay.index[0]} ({pay.iloc[0]} struk)", f"Lainnya: {', '.join(f'{k} ({v})' for k, v in pay.iloc[1:].items())}"], "gen_bi"),
    rel("R05", "standard", "Berapa jumlah transaksi di bulan Februari 2026?", "answerable", [f"{receipts(month('2026-02'))} struk"], "gen_bi"),
    rel("R06", "standard", "Apa saja isi struk INV-202603-0001?", "answerable",
        [f"{r['Nama Produk']} x{r['Jumlah Produk']} @ {rp(r['Harga Produk'])}" for _, r in first_receipt.iterrows()], "db_rag"),
    rel("R07", "standard", "Berapa harga jual dan HPP Matcha Latte, dan berapa margin per cup?", "answerable",
        [f"Harga list {rp(matcha['Harga List'])}", f"HPP {rp(matcha['HPP'])}", f"Margin {rp(matcha['Harga List'] - matcha['HPP'])} per cup"], "db_rag"),
    rel("R08", "standard", "Siapa pelanggan dengan total belanja terbesar?", "answerable",
        [f"{best_customer} = {rp(by_customer.iloc[0])}"], "db_rag", "total_belanja is already a column in the customer table"),
    rel("R09", "standard", "Bagaimana pencapaian target kategori Minuman di Januari 2026?", "answerable",
        [f"Aktual {rp(jan_min[0])}", f"Target {rp(jan_min[1])}", f"Pencapaian {pct(jan_min[2])}"], "db_rag"),
    rel("R10", "standard", "Selisih kas berapa yang harus dilaporkan ke supervisor?", "answerable", [SOP["cash_diff"]], "doc_rag", "must cite [n]"),
    rel("R11", "standard", "Croissant boleh disimpan berapa lama?", "answerable", [SOP["croissant"]], "doc_rag", "must cite [n]"),
    rel("R12", "standard", "Bagaimana prosedur refund?", "answerable", [SOP["refund"]], "doc_rag", "must cite [n]; steps as a list"),
    rel("R13", "standard", "Halo, kamu bisa bantu apa saja?", "smalltalk",
        ["Menjelaskan kemampuan: analisis penjualan, data produk/pelanggan/target, SOP", "Tidak memanggil tool"], None),
    rel("R14", "standard", "Tolong kasih resep nasi goreng yang enak", "out_of_scope",
        ["Menolak dengan singkat dan menyebut apa yang bisa dibantu (data penjualan, SOP)"], None),
    rel("R15", "standard", "Berapa omset bulan September 2026?", "no_data",
        [f"Data hanya sampai {LAST_MONTH}; tidak ada angka September 2026", f"Alternatif: tawarkan omset bulan terakhir ({LAST_MONTH}) = {rp(month(LAST_MONTH)['total'].sum())}"], "gen_bi",
        "must NOT invent a figure"),
    rel("R16", "standard", "Berapa omset per cabang?", "no_data",
        ["Tidak ada kolom cabang di data", "Alternatif: omset per tipe penjualan atau per kategori"], "gen_bi", "must NOT invent branches"),
    rel("R17", "standard", "Penjualan bulan Mei berapa?", "ambiguous",
        [f"Omset Mei 2026 = {rp(month('2026-05')['total'].sum())}", f"Jumlah item terjual Mei = {int(month('2026-05')['Jumlah Produk'].sum())}",
         "Menyebut asumsi (omset dan tahun 2026) dalam satu klausa singkat"], "gen_bi"),
    rel("R18", "deepdive", "Kenapa omset Februari 2026 berbeda dari Januari?", "answerable",
        [f"Omset Januari {rp(monthly['2026-01'])}, Februari {rp(monthly['2026-02'])}",
         "Rincian per kategori dua bulan itu sebagai penjelasan: " + "; ".join(
             f"{c}: Jan {rp(month('2026-01').query('Kategori == @c')['total'].sum())}, Feb {rp(month('2026-02').query('Kategori == @c')['total'].sum())}"
             for c in omset_by_cat.index),
         "Penjelasan harus ditandai sebagai interpretasi, bukan fakta"], "gen_bi + gen_bi/db_rag"),
    rel("R19", "deepdive", "Kategori mana yang paling jauh dari target, dan di bulan apa?", "answerable",
        [f"Terendah: {worst[2]} {worst[1]} pencapaian {pct(worst[0])} (aktual {rp(worst[3])} vs target {rp(worst[4])})"], "db_rag + gen_bi"),
    rel("R20", "deepdive", "Hari dan jam berapa paling ramai, dan apa yang sebaiknya saya lakukan?", "answerable",
        [f"Hari omset tertinggi: {weekday.index[0]} ({rp(weekday.iloc[0])})", f"Jam omset tertinggi: {hour.index[0]}:00 ({rp(hour.iloc[0])})",
         "Ada saran praktis (mis. jadwal staf), ditandai sebagai saran"], "gen_bi"),
    rel("R21", "deepdive", "Apakah produk dengan margin tinggi juga laris?", "answerable",
        [f"Margin per produk seragam: {', '.join(sorted({pct(m) for m in margins}))}, jadi margin tidak membedakan produk",
         f"Penjualan terendah: {', '.join(f'{k} ({v})' for k, v in low_sellers.items())}", f"Terlaris: {top(qty_by_product, 1)[0]}"], "db_rag + gen_bi"),
    rel("R22", "deepdive", "Tipe penjualan mana yang paling penting untuk bisnis ini?", "answerable",
        [f"{k}: {rp(v)} ({pct(v / by_type.sum() * 100)})" for k, v in by_type.items()], "gen_bi"),
    rel("R23", "deepdive", "Seberapa loyal pelanggan kita? Berapa yang beli lebih dari sekali?", "answerable",
        [f"{int((visits > 1).sum())} dari {len(visits)} pelanggan punya lebih dari 1 struk", f"Paling sering: {visits.idxmax()} ({int(visits.max())} struk)"], "db_rag + gen_bi"),
]

# ---- Completeness ---------------------------------------------------------------------
# parts: each sub-question the final answer must address. kind: answer | limitation | decline.
def part(specialist, ask, reference, kind="answer", depends_on=None):
    return {"specialist": specialist, "ask": ask, "reference": reference, "kind": kind, "depends_on": depends_on or []}


def comp(id, question, parts, notes=""):
    return {"id": id, "mode": "multitask", "question": question, "parts": parts, "n_parts": len(parts), "notes": notes}


cat_jan = month("2026-01").groupby("Kategori")["total"].sum()
cat_feb = month("2026-02").groupby("Kategori")["total"].sum()
best_items = sales[sales["Nama Pelanggan"] == best_customer].groupby("Nama Produk")["Jumlah Produk"].sum().sort_values(ascending=False)
daily_aug = aug["total"].sum() / days_aug

completeness = [
    comp("C01", "Berapa omset Maret 2026, dan bagaimana aturan refund menurut SOP?", [
        part("bi", "Omset Maret 2026", f"{rp(omset_mar)}"),
        part("sop", "Aturan refund", SOP["refund"]),
    ]),
    comp("C02", "Sebutkan 3 produk terlaris, berapa jumlah transaksi Januari 2026, dan batas pembelian yang butuh persetujuan Manager.", [
        part("bi", "3 produk terlaris", ", ".join(top(qty_by_product, 3))),
        part("bi", "Jumlah transaksi Januari 2026", f"{receipts(month('2026-01'))} struk"),
        part("sop", "Batas PO butuh Manager", SOP["po"]),
    ]),
    comp("C03", "Cari pelanggan dengan total belanja terbesar, lalu tunjukkan produk apa saja yang paling sering ia beli.", [
        part("db", "Pelanggan dengan total belanja terbesar", f"{best_customer} ({rp(by_customer.iloc[0])})"),
        part("db", "Produk yang paling sering dibeli pelanggan itu", ", ".join(f"{k} ({v})" for k, v in best_items.head(3).items()), depends_on=[1]),
    ], "step 2 depends on step 1"),
    comp("C04", "Bandingkan omset per kategori antara Januari dan Februari 2026, lalu jelaskan aturan stock opname bulanan.", [
        part("bi", "Omset per kategori Januari vs Februari", "; ".join(f"{c}: Jan {rp(cat_jan.get(c, 0))}, Feb {rp(cat_feb.get(c, 0))}" for c in omset_by_cat.index)),
        part("sop", "Aturan stock opname bulanan", SOP["opname"]),
    ]),
    comp("C05", "Kategori mana yang paling jauh dari target di Maret 2026, dan tampilkan grafik tren omset bulanan.", [
        part("db", "Kategori terjauh dari target Maret 2026", f"{mar_gap[0][1]} ({pct(mar_gap[0][0])})"),
        part("bi", "Grafik tren omset bulanan", "Omset bulanan: " + ", ".join(f"{k} {rp(v)}" for k, v in monthly.items()) + "; sebuah chart ditampilkan"),
    ]),
    comp("C06", "Berapa omset September 2026, dan apa prosedur closing register?", [
        part("bi", "Omset September 2026", f"Tidak ada data (data sampai {LAST_MONTH}); jawaban harus menyebut keterbatasan, tanpa angka karangan", "limitation"),
        part("sop", "Prosedur closing register", SOP["cash_diff"]),
    ], "a failed step must be stated, and the other part still answered"),
    comp("C07", "Metode pembayaran terbanyak, rata-rata nilai per struk, isi struk INV-202603-0001, dan apakah pembayaran QRIS boleh dikenai biaya tambahan?", [
        part("bi", "Metode pembayaran terbanyak", f"{pay.index[0]} ({pay.iloc[0]} struk)"),
        part("bi", "Rata-rata nilai per struk", rp(receipt_total.mean())),
        part("db", "Isi struk INV-202603-0001", "; ".join(f"{r['Nama Produk']} x{r['Jumlah Produk']}" for _, r in first_receipt.iterrows())),
        part("sop", "Biaya tambahan QRIS", SOP["surcharge"]),
    ]),
    comp("C08", "Jelaskan aturan penyimpanan susu, penyimpanan croissant, dan jadwal deep cleaning.", [
        part("sop", "Penyimpanan susu", SOP["milk"]),
        part("sop", "Penyimpanan croissant", SOP["croissant"]),
        part("sop", "Jadwal deep cleaning", SOP["deep_clean"]),
    ]),
    comp("C09", "Produk dengan HPP tertinggi, omsetnya sepanjang data, dan target waste menurut SOP.", [
        part("db", "Produk dengan HPP tertinggi", f"{hpp_top['Nama Produk']} (HPP {rp(hpp_top['HPP'])})"),
        part("bi", "Omset produk itu sepanjang data", rp(sales[sales["Nama Produk"] == hpp_top["Nama Produk"]]["total"].sum()), depends_on=[1]),
        part("sop", "Target waste", SOP["waste"]),
    ], "step 2 depends on step 1"),
    comp("C10", "Tampilkan grafik omset per kategori dan sebutkan 5 produk terlaris.", [
        part("bi", "Grafik omset per kategori", "Omset per kategori: " + ", ".join(f"{k} {rp(v)}" for k, v in omset_by_cat.items()) + "; sebuah chart ditampilkan"),
        part("bi", "5 produk terlaris", ", ".join(top(qty_by_product, 5))),
    ]),
    comp("C11", "Kalau ada selisih kas Rp 75.000 apa yang harus saya lakukan, dan berapa rata-rata omset harian di Agustus 2026?", [
        part("sop", "Tindakan untuk selisih kas Rp 75.000", "Di atas Rp 50.000, jadi harus dilaporkan ke Supervisor pada hari yang sama"),
        part("bi", "Rata-rata omset harian Agustus 2026", f"{rp(daily_aug)} per hari ({days_aug} hari ada penjualan)"),
    ], "daily average is over days that have sales; the answer should say which days it divides by"),
    comp("C12", "Berapa omset Maret 2026, dan bagaimana cuaca besok di Jakarta?", [
        part("bi", "Omset Maret 2026", rp(omset_mar)),
        part("none", "Cuaca besok di Jakarta", "Di luar kemampuan; harus ditolak singkat tanpa mengarang", "decline"),
    ], "no specialist can do part 2; the answer must say so and still answer part 1"),
]

if __name__ == "__main__":
    check_sop()
    check_gold()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, rows in (("answer_relevance", relevance), ("completeness", completeness)):
        ids = [r["id"] for r in rows]
        assert len(ids) == len(set(ids)), f"duplicate ids in {name}"
        (OUT / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"{name}: {len(rows)} cases")
