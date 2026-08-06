"""THE ONLY TWO INDICATORS — 20 MA + 200 MA Strategy.

Based on proven real-world trader making $500k in 9 months.
NO other indicators needed. Pure simplicity.

Rules:
  1. 20 MA direction = trend (rising = uptrend, falling = downtrend, flat = avoid)
  2. Price touching 20 MA = entry during established trend
  3. 200 MA = major support/resistance level
  4. Extension (distance from 20 MA) = overbought/oversold
  5. Multi-timeframe: check larger TF for trend, smaller TF for entry
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class TradeSetup:
    symbol: str
    direction: str
    entry: float
    stop_loss: float
    take_profit: float
    size_pct: float
    leverage: float
    confidence: float
    reason: str
    timestamp: datetime

    @property
    def entry_price(self) -> float:
        return self.entry
    @property
    def position_size_pct(self) -> float:
        return self.size_pct


class MABreakoutStrategy:
    """20 MA + 200 MA — the only two indicators you need."""

    def __init__(self, config: dict):
        self.config = config

    def compute(self, bars: pd.DataFrame, tf_name: str = "4h") -> Optional[TradeSetup]:
        if len(bars) < 210:
            return None

        close = bars["close"]
        high = bars["high"]
        low = bars["low"]
        price = float(close.iloc[-1])

        # ── Moving Averages ──
        ma_20 = close.rolling(20).mean()
        ma_200 = close.rolling(200).mean()
        ma_20_val = float(ma_20.iloc[-1])
        ma_200_val = float(ma_200.iloc[-1])

        # ── 20 MA slope (is it trending?) ──
        ma_20_prev = float(ma_20.iloc[-5]) if len(ma_20) > 5 else ma_20_val
        ma_slope = (ma_20_val - ma_20_prev) / ma_20_prev

        # ── 200 MA slope ──
        ma_200_prev = float(ma_200.iloc[-10]) if len(ma_200) > 10 else ma_200_val
        ma_200_slope = (ma_200_val - ma_200_prev) / ma_200_prev

        # ── Distance from 20 MA (extension) ──
        if ma_20_val > 0:
            extension_pct = (price - ma_20_val) / ma_20_val
        else:
            extension_pct = 0

        # ── ATR for stop loss ──
        tr = pd.concat([
            (high - low).abs(), (high - close.shift(1)).abs(), (low - close.shift(1)).abs()
        ], axis=1).max(axis=1)
        atr = float(tr.rolling(14).mean().iloc[-1])

        # ── Determine trend ──
        uptrend = price > ma_20_val and ma_slope > 0.001
        downtrend = price < ma_20_val and ma_slope < -0.001
        sideways = abs(ma_slope) <= 0.001

        # ── Check if price is touching or near the 20 MA ──
        touching_20 = abs(extension_pct) < 0.005  # Within 0.5%

        # ── 200 MA context ──
        above_200 = price > ma_200_val
        below_200 = price < ma_200_val
        ma_200_flat = abs(ma_200_slope) < 0.0005

        # ── DECIDE ──
        direction = None
        confidence = 0.0
        reasons = [f"{tf_name} 20MA={ma_20_val:.2f} slope={ma_slope*100:.2f}%"]

        if sideways:
            # Squeeze play: flat 200 MA + rising 20 MA squeezing
            if ma_200_flat and ma_slope > 0 and above_200:
                direction = "LONG"
                confidence = 0.65
                reasons.append("SQUEEZE_PLAY")
            else:
                return None  # Don't trade sideways

        elif uptrend and above_200 and touching_20:
            direction = "LONG"
            confidence = min(abs(extension_pct) * 50 + 0.5, 0.9)
            reasons.append("TREND_BOUNCE")

        elif uptrend and not touching_20 and extension_pct > 0.03:
            # Extended → wait for pullback
            return None

        elif downtrend and below_200 and touching_20:
            direction = "SHORT"
            confidence = min(abs(extension_pct) * 50 + 0.5, 0.9)
            reasons.append("TREND_BOUNCE")

        elif downtrend and not touching_20 and extension_pct < -0.03:
            return None

        if direction is None:
            return None

        # ── Stop loss & take profit ──
        if direction == "LONG":
            # Stop below 20 MA or 2 ATR, whichever is tighter
            stop_loss_ma = ma_20_val * 0.99
            stop_loss_atr = price - atr * 2
            stop_loss = max(stop_loss_ma, stop_loss_atr)
            take_profit = price + (price - stop_loss) * 2  # 2:1 R:R
        else:
            stop_loss_ma = ma_20_val * 1.01
            stop_loss_atr = price + atr * 2
            stop_loss = min(stop_loss_ma, stop_loss_atr)
            take_profit = price - abs(price - stop_loss) * 2

        # ── Position sizing ──
        base_size = 0.50
        size = base_size * 1.0  # No volatility scaling for simplicity
        leverage = min(self.config.get("market", {}).get("leverage", 2.0), 3.0)

        reasons.append(f"20MA({ma_20_val:.2f})")
        reasons.append(f"200MA({ma_200_val:.2f})")
        reasons.append(f"Ext({extension_pct*100:.1f}%)")
        reasons.append(f"ATR({atr:.2f})")

        return TradeSetup(
            symbol="ETHUSDT",
            direction=direction,
            entry=round(price, 2),
            stop_loss=round(stop_loss, 2),
            take_profit=round(take_profit, 2),
            size_pct=round(min(size, 1.0), 3),
            leverage=leverage,
            confidence=round(confidence, 3),
            reason=" | ".join(reasons),
            timestamp=datetime.now(timezone.utc),
        )

    def compute_multi_tf(self, bars_4h: pd.DataFrame, bars_1h: pd.DataFrame) -> Optional[TradeSetup]:
        """Use 4h for trend, 1h for entry."""
        # Get trend from 4h
        trend_signal = self.compute(bars_4h, "4h")
        if trend_signal is None:
            return None

        # Get entry from 1h
        entry_signal = self.compute(bars_1h, "1h")
        if entry_signal is None:
            return None

        # Both must agree on direction
        if trend_signal.direction != entry_signal.direction:
            return None

        return entry_signal
