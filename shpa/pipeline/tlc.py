"""Replay feed over real NYC TLC yellow-taxi trip records (public parquet files).

    SHPA_SOURCE=tlc:data/tlc/yellow_tripdata_2024-01.parquet  python run.py --fresh

Get the files from https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page (monthly "Yellow Taxi Trip
Records" parquet, plus "Taxi Zone Lookup Table" CSV saved as data/tlc/taxi_zone_lookup.csv for zone names).

Each batch is one 15-minute window of real pickups, mapped onto the upstream schema the pipeline expects.
Rows outside the contract's domain (unknown payment codes, negative fares, impossible durations, missing
passenger counts) are dropped at the source and counted, so the clean baseline really is clean; faults are
then injected on top exactly as with the synthetic feed, keeping exact ground truth.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .source import WINDOW, Batch

TLC_COLUMNS = {
    "VendorID": "vendor_id", "tpep_pickup_datetime": "pickup", "tpep_dropoff_datetime": "dropoff",
    "passenger_count": "passenger_count", "trip_distance": "trip_distance", "PULocationID": "pu",
    "DOLocationID": "do", "payment_type": "payment_type", "fare_amount": "fare_amount",
    "tip_amount": "tip_amount", "total_amount": "total_amount",
}


class TLCReplayFeed:
    def __init__(self, path: str | Path, max_rows: int = 600, seed: int = 7, zones: str | Path | None = None):
        path = Path(path)
        df = pd.read_parquet(path, columns=list(TLC_COLUMNS))
        df = df.rename(columns=TLC_COLUMNS)
        n0 = len(df)
        df["pickup"] = pd.to_datetime(df["pickup"])
        df["dropoff"] = pd.to_datetime(df["dropoff"])
        minutes = (df["dropoff"] - df["pickup"]).dt.total_seconds() / 60
        ok = (df["payment_type"].isin([1, 2, 3, 4]) & df["passenger_count"].between(1, 9)
              & df["fare_amount"].between(0, 500) & df["tip_amount"].ge(0) & df["total_amount"].ge(0)
              & df["trip_distance"].between(0, 100) & minutes.between(0.5, 600))
        df = df[ok]
        # keep the dominant month: TLC files contain a few mis-dated stragglers
        month = df["pickup"].dt.to_period("M").mode().iloc[0]
        df = df[df["pickup"].dt.to_period("M") == month].sort_values("pickup").reset_index(drop=True)
        self.dropped = int(n0 - len(df))
        self.total = int(n0)
        zpath = Path(zones) if zones else path.with_name("taxi_zone_lookup.csv")
        names = {}
        if zpath.exists():
            z = pd.read_csv(zpath)
            names = dict(zip(z["LocationID"], z["Zone"].fillna("Unknown").astype(str)))
        self.zone = lambda ids: ids.map(lambda i: names.get(int(i), f"Zone {int(i)}"))
        self.df = df
        self.rows = max_rows
        self.rng = np.random.default_rng(seed)
        self.start = df["pickup"].iloc[0].floor("D") + pd.Timedelta(hours=6)
        self.next_id = 1
        self.source_name = path.name

    def next_batch(self) -> Batch:
        bid = self.next_id
        self.next_id += 1
        w_start = self.start + WINDOW * (bid - 1)
        w_end = w_start + WINDOW
        lo, hi = self.df["pickup"].searchsorted([w_start, w_end])
        part = self.df.iloc[lo:hi]
        if len(part) > self.rows:
            part = part.iloc[np.sort(self.rng.choice(len(part), self.rows, replace=False))]
        raw = pd.DataFrame({
            "trip_id": [f"Y{bid:06d}-{i:04d}" for i in range(len(part))],
            "vendor_id": part["vendor_id"].astype("int64").to_numpy(),
            "pickup_ts": part["pickup"].dt.strftime("%Y-%m-%d %H:%M:%S").to_numpy(),
            "dropoff_ts": part["dropoff"].dt.strftime("%Y-%m-%d %H:%M:%S").to_numpy(),
            "passenger_count": part["passenger_count"].astype("int64").to_numpy(),
            "trip_distance": part["trip_distance"].astype(float).round(2).to_numpy(),
            "pickup_zone": self.zone(part["pu"]).to_numpy(),
            "dropoff_zone": self.zone(part["do"]).to_numpy(),
            "payment_type": part["payment_type"].astype("int64").to_numpy(),
            "fare_amount": part["fare_amount"].astype(float).round(2).to_numpy(),
            "tip_amount": part["tip_amount"].astype(float).round(2).to_numpy(),
            "total_amount": part["total_amount"].astype(float).round(2).to_numpy(),
        })
        return Batch(bid, w_start, w_end, raw=raw.copy(), clean=raw)

    def describe(self) -> dict:
        return {"source": "nyc-tlc", "file": self.source_name, "rows": len(self.df), "dropped": self.dropped,
                "total": self.total, "first": str(self.df["pickup"].iloc[0]), "last": str(self.df["pickup"].iloc[-1])}


