"""LightGBM ML Signal — predicting ETH next-4h-candle direction.

Walk-forward validated. Must beat SMA 50/200 on BOTH windows to qualify.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

try:
    import lightgbm as lgb
    _LGB_AVAILABLE = True
except ImportError:
    _LGB_AVAILABLE = False


@dataclass
class MLSignal:
    symbol: str; direction: str; entry: float; stop_loss: float
    take_profit: float; size_pct: float; leverage: float
    confidence: float; prob_long: float; reason: str; timestamp: datetime
    @property
    def entry_price(self) -> float: return self.entry
    @property
    def position_size_pct(self) -> float: return self.size_pct


def compute_ml_features(bars: pd.DataFrame) -> pd.DataFrame:
    """Feature engineering for LightGBM. Returns aligned DataFrame with NaN for unfilled."""
    close = bars["close"].astype(float)
    op = bars["open"].astype(float)
    high = bars["high"].astype(float)
    low = bars["low"].astype(float)
    vol = bars["volume"].astype(float)
    df = pd.DataFrame(index=bars.index)

    for lb in [1, 2, 3, 6, 12, 24, 48]:
        df[f"ret_{lb}"] = close.pct_change(lb)
    lc = np.log(close)
    for lb in [1, 3, 6, 12, 24]:
        df[f"log_ret_{lb}"] = lc.diff(lb)
    lr1 = lc.diff(1)
    df["vol_6"] = lr1.rolling(6).std(); df["vol_12"] = lr1.rolling(12).std()
    df["vol_24"] = lr1.rolling(24).std()
    df["vol_ratio_6_24"] = df["vol_6"] / df["vol_24"].replace(0, np.nan)

    tr = pd.concat([(high-low).abs(), (high-close.shift(1)).abs(), (low-close.shift(1)).abs()], axis=1).max(axis=1)
    atr14 = tr.ewm(span=14).mean()
    df["atr_pct"] = atr14 / close
    df["price_vs_atr"] = (close - close.shift(1)) / atr14.replace(0, np.nan)

    vol_ma24 = vol.rolling(24).mean()
    df["vol_ratio"] = vol / vol_ma24.replace(0, np.nan)
    df["vol_change_1"] = vol.pct_change(1)
    df["vol_change_6"] = vol.pct_change(6)

    delta = close.diff(); gain = delta.where(delta > 0, 0.0); loss = (-delta).where(delta < 0, 0.0)
    ag = gain.ewm(span=14).mean(); al = loss.ewm(span=14).mean().replace(0, np.nan)
    df["rsi_14"] = 100 - (100 / (1 + ag / al))
    sma20 = close.rolling(20).mean(); std20 = close.rolling(20).std()
    df["bb_pct"] = (close - sma20) / (2 * std20).replace(0, np.nan)
    e12 = close.ewm(span=12).mean(); e26 = close.ewm(span=26).mean()
    df["macd"] = e12 - e26; df["macd_signal"] = df["macd"].ewm(span=9).mean()

    for p in [20, 50, 100, 200]:
        df[f"dist_sma_{p}"] = (close - close.rolling(p).mean()) / close
    for p in [5, 10, 20]:
        hh = high.rolling(p).max(); ll = low.rolling(p).min()
        df[f"pos_in_range_{p}"] = (close - ll) / (hh - ll).replace(0, np.nan)

    cr = high - low
    df["body_pct"] = (close - op).abs() / cr.replace(0, np.nan)
    df["uw"] = (high - close) / cr.replace(0, np.nan)
    df["lw"] = (op - low) / cr.replace(0, np.nan)
    df["cg"] = (close > op).astype(int).rolling(5).sum()
    df["cr_red"] = (close < op).astype(int).rolling(5).sum()

    return df.replace([np.inf, -np.inf], np.nan)


class LightGBMSignalGenerator:
    def __init__(self, config: dict):
        self.config = config
        self._models: list = []
        self._feature_cols: list[str] = []
        self._is_trained = False

    def predict(self, bars: pd.DataFrame, bar_idx: int) -> Optional[MLSignal]:
        if not self._is_trained or not self._models: return None
        model = None
        for te, m in reversed(self._models):
            if bar_idx >= te: model = m; break
        if model is None: return None
        features = compute_ml_features(bars.iloc[:bar_idx + 1])
        if features.empty or bar_idx >= len(features): return None
        row = features.iloc[-1:]; missing = set(self._feature_cols) - set(row.columns)
        for c in missing: row[c] = np.nan
        row = row[self._feature_cols]
        if row.isnull().any(axis=1).iloc[0]: return None
        prob = float(model.predict_proba(row)[0, 1])
        direction = "LONG" if prob > 0.5 else "SHORT"
        confidence = abs(prob - 0.5) * 2
        if confidence < 0.05: return None
        cp = float(bars.iloc[bar_idx]["close"])
        atr = float(pd.concat([(bars["high"]-bars["low"]).abs(), (bars["high"]-bars["close"].shift(1)).abs(),
            (bars["low"]-bars["close"].shift(1)).abs()], axis=1).max(axis=1).ewm(span=14).mean().iloc[bar_idx])
        ema50 = float(bars["close"].ewm(span=50).mean().iloc[bar_idx])
        sl = max(cp - 3*atr, ema50 - 0.5*atr) if direction == "LONG" else min(cp + 3*atr, ema50 + 0.5*atr)
        tp = cp + (cp - sl)*2 if direction == "LONG" else cp - abs(cp - sl)*2
        return MLSignal("ETHUSDT", direction, round(cp,2), round(sl,2), round(tp,2), 0.50, 2.0,
            round(confidence,3), round(prob,4),
            f"LightGBM: {direction} (P(up)={prob:.2%})", datetime.now(timezone.utc))


def run_ml_backtest(bars: pd.DataFrame, start_str: str, end_str: str, config: dict,
                     capital: float = 10000.0, fee: float = 0.001) -> dict:
    """Walk-forward LightGBM backtest. Returns metrics dict."""
    if not _LGB_AVAILABLE:
        return {"trades": 0, "error": "lightgbm not installed"}
    from sklearn.metrics import roc_auc_score

    st = pd.Timestamp(start_str); et = pd.Timestamp(end_str)
    mask = (bars.index >= st) & (bars.index <= et)
    if not mask.any(): return {"trades": 0}
    tidx = np.where(mask)[0]; ts = int(tidx[0]); te = int(tidx[-1])+1
    n = len(bars)

    features = compute_ml_features(bars)
    close = bars["close"].astype(float)
    target = (close.shift(-1) > close).astype(int)

    models_by_end = {}
    for ws in range(0, n - 2000, 500):
        we = ws + 2000
        fd = pd.concat([features.iloc[ws:we], target.iloc[ws:we].to_frame("t")], axis=1).dropna()
        if len(fd) < 200: continue
        Xt = fd.drop(columns=["t"]); yt = fd["t"].astype(int)
        cols = list(Xt.columns); pr = yt.mean()
        sw = (1-pr)/max(pr, 0.01) if 0.01 < pr < 0.99 else 1.0
        try:
            m = lgb.LGBMClassifier(n_estimators=200, max_depth=6, learning_rate=0.05,
                min_child_samples=50, subsample=0.8, colsample_bytree=0.8,
                reg_alpha=0.01, reg_lambda=0.01, scale_pos_weight=sw,
                random_state=42, verbose=-1)
            m.fit(Xt, yt, eval_set=[(Xt, yt)], eval_metric="auc")
            models_by_end[we] = (cols, m)
        except Exception as e:
            logger.warning(f"  Train fail: {e}")
    if not models_by_end: return {"trades": 0, "error": "no models"}

    preds = []
    for bi in range(ts, te):
        selected = None; sc = None
        for wend, (c, mm) in sorted(models_by_end.items()):
            if wend <= bi: selected = mm; sc = c
            else: break
        if selected is None: continue
        fs = features.iloc[:bi+1]
        if len(fs) < 5: continue
        row = fs.iloc[-1:]; miss = set(sc) - set(row.columns)
        for c in miss: row[c] = np.nan
        row = row[sc]
        if row.isnull().any(axis=1).iloc[0]: continue
        try:
            prob = float(selected.predict_proba(row)[0, 1])
            actual = 1 if bi+1<n and float(close.iloc[bi+1]) > float(close.iloc[bi]) else 0
            preds.append((bi, prob, actual))
        except: continue

    if len(preds) < 10:
        return {"trades": 0, "error": f"only {len(preds)} preds"}
    pp = np.array([p[1] for p in preds]); pa = np.array([p[2] for p in preds])
    pd_ = (pp > 0.5).astype(int); acc = float((pd_ == pa).mean())
    try: auc = roc_auc_score(pa, pp)
    except: auc = 0.5

    cash = capital; positions = []; trades = 0; wins = 0; losses = 0
    eq_curve = []; peak = capital; max_dd = 0.0

    for bi, prob, _ in preds:
        cp = float(close.iloc[bi])
        if prob < 0.45 or prob > 0.55:
            pass  # can continue to trade
        else:
            continue
        if positions: continue

        direction = "LONG" if prob > 0.55 else "SHORT"
        atr_v = float(pd.concat([(bars["high"]-bars["low"]).abs(),
            (bars["high"]-bars["close"].shift(1)).abs(),
            (bars["low"]-bars["close"].shift(1)).abs()],
            axis=1).max(axis=1).ewm(span=14).mean().iloc[bi])
        ema50 = float(close.ewm(span=50).mean().iloc[bi])
        if direction == "LONG":
            stop = max(cp - 3*atr_v, ema50 - 0.5*atr_v); tgt = cp + (cp-stop)*2
        else:
            stop = min(cp + 3*atr_v, ema50 + 0.5*atr_v); tgt = cp - abs(cp-stop)*2

        pv = capital * 0.50 * 2.0; sz = pv / cp
        cash -= pv * (1+fee)
        positions.append({"side": direction, "entry": cp, "stop": stop, "target": tgt, "size": sz})
        trades += 1
        pv2 = sum(p["size"]*cp if p["side"]=="LONG" else p["size"]*(2*p["entry"]-cp) for p in positions)
        eq = cash + pv2; eq_curve.append(eq); peak = max(peak, eq)
        max_dd = max(max_dd, (peak-eq)/peak)

    for p in positions:
        cf = float(close.iloc[-1])
        if (p["side"]=="LONG" and cf>p["entry"]) or (p["side"]=="SHORT" and cf<p["entry"]): wins += 1
        else: losses += 1

    fin = cash + sum(max(0, p["size"]*float(close.iloc[-1]) if p["side"]=="LONG"
                         else p["size"]*(2*p["entry"]-float(close.iloc[-1]))) for p in positions)
    ret = (fin-capital)/capital*100; wr = wins/trades*100 if trades else 0
    es = pd.Series(eq_curve) if eq_curve else pd.Series([capital])
    dr = es.pct_change().dropna()
    sh = float(dr.mean()*252/(dr.std()*np.sqrt(252)+1e-10))
    return {"trades": trades, "wins": wins, "losses": losses, "return_pct": round(ret,2),
            "win_rate": round(wr,1), "sharpe": round(sh,3), "max_dd_pct": round(max_dd*100,2),
            "accuracy_pct": round(acc*100,1), "auc": round(auc,4), "n_predictions": len(preds)}
