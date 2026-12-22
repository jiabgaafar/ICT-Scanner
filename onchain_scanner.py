import os
import time
import threading
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

BOT_TOKEN = os.environ["BOT_TOKEN"].strip()
CHAT_ID = os.environ["CHAT_ID"].strip()

BASE_URL = "https://fapi.binance.com"

COOLDOWN_SEC = int(os.getenv("COOLDOWN_SEC", "900"))
POLL_INTERVAL_SEC = int(os.getenv("POLL_INTERVAL_SEC", "45"))
MAX_WORKERS = int(os.getenv("MAX_WORKERS", "10"))

# عتبات الفلاتر
MIN_QUOTE_VOL_24H = float(os.getenv("MIN_QUOTE_VOL_24H", "20000000"))
MOVE_5M_PCT = float(os.getenv("MOVE_5M_PCT", "3.0"))
OI_SPIKE_PCT = float(os.getenv("OI_SPIKE_PCT", "5.0"))
HIGH_FUNDING_ABS = float(os.getenv("HIGH_FUNDING_ABS", "0.0008"))
RVOL_5M_MIN = float(os.getenv("RVOL_5M_MIN", "2.0"))
CROWDED_RATIO = float(os.getenv("CROWDED_RATIO", "0.75"))
CONTEXT_ENABLED = os.getenv("CONTEXT_ENABLED", "1") == "1"

EXCLUDED_BASES = {
    "USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDE", "USDP", "USDD", "EUR"
}

last_alert_ts = {}
prev_oi = {}

# جلسة تيليجرام منفصلة
_tg_session = requests.Session()
_tg_session.headers.update({"User-Agent": "CryptoOIFlowAlerts/2.0"})

# جلسة لكل خيط لطلبات Binance
_local = threading.local()

def get_session():
    if not hasattr(_local, "session"):
        s = requests.Session()
        s.headers.update({"User-Agent": "CryptoOIFlowAlerts/2.0"})
        _local.session = s
    return _local.session

def fetch_json(path: str, params=None):
    r = get_session().get(f"{BASE_URL}{path}", params=params, timeout=15)
    r.raise_for_status()
    return r.json()

def send_tg_html(text: str) -> None:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    for _ in range(2):
        try:
            r = _tg_session.post(url, json=payload, timeout=15)
            if r.status_code == 429:
                time.sleep(min(int(r.headers.get("Retry-After", "1")), 5))
                continue
            if not r.ok:
                print(f"Telegram HTML error {r.status_code}: {r.text}")
            return
        except Exception as e:
            print("Telegram HTML request failed:", e)
            return

def is_valid_usdt_perp(symbol: str) -> bool:
    if not symbol.endswith("USDT"):
        return False
    base = symbol[:-4]
    return base not in EXCLUDED_BASES

def get_funding_map():
    try:
        premium = fetch_json("/fapi/v1/premiumIndex")
        return {
            x.get("symbol"): float(x.get("lastFundingRate", 0.0) or 0.0)
            for x in premium if x.get("symbol")
        }
    except Exception as e:
        print("premiumIndex error:", e)
        return {}

def get_oi(symbol: str):
    try:
        d = fetch_json("/fapi/v1/openInterest", {"symbol": symbol})
        return float(d.get("openInterest", 0.0) or 0.0)
    except Exception:
        return None

def get_klines(symbol: str, interval: str, limit: int = 22):
    try:
        return fetch_json("/fapi/v1/klines", {
            "symbol": symbol, "interval": interval, "limit": limit
        })
    except Exception:
        return None

def get_long_short_ratio(symbol: str, period: str):
    try:
        d = fetch_json("/futures/data/globalLongShortAccountRatio", {
            "symbol": symbol, "period": period, "limit": 1
        })
        if d and len(d) > 0:
            return float(d[0]["longAccount"]), float(d[0]["shortAccount"])
    except Exception:
        pass
    return None, None

def get_oi_change(symbol: str, period: str):
    try:
        d = fetch_json("/futures/data/openInterestHist", {
            "symbol": symbol, "period": period, "limit": 2
        })
        if d and len(d) >= 2:
            prev = float(d[-2]["sumOpenInterest"])
            cur = float(d[-1]["sumOpenInterest"])
            if prev > 0:
                return (cur - prev) / prev * 100.0
    except Exception:
        pass
    return None

def rvol_from_klines(kl, completed: bool = True):
    if not kl or len(kl) < 21:
        return None
    try:
        if completed:
            # آخر شمعة مكتملة = kl[-2] (لأن kl[-1] هي الشمعة الحالية الجزئية)
            cur = float(kl[-2][7])  # quote asset volume
            prev_vols = [float(k[7]) for k in kl[-22:-2]] if len(kl) >= 22 else [float(k[7]) for k in kl[:-2]]
        else:
            cur = float(kl[-1][7])
            prev_vols = [float(k[7]) for k in kl[:-1]]
        if not prev_vols:
            return None
        avg = sum(prev_vols) / len(prev_vols)
        if avg > 0:
            return cur / avg
    except Exception:
        pass
    return None

def price_change_from_klines(kl):
    try:
        if kl and len(kl) >= 2:
            prev_close = float(kl[-2][4])
            cur_close = float(kl[-1][4])
            if prev_close > 0:
                return (cur_close - prev_close) / prev_close * 100.0
    except Exception:
        pass
    return None

