import time
from typing import List, Dict, Optional

import requests

# =========================
# CONFIG
# =========================
TELEGRAM_BOT_TOKEN = "8781145198:AAHDi2iPWRaWi9yDx9AWrukJ-NxvUQ1h6bk"
TELEGRAM_CHAT_ID = "7549305246"  # numeric id as string

BASE_URL = "https://fapi.binance.com"   # Binance USDⓈ-M Futures
SYMBOLS = ["SOLUSDT", "XRPUSDT"]

TREND_TF = "15m"
ENTRY_TF = "5m"
FAST_EMA = 20
SLOW_EMA = 50
SCAN_INTERVAL = 20  # seconds

# avoid duplicate spam
last_sent = {}

# =========================
# HELPERS
# =========================
def get_klines(symbol: str, interval: str, limit: int = 200) -> List[Dict]:
    url = f"{BASE_URL}/fapi/v1/klines"
    params = {"symbol": symbol, "interval": interval, "limit": limit}
    r = requests.get(url, params=params, timeout=15)
    r.raise_for_status()
    data = r.json()

    out = []
    for row in data:
        out.append({
            "open_time": row[0],
            "open": float(row[1]),
            "high": float(row[2]),
            "low": float(row[3]),
            "close": float(row[4]),
            "volume": float(row[5]),
            "close_time": row[6],
        })
    return out

def ema(values: List[float], period: int) -> List[float]:
    if not values:
        return []
    k = 2 / (period + 1)
    result = [values[0]]
    for i in range(1, len(values)):
        result.append(values[i] * k + result[-1] * (1 - k))
    return result

def trend_side(klines: List[Dict]) -> str:
    closes = [x["close"] for x in klines]
    e_fast = ema(closes, FAST_EMA)
    e_slow = ema(closes, SLOW_EMA)

    if len(e_fast) < 3 or len(e_slow) < 3:
        return "NONE"

    if e_fast[-1] > e_slow[-1] and e_fast[-2] >= e_slow[-2]:
        return "BUY"
    if e_fast[-1] < e_slow[-1] and e_fast[-2] <= e_slow[-2]:
        return "SELL"
    return "NONE"

def send_telegram(text: str) -> None:
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text
    }
    r = requests.post(url, json=payload, timeout=15)
    r.raise_for_status()

def build_signal(symbol: str) -> Optional[Dict]:
    trend_klines = get_klines(symbol, TREND_TF, 220)
    entry_klines = get_klines(symbol, ENTRY_TF, 220)

    t_side = trend_side(trend_klines)
    if t_side == "NONE":
        return None

    closes = [x["close"] for x in entry_klines]
    vols = [x["volume"] for x in entry_klines]
    e_fast = ema(closes, FAST_EMA)
    e_slow = ema(closes, SLOW_EMA)

    if len(closes) < 60:
        return None

    last = entry_klines[-1]
    prev = entry_klines[-2]
    prev2 = entry_klines[-3]
    avg_vol = sum(vols[-20:]) / 20.0

    # BUY signal
    if (
        t_side == "BUY"
        and e_fast[-1] > e_slow[-1]
        and prev["low"] <= e_fast[-2] * 1.002
        and last["close"] > prev["high"]
        and last["volume"] >= avg_vol
    ):
        entry = last["close"]
        sl = min(prev["low"], prev2["low"])
        risk = entry - sl
        if risk <= 0:
            return None
        tp = entry + risk * 1.8

        return {
            "symbol": symbol,
            "side": "BUY",
            "entry": round(entry, 4),
            "sl": round(sl, 4),
            "tp": round(tp, 4),
            "reason": "15m uptrend + 5m pullback breakout"
        }

    # SELL signal
    if (
        t_side == "SELL"
        and e_fast[-1] < e_slow[-1]
        and prev["high"] >= e_fast[-2] * 0.998
        and last["close"] < prev["low"]
        and last["volume"] >= avg_vol
    ):
        entry = last["close"]
        sl = max(prev["high"], prev2["high"])
        risk = sl - entry
        if risk <= 0:
            return None
        tp = entry - risk * 1.8

        return {
            "symbol": symbol,
            "side": "SELL",
            "entry": round(entry, 4),
            "sl": round(sl, 4),
            "tp": round(tp, 4),
            "reason": "15m downtrend + 5m pullback breakdown"
        }

    return None

def format_message(sig: Dict) -> str:
    return (
        f"📡 Binance Futures Signal\n\n"
        f"Symbol: {sig['symbol']}\n"
        f"Side: {sig['side']}\n"
        f"Entry: {sig['entry']}\n"
        f"SL: {sig['sl']}\n"
        f"TP: {sig['tp']}\n"
        f"Reason: {sig['reason']}\n\n"
        f"Mode: SIGNAL ONLY"
    )

def should_send(symbol: str, side: str, candle_time: int) -> bool:
    key = f"{symbol}:{side}"
    old = last_sent.get(key)
    if old == candle_time:
        return False
    last_sent[key] = candle_time
    return True

def main():
    print("Signal bot started...")
    while True:
        try:
            for symbol in SYMBOLS:
                sig = build_signal(symbol)
                if not sig:
                    continue

                kl = get_klines(symbol, ENTRY_TF, 3)
                candle_time = kl[-1]["open_time"]

                if should_send(symbol, sig["side"], candle_time):
                    send_telegram(format_message(sig))
                    print(f"Signal sent: {symbol} {sig['side']}")

            time.sleep(SCAN_INTERVAL)

        except Exception as e:
            print("Error:", e)
            time.sleep(10)

if __name__ == "__main__":
    main()
