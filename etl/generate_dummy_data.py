"""Generate realistic dummy sales data for ADashboard.

The CSV matches the columns expected by ``prepro.clean_data`` and the
``/api/upload`` endpoint, so it can be uploaded straight from the UI.

Usage:
    python etl/generate_dummy_data.py
    python etl/generate_dummy_data.py --count 2000 --output data/big.csv
    python etl/generate_dummy_data.py --master    # also dummy_produk/pelanggan/target.csv
"""
from __future__ import annotations

import argparse
import csv
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

PRODUCTS: list[tuple[str, str, int]] = [
    ("Kopi Susu", "Minuman", 25_000),
    ("Matcha Latte", "Minuman", 32_000),
    ("Americano", "Minuman", 18_000),
    ("Es Teh Manis", "Minuman", 10_000),
    ("Lemon Tea", "Minuman", 15_000),
    ("Cappuccino", "Minuman", 28_000),
    ("Croissant", "Makanan", 20_000),
    ("Roti Bakar", "Makanan", 15_500),
    ("Nasi Goreng", "Makanan", 28_000),
    ("Mie Goreng", "Makanan", 25_000),
    ("Ayam Geprek", "Makanan", 27_000),
    ("Kentang Goreng", "Makanan", 18_000),
    ("Donat", "Snack", 12_000),
    ("Brownies", "Snack", 22_000),
    ("Cookies", "Snack", 15_000),
    ("Puding Cokelat", "Dessert", 16_000),
]

CUSTOMERS = [
    "Ani Pratiwi",
    "Budi Santoso",
    "Citra Dewi",
    "Dewi Lestari",
    "Eko Wijaya",
    "Fajar Nugroho",
    "Gita Permata",
    "Hadi Kusuma",
    "Indah Sari",
    "Joko Susilo",
    "Kartika Putri",
    "Lukman Hakim",
    "Maya Anggraini",
    "Nanda Pratama",
    "Oki Setiawan",
    "Putri Maharani",
    "Rizky Ramadhan",
    "Siti Aminah",
    "Taufik Hidayat",
    "Umi Kalsum",
    "Vina Oktaviani",
    "Wahyu Saputra",
    "Yuni Astuti",
    "Zaki Abdullah",
]

PAYMENTS = ["Cash", "QRIS", "QRIS", "E-Wallet", "Transfer"]
CHANNELS = ["Online", "Offline"]

# Relative weights for the hours of the day: coffee shops peak at brunch
# and again in the evening.
HOUR_WEIGHTS = {
    7: 3, 8: 6, 9: 7, 10: 8, 11: 10, 12: 11, 13: 9, 14: 7,
    15: 5, 16: 5, 17: 6, 18: 9, 19: 10, 20: 8, 21: 5, 22: 2,
}

HEADERS = [
    "Tanggal & Waktu",
    "ID Struk",
    "Tipe Penjualan",
    "Nama Pelanggan",
    "Nama Produk",
    "Kategori",
    "Jumlah Produk",
    "Harga Produk",
    "Metode Pembayaran",
]


def _weighted_hour(rng: random.Random) -> int:
    hours = list(HOUR_WEIGHTS)
    weights = [HOUR_WEIGHTS[hour] for hour in hours]
    return rng.choices(hours, weights=weights, k=1)[0]


def _random_datetime(rng: random.Random, start: date, end: date) -> datetime:
    span = (end - start).days
    offset = rng.randint(0, span)
    hour = _weighted_hour(rng)
    minute = rng.randint(0, 59)
    second = rng.randint(0, 59)
    return datetime.combine(start + timedelta(days=offset), time(hour, minute, second))


def generate(count: int, seed: int, start: date, end: date) -> list[list[str]]:
    """Return CSV rows: ``count`` receipts, each with 1-4 line items."""
    rng = random.Random(seed)
    rows: list[list[str]] = []
    invoice = 1

    # Customers have a favourite drink: it keeps the product mix realistic.
    favourites = {
        customer: rng.sample(PRODUCTS, k=rng.randint(1, 3)) for customer in CUSTOMERS
    }

    for _ in range(count):
        created = _random_datetime(rng, start, end)
        receipt = f"INV-{created:%Y%m}-{invoice:04d}"
        invoice += 1
        customer = rng.choice(CUSTOMERS)
        channel = rng.choices(CHANNELS, weights=[7, 3], k=1)[0]
        payment = rng.choices(PAYMENTS, weights=[3, 4, 2, 1, 1], k=1)[0]

        line_items = rng.randint(1, 4)
        chosen: list[tuple[str, str, int]] = []
        for _ in range(line_items):
            if rng.random() < 0.55:
                chosen.append(rng.choice(favourites[customer]))
            else:
                chosen.append(rng.choice(PRODUCTS))

        for product, category, price in chosen:
            quantity = rng.choices([1, 2, 3, 4], weights=[6, 3, 2, 1], k=1)[0]
            rows.append(
                [
                    created.strftime("%Y-%m-%d %H:%M:%S"),
                    receipt,
                    channel,
                    customer,
                    product,
                    category,
                    str(quantity),
                    str(price),
                    payment,
                ]
            )

    return rows


CITIES = ["Bandung", "Jakarta", "Surabaya", "Yogyakarta", "Medan"]


def master_files(rows: list[list[str]], seed: int) -> dict[str, tuple[list[str], list[list]]]:
    """Master produk, master pelanggan and monthly targets that match the sales ``rows``."""
    rng = random.Random(seed + 1)
    produk = [[name, category, price, round(price * 0.4)] for name, category, price in PRODUCTS]
    pelanggan = [
        [name, f"08{rng.randint(10**9, 10**10 - 1)}", rng.choice(CITIES),
         (date(2024, 1, 1) + timedelta(days=rng.randint(0, 700))).isoformat()]
        for name in CUSTOMERS
    ]
    revenue: dict[tuple[str, str], int] = {}
    for row in rows:
        key = (row[0][:7], row[5])
        revenue[key] = revenue.get(key, 0) + int(row[6]) * int(row[7])
    target = []
    for month in sorted({m for m, _ in revenue}):
        per_category = {c: round(v * rng.uniform(0.9, 1.15), -4) for (m, c), v in revenue.items() if m == month}
        target.append([month, "", "", int(sum(per_category.values()))])
        target += [[month, c, "", int(v)] for c, v in sorted(per_category.items())]
    return {
        "dummy_produk.csv": (["Nama Produk", "Kategori", "Harga List", "HPP"], produk),
        "dummy_pelanggan.csv": (["Nama Pelanggan", "Kontak", "Kota", "Tanggal Daftar"], pelanggan),
        "dummy_target.csv": (["Periode", "Kategori", "Nama Produk", "Target Omset"], target),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=520, help="number of receipts")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--start", default="2026-01-01")
    parser.add_argument("--end", default="2026-08-31")
    parser.add_argument(
        "--output",
        default=str(Path(__file__).resolve().parent.parent / "data" / "dummy_penjualan.csv"),
    )
    parser.add_argument("--master", action="store_true", help="also write the product master, customer master, and targets")
    args = parser.parse_args()

    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    if end < start:
        raise SystemExit("--end must be after --start")

    rows = generate(args.count, args.seed, start, end)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADERS)
        writer.writerows(rows)

    if args.master:
        for name, (header, body) in master_files(rows, args.seed).items():
            path = output.parent / name
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(header)
                writer.writerows(body)
            print(f"Wrote {len(body)} rows to {path}")

    receipts = len({row[1] for row in rows})
    print(f"Wrote {len(rows):,} rows from {receipts:,} receipts to {output}")


if __name__ == "__main__":
    main()