def check_symbol(ticker: dict, funding_map: dict):
    sym = ticker.get("symbol", "")
    if not is_valid_usdt_perp(sym):
        return None

    qvol = float(ticker.get("quoteVolume", 0.0) or 0.0)
    if qvol < MIN_QUOTE_VOL_24H:
        return None

    price = float(ticker.get("lastPrice", 0.0) or 0.0)
    now = time.time()

    # تحديث OI قبل فحص الـ Cooldown حتى لا تبقى prev_oi قديمة
    oi = get_oi(sym)
    oi_chg_prev = None
    if oi is not None and oi > 0:
        if sym in prev_oi and prev_oi[sym] > 0:
            oi_chg_prev = (oi - prev_oi[sym]) / prev_oi[sym] * 100.0
        prev_oi[sym] = oi

    if now - last_alert_ts.get(sym, 0.0) < COOLDOWN_SEC:
        return None

    reasons = []
    funding = funding_map.get(sym, 0.0)
    chg_5m = None

    # 5m Klines: حركة 5m + RVOL 5m
    kl5 = get_klines(sym, "5m", 22)
    if kl5 and len(kl5) >= 1:
        o = float(kl5[-1][1])
        c = float(kl5[-1][4])
        chg_5m = ((c - o) / o * 100.0) if o else None
        if chg_5m is not None and abs(chg_5m) >= MOVE_5M_PCT:
            reasons.append(f"5m Move {chg_5m:+.2f}%")

    rvol_5m = rvol_from_klines(kl5, completed=True) if kl5 else None
    if rvol_5m is not None and rvol_5m >= RVOL_5M_MIN:
        reasons.append(f"RVOL5m {rvol_5m:.2f}x")

    if oi_chg_prev is not None and oi_chg_prev >= OI_SPIKE_PCT:
        reasons.append(f"OI Spike {oi_chg_prev:+.2f}%")

    if abs(funding) >= HIGH_FUNDING_ABS:
        reasons.append(f"Funding {funding * 100:+.4f}%")

    # نسبة الحسابات 5m (عدد المتداولين كنسبة)
    long5, short5 = get_long_short_ratio(sym, "5m")
    if long5 is not None:
        if long5 >= CROWDED_RATIO:
            reasons.append(f"Crowded Longs {long5 * 100:.0f}%")
        elif short5 is not None and short5 >= CROWDED_RATIO:
            reasons.append(f"Crowded Shorts {short5 * 100:.0f}%")

    if not reasons:
        return None

    # بيانات 15m و1h كسياق (تطلب فقط للرموز التي تحقق شرطاً)
    ctx_lines = []
    if CONTEXT_ENABLED:
        # 15m
        kl15 = get_klines(sym, "15m", 22)
        chg_15m = price_change_from_klines(kl15) if kl15 else None
        rvol_15m = rvol_from_klines(kl15, completed=True) if kl15 else None
        oi_15m = get_oi_change(sym, "15m")
        long15, short15 = get_long_short_ratio(sym, "15m")
        parts = []
        if chg_15m is not None:
            parts.append(f"{chg_15m:+.2f}%")
        if rvol_15m is not None:
            parts.append(f"RVOL {rvol_15m:.2f}x")
        if oi_15m is not None:
            parts.append(f"OI {oi_15m:+.2f}%")
        if long15 is not None:
            parts.append(f"L/S {long15 * 100:.0f}/{short15 * 100:.0f}")
        if parts:
            ctx_lines.append("15m: " + " | ".join(parts))

        # 1h
        kl1h = get_klines(sym, "1h", 22)
        chg_1h = price_change_from_klines(kl1h) if kl1h else None
        rvol_1h = rvol_from_klines(kl1h, completed=True) if kl1h else None
        oi_1h = get_oi_change(sym, "1h")
        long1h, short1h = get_long_short_ratio(sym, "1h")
        parts = []
        if chg_1h is not None:
            parts.append(f"{chg_1h:+.2f}%")
        if rvol_1h is not None:
            parts.append(f"RVOL {rvol_1h:.2f}x")
        if oi_1h is not None:
            parts.append(f"OI {oi_1h:+.2f}%")
        if long1h is not None:
            parts.append(f"L/S {long1h * 100:.0f}/{short1h * 100:.0f}")
        if parts:
            ctx_lines.append("1h: " + " | ".join(parts))

    # تحديد الأيقونة بناءً على المحرك
    if any("5m Move" in r for r in reasons):
        icon = "🟢" if (chg_5m is not None and chg_5m >= 0) else "🔴"
    elif abs(funding) >= HIGH_FUNDING_ABS:
        icon = "🔥" if funding > 0 else "🧊"
    else:
        icon = "⚪"

    lines = [
        f"{icon} <b>{sym}</b> | Price: <code>${price}</code>",
        f"Triggers: {' • '.join(reasons)}",
        f"Funding: <code>{funding * 100:+.4f}%</code> | Vol24h: <code>${qvol / 1e6:.1f}M</code>",
    ]
    if long5 is not None:
        lines.append(f"5m L/S: <code>{long5 * 100:.0f}% / {short5 * 100:.0f}%</code>")
    if ctx_lines:
        lines.extend(ctx_lines)

    last_alert_ts[sym] = now
    return "\n".join(lines)

def main():
    send_tg_html("✅ Crypto OI & Flow Alerts scanner v2 is online.")
    while True:
        started = time.time()
        try:
            funding_map = get_funding_map()
            tickers = fetch_json("/fapi/v1/ticker/24hr")
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                futures = [ex.submit(check_symbol, t, funding_map) for t in tickers]
                for fut in as_completed(futures):
                    try:
                        msg = fut.result()
                    except Exception as e:
                        print("Worker error:", e)
                        continue
                    if msg:
                        send_tg_html(msg)
                        time.sleep(0.05)  # حماية من حد Telegram
        except Exception as e:
            print("Loop error:", e)

        elapsed = time.time() - started
        sleep_for = max(5.0, POLL_INTERVAL_SEC - elapsed)
        time.sleep(sleep_for)

if __name__ == "__main__":
    main()
