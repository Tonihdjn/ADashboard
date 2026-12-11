"""Generate demo data for bookstore/stationery business (toko buku)."""
import csv
import random
from datetime import date, datetime, timedelta

random.seed(42)

NAMES = [
    ("Alfian Budiman",    "082311122233", "Jakarta"),
    ("Bella Kusumawati",  "085222334455", "Bandung"),
    ("Chandra Irawan",    "081333445566", "Surabaya"),
    ("Dina Puspitasari",  "087444556677", "Yogyakarta"),
    ("Erlan Santoso",     "083555667788", "Jakarta"),
    ("Fitri Rahayu",      "086666778899", "Medan"),
    ("Gilang Nugraha",    "089777889900", "Bandung"),
    ("Hesti Wulandari",   "082888990011", "Surabaya"),
    ("Irfan Maulana",     "085999001122", "Jakarta"),
    ("Julia Anggraini",   "081100112233", "Yogyakarta"),
    ("Kevin Pratama",     "083211223344", "Bandung"),
    ("Layla Hasanah",     "087322334455", "Medan"),
    ("Mario Setiawan",    "082433445566", "Jakarta"),
    ("Nadia Permata",     "086544556677", "Surabaya"),
    ("Oscar Wijaya",      "089655667788", "Yogyakarta"),
    ("Priska Tanoto",     "082766778899", "Bandung"),
    ("Qori Fauzan",       "085877889900", "Jakarta"),
    ("Risa Amalia",       "081988990011", "Medan"),
    ("Surya Prabowo",     "084099001122", "Surabaya"),
    ("Tania Cahyani",     "087100112233", "Yogyakarta"),
]

PRODUCTS = [
    # (name, category, harga_list, hpp)
    ("Novel Fiksi",          "Buku",        85000, 42500),
    ("Novel Non-Fiksi",      "Buku",        95000, 47500),
    ("Buku Pelajaran SD",    "Buku",        65000, 32500),
    ("Buku Pelajaran SMP",   "Buku",        75000, 37500),
    ("Buku Resep Masakan",   "Buku",        90000, 45000),
    ("Pulpen Pilot",         "ATK",         15000,  6000),
    ("Stabilo 4 Warna",      "ATK",         28000, 11200),
    ("Binder A5",            "ATK",         45000, 18000),
    ("Sticky Notes Set",     "ATK",         22000,  8800),
    ("Penggaris 30cm",       "ATK",         12000,  4800),
    ("Krayon 24 Warna",      "Seni",        55000, 22000),
    ("Cat Air Sakura",       "Seni",        78000, 31200),
    ("Sketch Book A4",       "Seni",        40000, 16000),
    ("Kuas Set 12pc",        "Seni",        65000, 26000),
    ("Origami 100 Sheet",    "Seni",        30000, 12000),
    ("Kalender Meja 2026",   "Aksesoris",   35000, 14000),
    ("Pembatas Buku Lucu",   "Aksesoris",   10000,  4000),
    ("Tas Totebag Buku",     "Aksesoris",   85000, 34000),
    ("Mug Kucing Baca",      "Aksesoris",   75000, 30000),
    ("Stiker Aesthetic",     "Aksesoris",    8000,  3200),
]

PAYMENT = ["Cash", "QRIS", "Transfer Bank", "Debit"]
TIPE    = ["Offline", "Online", "Offline", "Offline"]  # weighted offline


def gen_customers():
    rows = []
    start = date(2024, 1, 15)
    for nm, kt, ko in NAMES:
        rd = (start + timedelta(days=random.randint(0, 540))).isoformat()
        rows.append([nm, kt, ko, rd])
    return rows


def gen_produk():
    return [[nm, cat, hp, hpp] for nm, cat, hp, hpp in PRODUCTS]


def gen_penjualan(n_inv=600):
    """Generate n_inv invoices across Jan–Dec 2026."""
    rows = []
    start_dt = datetime(2026, 1, 1, 8, 0, 0)
    end_dt   = datetime(2026, 12, 31, 21, 0, 0)
    span_sec = int((end_dt - start_dt).total_seconds())

    inv_counter = {}  # month -> count
    for _ in range(n_inv):
        # random timestamp
        offset = random.randint(0, span_sec)
        dt = start_dt + timedelta(seconds=offset)
        month_key = dt.strftime("%Y%m")
        inv_counter[month_key] = inv_counter.get(month_key, 0) + 1
        inv_id = f"INV-{month_key}-{inv_counter[month_key]:04d}"

        pelanggan = random.choice(NAMES)[0]
        tipe = random.choice(TIPE)
        payment = random.choice(PAYMENT)

        # 1–4 line items per invoice
        n_items = random.randint(1, 4)
        products_chosen = random.sample(PRODUCTS, min(n_items, len(PRODUCTS)))
        for nm, cat, hp, _ in products_chosen:
            qty = random.randint(1, 3)
            rows.append([
                dt.strftime("%Y-%m-%d %H:%M:%S"),
                inv_id,
                tipe,
                pelanggan,
                nm,
                cat,
                qty,
                hp,
                payment,
            ])
    # sort by datetime
    rows.sort(key=lambda r: r[0])
    return rows


def gen_target():
    """Monthly targets per category for 2026."""
    # rough revenue weights: Buku 40%, ATK 20%, Seni 25%, Aksesoris 15%
    base_monthly = [
        ("2026-01", 18_000_000),
        ("2026-02", 16_500_000),
        ("2026-03", 20_000_000),
        ("2026-04", 19_000_000),
        ("2026-05", 22_000_000),
        ("2026-06", 17_500_000),
        ("2026-07", 21_000_000),
        ("2026-08", 23_000_000),
        ("2026-09", 20_500_000),
        ("2026-10", 19_500_000),
        ("2026-11", 24_000_000),
        ("2026-12", 28_000_000),
    ]
    weights = {"Buku": 0.40, "ATK": 0.20, "Seni": 0.25, "Aksesoris": 0.15}
    rows = []
    for periode, total in base_monthly:
        rows.append([periode, "", "", total])
        for cat, w in weights.items():
            rows.append([periode, cat, "", int(total * w)])
    return rows


if __name__ == "__main__":
    base = "data"

    # pelanggan
    with open(f"{base}/dummy_pelanggan_toko.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Nama Pelanggan", "Kontak", "Kota", "Tanggal Daftar"])
        w.writerows(gen_customers())
    print("pelanggan_toko.csv written")

    # produk
    with open(f"{base}/dummy_produk_toko.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Nama Produk", "Kategori", "Harga List", "HPP"])
        w.writerows(gen_produk())
    print("produk_toko.csv written")

    # penjualan
    with open(f"{base}/dummy_penjualan_toko.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Tanggal & Waktu", "ID Struk", "Tipe Penjualan", "Nama Pelanggan",
                    "Nama Produk", "Kategori", "Jumlah Produk", "Harga Produk", "Metode Pembayaran"])
        w.writerows(gen_penjualan(600))
    print("penjualan_toko.csv written")

    # target
    with open(f"{base}/dummy_target_toko.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Periode", "Kategori", "Nama Produk", "Target Omset"])
        w.writerows(gen_target())
    print("target_toko.csv written")
