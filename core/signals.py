"""Signal Generation — Time Series Momentum (Moskowitz 2012).

The core trading signal: goes LONG when price is trending up,
goes SHORT when price is trending down. Combined with volatility
scaling (Moreira 2019) for position sizing.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


@dataclass
class Signal:
    """A validated trading signal ready for execution."""
    symbol: str
    direction: str          # "LONG" or "SHORT"
    entry_price: float
    stop_loss: float
    take_profit: float
    confidence: float        # 0.0 to 1.0
    position_size_pct: float
    leverage: float
    regime: str
    reason: str
    timestamp: datetime
    signal_id: str = ""


class TSMOMSignalGenerator:
    """Time Series Momentum signal generator (Moskowitz, Ooi, Pedersen 2012).

    Generates LONG and SHORT signals based on past returns across
    multiple lookback periods. Size is scaled by volatility (Moreira 2019).
    """

    def __init__(self, config: dict) -> None:
        self.config = config
        self.tsmom_config = config.get("tsmom", {})
        self.vol_config = config.get("volatility_scaling", {})
        self.crash_config = config.get("crash_protection", {})

    def compute_features(self, bars: pd.DataFrame) -> pd.DataFrame:
        """Compute features needed for TSMOM + volatility scaling."""
        close = bars["close"]
        high = bars["high"]
        low = bars["low"]

        features = pd.DataFrame(index=bars.index)

        # TSMOM: returns over multiple lookback periods
        for bars_back in [360, 720, 1080]:  # ~6mo, 12mo, 18mo on 4h
            features[f"return_{bars_back}"] = close.pct_change(bars_back)

        # Smoothed TSMOM signal (EMA of returns)
        features["tsmom_signal"] = features["return_720"].ewm(span=3).mean()

        # Volatility for Moreira scaling
        log_ret = np.log(close / close.shift(1))
        features["realized_vol"] = log_ret.rolling(max(20, min(60, len(bars)//10))).std() * np.sqrt(365)

        # ATR for stop loss placement
        tr = pd.concat([
            (high - low).abs(),
            (high - close.shift(1)).abs(),
            (low - close.shift(1)).abs(),
        ], axis=1).max(axis=1)
        features["atr"] = tr.ewm(span=14).mean()

        # Crash detection (Daniel & Moskowitz 2016)
        vol_median = features["realized_vol"].rolling(50).median()
        features["vol_ratio"] = features["realized_vol"] / vol_median.replace(0, np.nan)

        return features.dropna()

    def compute_volatility_scale(self, features: pd.DataFrame) -> float:
        """Moreira & Muir volatility scaling: size = target_vol / realized_vol."""
        if not self.vol_config.get("enabled", True):
            return 1.0

        realized_vol = features["realized_vol"].iloc[-1]
        target_vol = self.vol_config.get("target_annual_vol", 0.15)

        if realized_vol <= 0:
            return 1.0

        scale = target_vol / realized_vol
        min_s = self.vol_config.get("min_scale", 0.25)
        max_s = self.vol_config.get("max_scale", 3.0)

        return float(np.clip(scale, min_s, max_s))

    def detect_crash_mode(self, features: pd.DataFrame) -> bool:
        """Daniel & Moskowitz crash detection — cut size when vol spikes."""
        if not self.crash_config.get("enabled", True):
            return False

        vol_ratio = features["vol_ratio"].iloc[-1]
        threshold = self.crash_config.get("vol_spike_multiplier", 2.0)

        return bool(vol_ratio > threshold)

    def compute_atr_stop(self, features: pd.DataFrame, price: float, atr_multiple: float = 2.0) -> float:
        """Compute ATR-based stop loss."""
        atr = features["atr"].iloc[-1]
        return price - atr * atr_multiple

    def generate(self, symbol: str, bars: pd.DataFrame, regime: str) -> Optional[Signal]:
        """Generate a trading signal based on TSMOM + regime filter.

        Args:
            symbol: Trading pair (e.g. ETHUSDT)
            bars: OHLCV DataFrame
            regime: Current market regime ("BULL", "BEAR", "NEUTRAL")

        Returns:
            Signal if conditions met, None otherwise
        """
        if len(bars) < 800:
            logger.warning(f"Not enough bars for TSMOM: {len(bars)}")
            return None

        features = self.compute_features(bars)
        if len(features) < 5:
            return None

        # 1. TSMOM signal direction
        tsmom_value = features["tsmom_signal"].iloc[-1]
        tsmom_prev = features["tsmom_signal"].iloc[-2] if len(features) > 1 else tsmom_value

        if tsmom_value > 0:
            direction = "LONG"
            confidence = min(abs(tsmom_value) * 5, 1.0)
        elif tsmom_value < 0:
            direction = "SHORT"
            confidence = min(abs(tsmom_value) * 5, 1.0)
        else:
            return None

        # 2. Regime filter — only trade aligned with regime
        if regime == "BULL" and direction == "SHORT":
            logger.info(f"TSMOM={tsmom_value:.4f} SHORT skipped — regime is BULL")
            return None
        if regime == "BEAR" and direction == "LONG":
            logger.info(f"TSMOM={tsmom_value:.4f} LONG skipped — regime is BEAR")
            return None
        if regime == "NEUTRAL":
            confidence *= 0.5  # Halve confidence in neutral

        # 3. Check if signal is strengthening, not weakening
        if abs(tsmom_value) < abs(tsmom_prev) * 0.5:
            logger.info(f"TSMOM weakening: {tsmom_prev:.4f} → {tsmom_value:.4f}, skipping")
            return None

        # 4. Compute position size with volatility scaling
        vol_scale = self.compute_volatility_scale(features)

        # 5. Crash protection
        crash_mode = self.detect_crash_mode(features)
        if crash_mode:
            crash_cut = self.crash_config.get("crash_position_cut", 0.5)
            vol_scale *= crash_cut
            logger.warning(f"⚠️ Crash mode active — vol_ratio={features['vol_ratio'].iloc[-1]:.1f}x, size cut by {crash_cut:.0%}")

        # 6. Final position size
        base_size = 0.50  # Base 50% of equity
        position_size = base_size * vol_scale
        leverage = min(self.config.get("market", {}).get("leverage", 2.0), 3.0)
        position_size = min(position_size, 1.0)

        # 7. Stop loss and take profit
        price = float(bars["close"].iloc[-1])
        atr = features["atr"].iloc[-1]
        atr_mult = self.config.get("risk", {}).get("stop_loss_atr_multiple", 2.0)

        if direction == "LONG":
            stop_loss = price - atr * atr_mult
            take_profit = price + atr * atr_mult * 2  # 2:1 risk-reward
        else:
            stop_loss = price + atr * atr_mult
            take_profit = price - atr * atr_mult * 2

        reason_parts = [
            f"TSMOM={'LONG' if tsmom_value > 0 else 'SHORT'} ({tsmom_value:.4f})",
            f"vol_scale={vol_scale:.2f}x",
            f"regime={regime}",
        ]
        if crash_mode:
            reason_parts.append("CRASH_PROTECTION")

        signal = Signal(
            symbol=symbol,
            direction=direction,
            entry_price=round(price, 2),
            stop_loss=round(stop_loss, 2),
            take_profit=round(take_profit, 2),
            confidence=round(confidence, 3),
            position_size_pct=round(position_size, 3),
            leverage=leverage,
            regime=regime,
            reason=" | ".join(reason_parts),
            timestamp=datetime.now(timezone.utc),
        )

        return signal
