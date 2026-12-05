import sys
import time
import requests
from datetime import datetime
from binance.spot import Spot

# ============================================
#           ⚙️  قسم الضبط (عدّل هنا فقط)
# ============================================
BOT_TOKEN = ""      # ← ضع توكن البوت هنا (من BotFather)
CHAT_ID   = ""      # ← ضع رقم الدردشة هنا (من getUpdates)
# ============================================

# إعدادات المراقبة (يمكنك تعديلها إن أردت)
FLOW_THRESHOLD_USDT = 150_000   # عتبة التنبيه بالدولار
TOP_N_SYMBOLS       = 50        # عدد الأزواج المراقبة
TRADES_LIMIT        = 200       # عدد الصفقات لقياس التدفق
MAX_ALERTS_PER_RUN  = 3         # أقصى تنبيهات في التشغيل الواحد

# التحقق من الإعدادات
if not BOT_TOKEN or not CHAT_ID:
    print("❌ خطأ: لم تملأ قسم الضبط في أعلى الملف.")
    print("   - BOT_TOKEN: ضع توكن البوت من BotFather")
    print("   - CHAT_ID: ضع رقم الدردشة من getUpdates")
    sys.exit(1)

client = Spot()


def send_message(text: str):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {"chat_id": CHAT_ID, "text": text, "parse_mode": "Markdown"}
    try:
        requests.post(url, json=payload, timeout=15).raise_for_status()
    except Exception as e:
        print(f"فشل الإرسال: {e}")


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
    symbols = get_top_symbols()
    results = {}
    for sym in symbols:
        try:
            results[sym] = calculate_net_flow(sym)
        except Exception as e:
            print(f"خطأ {sym}: {e}")
        time.sleep(0.05)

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
