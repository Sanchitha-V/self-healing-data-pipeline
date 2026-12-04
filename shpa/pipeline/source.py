"""Upstream trip feed.

Emits micro-batches shaped like the NYC TLC yellow-taxi trip records (a public,
well-known schema). Each batch covers a 15-minute window of simulated time.
The generator is seeded, so fault-injection experiments are reproducible and
every faulty batch has a known clean counterpart (the ground truth).
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

ZONES = [
    "Midtown Center", "Upper East Side South", "Times Sq/Theatre District", "JFK Airport",
    "LaGuardia Airport", "East Village", "Financial District North", "Murray Hill",
    "Penn Station/Madison Sq West", "Lincoln Square East", "Williamsburg (North Side)", "Astoria",
]
ZONE_WEIGHTS = np.array([14, 12, 11, 6, 5, 9, 7, 8, 10, 7, 6, 5], dtype=float)
ZONE_WEIGHTS /= ZONE_WEIGHTS.sum()

PAYMENT_CODES = np.array([1, 2, 3, 4])
PAYMENT_WEIGHTS = np.array([0.72, 0.25, 0.02, 0.01])

UPSTREAM_COLUMNS = [
    "trip_id", "vendor_id", "pickup_ts", "dropoff_ts", "passenger_count", "trip_distance",
    "pickup_zone", "dropoff_zone", "payment_type", "fare_amount", "tip_amount", "total_amount",
]

WINDOW = pd.Timedelta(minutes=15)


@dataclass
class Batch:
    batch_id: int
    window_start: pd.Timestamp
    window_end: pd.Timestamp
    raw: pd.DataFrame
    clean: pd.DataFrame
    faults: list[str] = field(default_factory=list)
    arrived_at: float = field(default_factory=time.time)

    @property
    def ctx(self) -> dict:
        return {
            "batch_id": self.batch_id,
            "window_start": self.window_start.isoformat(),
            "window_end": self.window_end.isoformat(),
        }


class TripFeed:
    def __init__(self, rows: int = 400, seed: int = 7,
                 start: pd.Timestamp = pd.Timestamp("2026-10-12 06:00:00")):
        self.rows = rows
        self.rng = np.random.default_rng(seed)
        self.start = start
        self.next_id = 1

    def _volume(self, ts: pd.Timestamp) -> int:
        hour = ts.hour + ts.minute / 60
        # morning and evening peaks, quiet nights
        shape = 0.75 + 0.25 * math.sin((hour - 6) / 24 * 2 * math.pi) + 0.15 * math.sin((hour - 15) / 12 * 2 * math.pi)
        return max(60, int(self.rows * shape * self.rng.normal(1.0, 0.04)))

    def generate(self, batch_id: int) -> tuple[pd.Timestamp, pd.Timestamp, pd.DataFrame]:
        rng = self.rng
        w_start = self.start + WINDOW * (batch_id - 1)
        w_end = w_start + WINDOW
        n = self._volume(w_start)

        offsets = np.sort(rng.uniform(0, WINDOW.total_seconds(), n))
        pickup = w_start + pd.to_timedelta(offsets, unit="s")
        dist = np.clip(rng.lognormal(math.log(2.4), 0.75, n), 0.3, 42.0)
        minutes = np.clip(4 + dist * 3.1 * rng.lognormal(0, 0.25, n), 2, 180)
        dropoff = pickup + pd.to_timedelta(minutes, unit="m")
        pay = rng.choice(PAYMENT_CODES, n, p=PAYMENT_WEIGHTS)
        fare = np.clip(3.0 + 2.5 * dist + 0.35 * minutes + rng.normal(0, 1.0, n), 3.0, 400.0)
        tip = np.where(pay == 1, fare * rng.uniform(0.12, 0.25, n), 0.0)
        total = fare + tip + 3.5

        df = pd.DataFrame({
            "trip_id": [f"T{batch_id:06d}-{i:04d}" for i in range(n)],
            "vendor_id": rng.choice([1, 2], n, p=[0.45, 0.55]),
            "pickup_ts": pickup.strftime("%Y-%m-%d %H:%M:%S"),
            "dropoff_ts": dropoff.strftime("%Y-%m-%d %H:%M:%S"),
            "passenger_count": rng.choice([1, 2, 3, 4, 5, 6], n, p=[0.70, 0.15, 0.06, 0.04, 0.03, 0.02]),
            "trip_distance": dist.round(2),
            "pickup_zone": rng.choice(ZONES, n, p=ZONE_WEIGHTS),
            "dropoff_zone": rng.choice(ZONES, n, p=ZONE_WEIGHTS),
            "payment_type": pay,
            "fare_amount": fare.round(2),
            "tip_amount": tip.round(2),
            "total_amount": total.round(2),
        })
        return w_start, w_end, df

    def next_batch(self) -> Batch:
        bid = self.next_id
        self.next_id += 1
        w_start, w_end, df = self.generate(bid)
        return Batch(bid, w_start, w_end, raw=df.copy(), clean=df)


