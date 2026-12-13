import os
import time
import requests
from datetime import datetime

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]

BINANCE_BASE = "https://data-api.binance.vision"
STABLE_COINS = {"USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDE", "USDP", "USDD", "EUR", "USD1", "BFUSD", "RWUSD"}

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 LiquidityScanner/1.0"})

def send_telegram(message):
    if not BOT_TOKEN or not CHAT_IDS: return False
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    success = False
    for chat_id in CHAT_IDS:
        try:
            payload = {"chat_id": chat_id, "text": message, "parse_mode": "HTML", "disable_web_page_preview": True}
            res = session.post(url, json=payload, timeout=15)
            if res.status_code == 429:
                time.sleep(res.json().get("parameters", {}).get("retry_after", 5))
                session.post(url, json=payload, timeout=15)
            success = True
        except: pass
        time.sleep(1.5)
    return success

def format_money(amount):
    if amount >= 1_000_000_000: return f"${amount/1_000_000_000:.2f}B"
    if amount >= 1_000_000: return f"${amount/1_000_000:.2f}M"
    if amount >= 1_000: return f"${amount/1_000:.1f}K"
    return f"${amount:.0f}"

def main():
    print("🌍 بدء ماسح السيولة الشامل...")
    try:
        res = session.get(f"{BINANCE_BASE}/api/v3/ticker/24hr", timeout=15)
        res.raise_for_status()
        tickers = res.json()

        valid_coins = []
        for t in tickers:
            symbol = t["symbol"]
            if not symbol.endswith("USDT"): continue
            base_coin = symbol.replace("USDT", "")
            if base_coin in STABLE_COINS: continue
            quote_vol = float(t["quoteVolume"])
            if quote_vol < 1_000_000: continue

            valid_coins.append({
                "symbol": base_coin, "price": float(t["lastPrice"]),
                "change": float(t["priceChangePercent"]), "volume": quote_vol
            })

        valid_coins.sort(key=lambda x: x["volume"], reverse=True)
        top_liquidity = valid_coins[:10]

        valid_coins.sort(key=lambda x: x["change"], reverse=True)
        top_gainers = valid_coins[:5]
        
        valid_coins.sort(key=lambda x: x["change"])
        top_losers = valid_coins[:5]

        now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
        msg = f"🌍 <b>سكانر السيولة الشامل (Binance)</b>\n🕒 {now}\n━━━━━━━━━━━━━━━━━━\n\n"

        msg += "🔥 <b>أعلى 10 عملات من حيث السيولة (24س):</b>\n"
        for i, c in enumerate(top_liquidity, 1):
            msg += f"{i}. <b>{c['symbol']}</b> | {format_money(c['volume'])} | {c['change']:+.2f}%\n"

        msg += "\n🚀 <b>أقوى 5 عملات صاعدة:</b>\n"
        for i, c in enumerate(top_gainers, 1):
            msg += f"{i}. <b>{c['symbol']}</b> | {c['change']:+.2f}% | {format_money(c['volume'])}\n"

        msg += "\n🩸 <b>أقوى 5 عملات هابطة:</b>\n"
        for i, c in enumerate(top_losers, 1):
            msg += f"{i}. <b>{c['symbol']}</b> | {c['change']:+.2f}% | {format_money(c['volume'])}\n"

        msg += "\n⚠️ <i>البيانات من Binance Spot.</i>"

        if send_telegram(msg):
            print("✅ تم إرسال التقرير بنجاح.")
    except Exception as e:
        print(f"❌ خطأ: {e}")

if __name__ == "__main__":
    main()
