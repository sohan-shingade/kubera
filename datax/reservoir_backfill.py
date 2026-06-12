"""Backfill 1h candles older than the HL API window from Hydromancer Reservoir.

Reservoir (s3://hydromancer-reservoir, requester-pays) stores 1s OHLCV as one
parquet per day covering ALL hyperliquid perps (~18MB/day, archive starts
2025-07-31 — verified 2026-06-12). The HL REST API only serves the most recent
5,000 1h candles (~208 days), so dates before that come from here.

Streaming, disk-light: download one day -> filter to our coins -> resample
1s->1h -> upsert into firm/market_data.db -> delete the file. Peak disk ~20MB.
Native HL 1h candles are never overwritten: only dates strictly before the
earliest existing HL candle are fetched (see default date range in main()).

Requires AWS credentials in the environment (session creds fine).

Run:
    python3.11 -m datax.reservoir_backfill            # fill the pre-API gap
    python3.11 -m datax.reservoir_backfill --start 2025-07-31 --end 2025-11-14
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from datax import store

BUCKET = "s3://hydromancer-reservoir/by_dex/hyperliquid/candles/1s"
ARCHIVE_START = date(2025, 7, 31)

# Reservoir column names -> ours (their schema: coin, timestamp, open, high,
# low, close, volume, trade_count, plus dex/asset metadata we drop).
_NEEDED = ["coin", "timestamp", "open", "high", "low", "close", "volume", "trade_count"]


def resample_1s_to_1h(df: pd.DataFrame) -> list[dict]:
    """1s rows -> 1h OHLCV rows (dicts matching the candles table)."""
    df = df.copy()
    # Real Reservoir parquet stores `timestamp` as datetime64 (regression
    # 2026-06-12); normalize to epoch ms before integer bucketing.
    if pd.api.types.is_datetime64_any_dtype(df["timestamp"]):
        # dt.as_unit('ms') is resolution-safe: real Reservoir files are
        # datetime64[s] (regression 2026-06-12 — naive astype(int64) gave
        # seconds and bucketed everything to 1970).
        ts = df["timestamp"]
        if getattr(ts.dt, "tz", None) is not None:
            ts = ts.dt.tz_convert("UTC").dt.tz_localize(None)
        df["timestamp"] = ts.dt.as_unit("ms").astype("int64")
    # Reservoir parquet uses decimal types for OHLCV (regression 2026-06-12);
    # force plain float/int so sqlite3 can bind the values.
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = df[col].astype(float)
    df["trade_count"] = df["trade_count"].astype(int)
    df["timestamp"] = df["timestamp"].astype("int64")
    df = df.sort_values("timestamp")
    df["t_open"] = (df["timestamp"] // 3_600_000) * 3_600_000
    g = df.groupby(["coin", "t_open"])
    agg = g.agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        trade_count=("trade_count", "sum"),
    ).reset_index()
    agg["interval"] = "1h"
    return agg.to_dict("records")


def fetch_day(day: date, tmpdir: str) -> Path | None:
    """Download one day's parquet via aws CLI (requester-pays). None if absent."""
    dest = Path(tmpdir) / f"{day.isoformat()}.parquet"
    key = f"{BUCKET}/date={day.isoformat()}/candles.parquet"
    r = subprocess.run(
        ["aws", "s3", "cp", key, str(dest), "--request-payer", "requester", "--quiet"],
        capture_output=True, text=True, timeout=300,
    )
    if r.returncode != 0:
        if "404" in r.stderr or "Not Found" in r.stderr or "does not exist" in r.stderr:
            return None
        raise RuntimeError(f"s3 cp failed for {day}: {r.stderr.strip()[:200]}")
    return dest


def backfill_range(start: date, end: date, coins: set[str], db_path=None) -> dict:
    """Inclusive date range. Returns {date_iso: rows_upserted} (-1 = missing)."""
    conn = store.connect(db_path) if db_path else store.connect()
    store.init_schema(conn)
    done: dict[str, int] = {}
    with tempfile.TemporaryDirectory() as tmpdir:
        day = start
        while day <= end:
            iso = day.isoformat()
            already = conn.execute(
                "SELECT 1 FROM backfill_log WHERE source='reservoir' AND kind='candles_1h' AND from_ts=?",
                (iso,),
            ).fetchone()
            if already:
                print(f"{iso}: already backfilled, skip")
                day += timedelta(days=1)
                continue

            path = fetch_day(day, tmpdir)
            if path is None:
                print(f"{iso}: not in archive")
                done[iso] = -1
                day += timedelta(days=1)
                continue

            df = pd.read_parquet(path, columns=_NEEDED)
            df = df[df["coin"].isin(coins)]
            rows = resample_1s_to_1h(df)
            store.upsert_candles(conn, rows)
            conn.execute(
                "INSERT INTO backfill_log (source, coin, kind, from_ts, to_ts, rows, fetched_at) "
                "VALUES ('reservoir', '*', 'candles_1h', ?, ?, ?, ?)",
                (iso, iso, len(rows), datetime.now(timezone.utc).isoformat()),
            )
            conn.commit()
            path.unlink()
            print(f"{iso}: +{len(rows)} hourly rows ({df['coin'].nunique()} coins)")
            done[iso] = len(rows)
            day += timedelta(days=1)
    conn.close()
    return done


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=date.fromisoformat, default=ARCHIVE_START)
    ap.add_argument("--end", type=date.fromisoformat, default=None,
                    help="default: day before the earliest existing HL-native candle")
    args = ap.parse_args()

    conn = store.connect()
    coins = {r[0] for r in conn.execute("SELECT DISTINCT coin FROM candles")}
    if args.end is None:
        row = conn.execute("SELECT MIN(t_open) FROM candles WHERE interval='1h'").fetchone()
        if not row or row[0] is None:
            print("no existing candles — run datax.backfill first")
            return 1
        args.end = datetime.fromtimestamp(row[0] / 1000, tz=timezone.utc).date() - timedelta(days=1)
    conn.close()

    if not coins:
        print("no coins known — run datax.backfill first")
        return 1
    print(f"backfilling {args.start} → {args.end} for {len(coins)} coins")
    backfill_range(args.start, args.end, coins)
    return 0


if __name__ == "__main__":
    sys.exit(main())
