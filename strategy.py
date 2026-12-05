import pandas as pd
import numpy as np


def compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    tr = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low - close.shift()).abs()
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / period, adjust=False).mean()


def compute_supertrend(df: pd.DataFrame, period: int = 10, multiplier: float = 3.0):
    atr = compute_atr(df, period)
    hl2 = (df["high"] + df["low"]) / 2
    upper = hl2 + multiplier * atr
    lower = hl2 - multiplier * atr

    supertrend = [True] * len(df)   # True = bullish
    final_upper = upper.copy()
    final_lower = lower.copy()

    for i in range(1, len(df)):
        if lower.iloc[i] > final_lower.iloc[i - 1] or df["close"].iloc[i - 1] < final_lower.iloc[i - 1]:
            final_lower.iloc[i] = lower.iloc[i]
        else:
            final_lower.iloc[i] = final_lower.iloc[i - 1]

        if upper.iloc[i] < final_upper.iloc[i - 1] or df["close"].iloc[i - 1] > final_upper.iloc[i - 1]:
            final_upper.iloc[i] = upper.iloc[i]
        else:
            final_upper.iloc[i] = final_upper.iloc[i - 1]

        if supertrend[i - 1] and df["close"].iloc[i] < final_lower.iloc[i]:
            supertrend[i] = False
        elif not supertrend[i - 1] and df["close"].iloc[i] > final_upper.iloc[i]:
            supertrend[i] = True
        else:
            supertrend[i] = supertrend[i - 1]

    df["supertrend_bull"] = supertrend
    df["supertrend_line"] = [final_lower.iloc[i] if supertrend[i] else final_upper.iloc[i]
                             for i in range(len(df))]
    return df


def compute_rsi(df: pd.DataFrame, period: int = 14) -> pd.Series:
    delta = df["close"].diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def compute_ema(df: pd.DataFrame, period: int) -> pd.Series:
    return df["close"].ewm(span=period, adjust=False).mean()


def generate_signal(df: pd.DataFrame,
                    st_period: int = 10, st_mult: float = 3.0,
                    rsi_period: int = 14,
                    rsi_ob: float = 65, rsi_os: float = 35,
                    ema_fast: int = 20, ema_slow: int = 50) -> dict:
    """
    Returns signal dict:
      signal: 'BUY' | 'SELL' | 'HOLD'
      sl_pct: stop-loss % from entry
      tp_pct: take-profit % from entry
      atr: current ATR value
      rsi: current RSI
      price: current close price
    """
    if len(df) < 60:
        return {"signal": "HOLD", "reason": "Not enough candles"}

    df = compute_supertrend(df.copy(), st_period, st_mult)
    df["rsi"] = compute_rsi(df, rsi_period)
    df["ema_fast"] = compute_ema(df, ema_fast)
    df["ema_slow"] = compute_ema(df, ema_slow)
    df["atr"] = compute_atr(df, 14)

    curr = df.iloc[-1]
    prev = df.iloc[-2]

    price = curr["close"]
    atr = curr["atr"]
    rsi = curr["rsi"]

    # ATR-based SL/TP (dynamic)
    sl_atr_mult = 1.5
    tp_atr_mult = 3.0
    sl_pct = (atr * sl_atr_mult / price) * 100
    tp_pct = (atr * tp_atr_mult / price) * 100

    # Clamp SL between 0.5% – 3%, TP between 1% – 6%
    sl_pct = max(0.5, min(sl_pct, 3.0))
    tp_pct = max(1.0, min(tp_pct, 6.0))

    # ── BUY signal ──
    # Supertrend turns bullish + RSI coming out of oversold + EMA bullish
    buy = (
        curr["supertrend_bull"] and not prev["supertrend_bull"]   # ST flip up
        or (curr["supertrend_bull"] and rsi < rsi_os + 10)        # ST bull + RSI recovering
    ) and curr["ema_fast"] > curr["ema_slow"] and rsi < rsi_ob

    # ── SELL signal ──
    sell = (
        not curr["supertrend_bull"] and prev["supertrend_bull"]    # ST flip down
        or (not curr["supertrend_bull"] and rsi > rsi_ob - 10)    # ST bear + RSI elevated
    ) and curr["ema_fast"] < curr["ema_slow"] and rsi > rsi_os

    signal = "BUY" if buy else ("SELL" if sell else "HOLD")

    return {
        "signal": signal,
        "price": round(price, 2),
        "atr": round(atr, 2),
        "rsi": round(rsi, 2),
        "sl_pct": round(sl_pct, 3),
        "tp_pct": round(tp_pct, 3),
        "supertrend_bull": bool(curr["supertrend_bull"]),
        "ema_fast": round(curr["ema_fast"], 2),
        "ema_slow": round(curr["ema_slow"], 2),
    }
