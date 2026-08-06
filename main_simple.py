#!/usr/bin/env python3
"""APEX SIMPLE — 20/200 MA Strategy Bot.

The ONLY two indicators used by a trader who made $500k in 9 months.
No HMM, no 15 AIs, no complexity. Just moving averages.

Usage:
    python main_simple.py              # Paper trade
    python main_simple.py --backtest   # Backtest
    python main_simple.py --live       # Real money
"""

import argparse
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
import sys

import pandas as pd
import requests
import yaml

sys.path.insert(0, str(Path(__file__).parent))
from strategies.ma_crossover import MABreakoutStrategy, TradeSetup

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(message)s")
logger = logging.getLogger("apex-simple")

def load_config():
    with open(Path(__file__).parent / "config" / "settings.yaml") as f:
        return yaml.safe_load(f)

def fetch_klines(symbol="ETHUSDT", interval="240", limit=800):
    params = {"category": "spot", "symbol": symbol, "interval": interval, "limit": str(limit)}
    resp = requests.get("https://api.bybit.com/v5/market/kline", params=params, timeout=10)
    data = resp.json()
    if data.get("retCode") != 0:
        return pd.DataFrame()
    klines = data.get("result", {}).get("list", [])
    if not klines:
        return pd.DataFrame()
    klines.reverse()
    rows = []
    for k in klines:
        rows.append({
            "timestamp": datetime.fromtimestamp(int(k[0]) / 1000),
            "open": float(k[1]), "high": float(k[2]),
            "low": float(k[3]), "close": float(k[4]), "volume": float(k[5]),
        })
    df = pd.DataFrame(rows)
    df.set_index("timestamp", inplace=True)
    return df

def run_backtest(config):
    bars = fetch_klines("ETHUSDT", "240", 2000)
    if bars.empty:
        logger.error("No data")
        return

    strategy = MABreakoutStrategy(config)
    capital = 10000.0
    cash = capital
    positions = []
    equity_curve = []
    peak = capital
    max_dd = 0.0
    trades = wins = losses = 0

    for i in range(210, len(bars) - 3):
        subset = bars.iloc[:i]
        cp = float(subset.iloc[-1]["close"])

        # Update positions
        for pos in list(positions):
            if pos["side"] == "LONG":
                if cp <= pos["stop"]:
                    cash += pos["size"] * cp * 0.999
                    positions.remove(pos)
                    losses += 1; trades += 1
                elif cp >= pos["target"]:
                    cash += pos["size"] * cp * 0.999
                    positions.remove(pos)
                    wins += 1; trades += 1
            else:
                if cp >= pos["stop"]:
                    cash += pos["size"] * (2 * pos["entry"] - cp) * 0.999
                    positions.remove(pos)
                    losses += 1; trades += 1
                elif cp <= pos["target"]:
                    cash += pos["size"] * (2 * pos["entry"] - cp) * 0.999
                    positions.remove(pos)
                    wins += 1; trades += 1

        pv = sum(p["size"] * cp if p["side"] == "LONG" else p["size"] * (2 * p["entry"] - cp) for p in positions)
        equity = cash + pv
        equity_curve.append(equity)
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak)

        if positions:
            continue

        # Generate signal
        signal = strategy.compute(subset)
        if signal is None:
            continue

        pos_value = equity * signal.size_pct * signal.leverage
        size = pos_value / cp
        cash -= pos_value * 1.001
        positions.append({
            "side": signal.direction, "entry": cp,
            "stop": signal.stop_loss, "target": signal.take_profit,
            "size": size,
        })

    fin = cash + sum(p["size"] * float(bars.iloc[-1]["close"]) for p in positions)
    ret = (fin - capital) / capital * 100
    wr = wins / trades * 100 if trades else 0

    print(f"\n{'='*60}")
    print(f"20/200 MA STRATEGY — BACKTEST (ETH 4h)")
    print(f"{'='*60}")
    print(f"Period: {bars.index[0].date()} to {bars.index[-1].date()}")
    print(f"Capital: ${capital:,.0f} → ${fin:,.0f} ({ret:+.2f}%)")
    print(f"Max DD: {max_dd*100:.2f}% | Trades: {trades} (W:{wins} L:{losses}) WR: {wr:.1f}%")
    print(f"{'='*60}")


def run_live(config, live_mode=False):
    if live_mode:
        input("Type CONFIRM for LIVE: ")
        if confirm.strip() != "CONFIRM":
            return

    strategy = MABreakoutStrategy(config)
    positions = []
    last_candle = None

    logger.info("=" * 60)
    logger.info("20/200 MA STRATEGY — LIVE")
    logger.info("The ONLY 2 indicators used by a $500k trader")
    logger.info("=" * 60)

    try:
        while True:
            bars = fetch_klines("ETHUSDT", "60", 800)
            if bars.empty:
                time.sleep(30)
                continue

            latest = bars.index[-1]
            if latest == last_candle:
                time.sleep(30)
                continue
            last_candle = latest
            cp = float(bars.iloc[-1]["close"])

            # Check positions
            for pos in list(positions):
                if pos["side"] == "LONG":
                    if cp <= pos["stop"]:
                        positions.remove(pos)
                        logger.info(f"🔴 STOP: LONG @ ${cp:.2f}")
                    elif cp >= pos["target"]:
                        positions.remove(pos)
                        logger.info(f"🟢 TP: LONG @ ${cp:.2f}")
                else:
                    if cp >= pos["stop"]:
                        positions.remove(pos)
                        logger.info(f"🔴 STOP: SHORT @ ${cp:.2f}")
                    elif cp <= pos["target"]:
                        positions.remove(pos)
                        logger.info(f"🟢 TP: SHORT @ ${cp:.2f}")

            if positions:
                time.sleep(30)
                continue

            # Generate signal
            signal = strategy.compute(bars)
            if signal is None:
                logger.info(f"⏳ ETH ${cp:.2f} | No setup")
                time.sleep(30)
                continue

            pos_value = 1000 * signal.size_pct * signal.leverage
            size = pos_value / cp
            positions.append({
                "side": signal.direction, "entry": cp,
                "stop": signal.stop_loss, "target": signal.take_profit,
                "size": size,
            })
            logger.info(f"🟢 OPEN: {signal.direction} ETH @ ${cp:.2f} | {signal.reason}")

            time.sleep(30)

    except KeyboardInterrupt:
        logger.info("Shutdown.")


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--backtest", action="store_true")
    args.add_argument("--live", action="store_true")
    pargs = args.parse_args()
    config = load_config()

    if hasattr(pargs, "backtest") and pargs.backtest:
        run_backtest(config)
    elif hasattr(pargs, "live") and pargs.live:
        run_live(config, live_mode=True)
    else:
        run_live(config)

if __name__ == "__main__":
    main()
