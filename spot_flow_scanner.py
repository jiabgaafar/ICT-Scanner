import os
import sys
import time
import requests
from datetime import datetime
from binance.spot import Spot

# 🔴 قراءة الأسرار من GitHub (بدون كتابة التوكن يدوياً)
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]

# ⚙️ إعدادات المراقبة
FLOW_THRESHOLD_USDT = 150_000   # عتبة التنبيه بالدولار (150 ألف دولار)
TOP_N_SYMBOLS       = 50        # عدد الأزواج المراقبة (أعلى 50 عملة سيولة)
TRADES_LIMIT        = 200       # عدد الصفقات لقياس التدفق
MAX_ALERTS_PER_RUN  = 3         # أقصى تنبيهات في التشغيل الواحد

if not BOT_TOKEN or not CHAT_IDS:
    print("❌ خطأ: BOT_TOKEN أو CHAT_ID غير موجود في إعدادات GitHub.")
    sys.exit(1)

client = Spot()

def send_message(text: str):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    for chat_id in CHAT_IDS:
        payload = {"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}
        try:
            res = requests.post(url, json=payload, timeout=15)
            if res.status_code == 429:
                retry = res.json().get("parameters", {}).get("retry_after", 5)
                time.sleep(retry)
                requests.post(url, json=payload, timeout=15)
        except Exception as e:
            print(f"فشل الإرسال إلى {chat_id}: {e}")
        time.sleep(1.5) # تأخير بين الرسائل لتجنب الحظر

def get_top_symbols():
    tickers = client.ticker_24hr()
    usdt = [(t["symbol"], float(t["quoteVolume"])) for t in tickers if t["symbol"].endswith("USDT")]
    usdt.sort(key=lambda x: x[1], reverse=True)
    return [s for s, _ in usdt[:TOP_N_SYMBOLS]]

def calculate_net_flow(symbol: str):
    trades = client.trades(symbol=symbol, limit=TRADES_LIMIT)
    buy = sell = 0.0
    for t in trades:
        val = float(t["qty"]) * float(t["price"])
        if t["isBuyerMaker"]:
            sell += val
        else:
            buy += val
    return buy - sell, buy, sell

def run_once():
    print("📡 بدء فحص تدفق السيولة (Flow) عبر الصفقات...")
    try:
        symbols = get_top_symbols()
    except Exception as e:
        print(f"❌ فشل جلب العملات: {e}")
        return

    results = {}
    for sym in symbols:
        try:
            results[sym] = calculate_net_flow(sym)
        except Exception as e:
            print(f"خطأ {sym}: {e}")
        time.sleep(0.2) # تأخير لتجنب حظر Binance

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
