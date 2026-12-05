import os
import time
import requests
from datetime import datetime

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]

# ⚙️ الإعدادات
FLOW_THRESHOLD_USDT = 150_000
TOP_N_SYMBOLS       = 50
TRADES_LIMIT        = 200
MAX_ALERTS_PER_RUN  = 3

# 🔴 النطاق البديل الذي لا يطبق الحظر الجغرافي على البيانات العامة
BASE_URL = "https://data-api.binance.vision"

if not BOT_TOKEN or not CHAT_IDS:
    print("❌ خطأ: BOT_TOKEN أو CHAT_ID غير موجود.")
    exit(1)

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 SpotFlowScanner/1.0"})

def send_message(text: str):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    for chat_id in CHAT_IDS:
        try:
            res = session.post(url, json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}, timeout=15)
            if res.status_code == 429:
                time.sleep(5)
                session.post(url, json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}, timeout=15)
        except Exception as e:
            print(f"فشل الإرسال إلى {chat_id}: {e}")
        time.sleep(1.5)

def get_top_symbols():
    try:
        res = session.get(f"{BASE_URL}/api/v3/ticker/24hr", timeout=15)
        res.raise_for_status()
        tickers = res.json()
        usdt = [(t["symbol"], float(t["quoteVolume"])) for t in tickers if t["symbol"].endswith("USDT")]
        usdt.sort(key=lambda x: x[1], reverse=True)
        return [s for s, _ in usdt[:TOP_N_SYMBOLS]]
    except Exception as e:
        print(f"❌ فشل جلب العملات: {e}")
        return []

def calculate_net_flow(symbol: str):
    try:
        res = session.get(f"{BASE_URL}/api/v3/trades", params={"symbol": symbol, "limit": TRADES_LIMIT}, timeout=10)
        res.raise_for_status()
        trades = res.json()
        buy = sell = 0.0
        for t in trades:
            val = float(t["qty"]) * float(t["price"])
            if t["isBuyerMaker"]:
                sell += val
            else:
                buy += val
        return buy - sell, buy, sell
    except Exception:
        return None

def run_once():
    print("📡 بدء فحص تدفق السيولة عبر data-api...")
    symbols = get_top_symbols()
    if not symbols:
        print("ℹ️ لا توجد عملات متاحة.")
        return

    results = {}
    for sym in symbols:
        res = calculate_net_flow(sym)
        if res:
            results[sym] = res
        time.sleep(0.2)

    if not results:
        print("ℹ️ لم يتم جلب أي بيانات.")
        return

    sorted_res = sorted(results.items(), key=lambda x: abs(x[1][0]), reverse=True)
    sent = 0
    for sym, (net, buy, sell) in sorted_res:
        if sent >= MAX_ALERTS_PER_RUN or abs(net) < FLOW_THRESHOLD_USDT:
            break
        direction = "🟢 *دخول سيولة*" if net > 0 else "🔴 *خروج سيولة*"
        msg = f"{direction} على *{sym}*\nصافي التدفق: `{net:+,.0f}` USDT"
        send_message(msg)
        sent += 1

    ts = datetime.utcnow().strftime("%H:%M UTC")
    top_in = [f"• {s}: `{n:+,.0f}`" for s, (n, _, _) in sorted_res[:3] if n > 0]
    top_out = [f"• {s}: `{n:+,.0f}`" for s, (n, _, _) in sorted_res[-3:] if n < 0]
    
    if top_in or top_out:
        report = (
            f"📊 *تقرير سريع* — `{ts}`\n\n"
            "*🟢 دخول:*\n" + ("\n".join(top_in) or "لا يوجد") +
            "\n\n*🔴 خروج:*\n" + ("\n".join(top_out) or "لا يوجد")
        )
        send_message(report)
    print("✅ انتهى التشغيل.")

if __name__ == "__main__":
    run_once()
