import os
import time
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

BOT_TOKEN = os.environ["BOT_TOKEN"].strip()
CHAT_ID = os.environ["CHAT_ID"].strip()

BASE_URL = "https://fapi.binance.com"
COOLDOWN_SEC = int(os.getenv("COOLDOWN_SEC", "900"))
POLL_INTERVAL_SEC = int(os.getenv("POLL_INTERVAL_SEC", "45"))
MAX_WORKERS = int(os.getenv("MAX_WORKERS", "10"))

# عتبات الفلاتر (مستوحاة من Orion Screener)
MIN_QUOTE_VOL_24H = float(os.getenv("MIN_QUOTE_VOL_24H", "20000000"))
MOVE_5M_PCT = float(os.getenv("MOVE_5M_PCT", "3.0"))
OI_SPIKE_PCT = float(os.getenv("OI_SPIKE_PCT", "5.0"))
HIGH_FUNDING_ABS = float(os.getenv("HIGH_FUNDING_ABS", "0.0008"))

EXCLUDED_BASES = {
    "USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDE", "USDP", "USDD", "EUR"
}

last_alert_ts = {}
prev_oi = {}

session = requests.Session()
session.headers.update({"User-Agent": "CryptoOIFlowAlerts/1.0"})


def send_tg(text: str) -> None:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": text,
        "disable_web_page_preview": True,
    }
    try:
        r = session.post(url, json=payload, timeout=15)
        if not r.ok:
            print(f"Telegram error {r.status_code}: {r.text}")
    except Exception as e:
        print("Telegram request failed:", e)


def fetch_json(path: str, params=None):
    r = session.get(f"{BASE_URL}{path}", params=params, timeout=15)
    r.raise_for_status()
    return r.json()


def is_valid_usdt_perp(symbol: str) -> bool:
    if not symbol.endswith("USDT"):
        return False
    base = symbol[:-4]
    return base not in EXCLUDED_BASES


def check_symbol(ticker: dict):
    sym = ticker.get("symbol", "")
    if not is_valid_usdt_perp(sym):
        return None

    qvol = float(ticker.get("quoteVolume", 0.0) or 0.0)
    if qvol < MIN_QUOTE_VOL_24H:
        return None

    price = float(ticker.get("lastPrice", 0.0) or 0.0)
    now = time.time()
    if now - last_alert_ts.get(sym, 0.0) < COOLDOWN_SEC:
        return None

    reasons = []
    chg_5m = 0.0
    funding = 0.0

    # 1) Big Movers (آخر شمعة 5m)
    try:
        kl = fetch_json("/fapi/v1/klines", {"symbol": sym, "interval": "5m", "limit": 2})
        if kl and len(kl) >= 1:
            o = float(kl[-1][1])
            c = float(kl[-1][4])
            chg_5m = ((c - o) / o * 100.0) if o else 0.0
            if abs(chg_5m) >= MOVE_5M_PCT:
                reasons.append(f"5m Move {chg_5m:+.2f}%")
    except Exception:
        pass

    # 2) OI Spike مقارنة بالقراءة السابقة
    try:
        oi_data = fetch_json("/fapi/v1/openInterest", {"symbol": sym})
        oi = float(oi_data.get("openInterest", 0.0) or 0.0)
        if sym in prev_oi and prev_oi[sym] > 0 and oi > 0:
            oi_chg = (oi - prev_oi[sym]) / prev_oi[sym] * 100.0
            if oi_chg >= OI_SPIKE_PCT:
                reasons.append(f"OI Spike {oi_chg:+.2f}%")
        if oi > 0:
            prev_oi[sym] = oi
    except Exception:
        pass

    # 3) High Funding
    try:
        fr_data = fetch_json("/fapi/v1/premiumIndex", {"symbol": sym})
        funding = float(fr_data.get("lastFundingRate", 0.0) or 0.0)
        if abs(funding) >= HIGH_FUNDING_ABS:
            reasons.append(f"Funding {funding * 100:+.4f}%")
    except Exception:
        pass

    # 4) High Volume (تأكيد إضافي عند وجود إشارة أخرى)
    if reasons and qvol >= MIN_QUOTE_VOL_24H * 2:
        reasons.append(f"Vol24h ${qvol / 1e6:.1f}M")

    if not reasons:
        return None

    last_alert_ts[sym] = now
    direction = "🟢" if chg_5m >= 0 else "🔴"
    return (
        f"{direction} <b>{sym}</b> | Price: <code>${price}</code>\n"
        f"Triggers: {' • '.join(reasons)}\n"
        f"Funding: <code>{funding * 100:+.4f}%</code> | Vol24h: <code>${qvol / 1e6:.1f}M</code>"
    )


def send_tg_html(text: str) -> None:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    try:
        r = session.post(url, json=payload, timeout=15)
        if not r.ok:
            print(f"Telegram HTML error {r.status_code}: {r.text}")
    except Exception as e:
        print("Telegram HTML request failed:", e)


def main():
    send_tg("✅ Crypto OI & Flow Alerts scanner is online.")
    while True:
        started = time.time()
        try:
            tickers = fetch_json("/fapi/v1/ticker/24hr")
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                futures = [ex.submit(check_symbol, t) for t in tickers]
                for fut in as_completed(futures):
                    msg = fut.result()
                    if msg:
                        send_tg_html(msg)
        except Exception as e:
            print("Loop error:", e)

        elapsed = time.time() - started
        sleep_for = max(5.0, POLL_INTERVAL_SEC - elapsed)
        time.sleep(sleep_for)


if __name__ == "__main__":
    main()
