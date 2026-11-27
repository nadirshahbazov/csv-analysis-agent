"""Regenerate the larger synthetic CSV independently of the application."""

import csv
from datetime import date, timedelta
from pathlib import Path
from random import Random


def write_sales(path: Path, count: int = 600, seed: int = 12053) -> None:
    rng = Random(seed)
    start = date(2026, 1, 1)
    prices = {"Alpha": 1000, "Beta": 1499, "Gamma": 2745, "Delta": 825}
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(
            [
                "order_id",
                "date",
                "region",
                "product",
                "units",
                "amount",
                "status",
                "customer",
                "notes",
            ]
        )
        for number in range(1, count + 1):
            region = rng.choice(("AT", "AZ", "CH", "DE"))
            product = rng.choice(tuple(prices))
            units = rng.randrange(1, 9)
            status = rng.choice(("paid", "paid", "pending", "cancelled"))
            cents = units * prices[product] if status != "cancelled" else 0
            writer.writerow(
                [
                    f"S{number:04d}",
                    (start + timedelta(days=(number - 1) // 4)).isoformat(),
                    region,
                    product,
                    "" if number % 17 == 0 else units,
                    "" if number % 17 == 0 else f"{cents // 100}.{cents % 100:02d}",
                    status,
                    "" if number % 19 == 0 else f"C{rng.randrange(1, 141):03d}",
                    "synthetic",
                ]
            )


if __name__ == "__main__":
    write_sales(Path(__file__).with_name("sales-demo.csv"))
