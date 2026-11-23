import requests
from datetime import datetime

# ⚠️ 1. ضع التوكن الخاص بك هنا (بين علامات التنصيص)
BOT_TOKEN = "8557681859:AAFKMBGxvtik8ge-Hsrw9wUeZw7f65J40aQ"

# ⚠️ 2. ضع رقم الآيدي الخاص بك هنا (بين علامات التنصيص)
CHAT_ID = "7624036216"

def send_telegram(message):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {"chat_id": CHAT_ID, "text": message, "parse_mode": "HTML"}
    try:
        requests.post(url, json=payload)
    except:
        pass

def scan_market():
    now = datetime.now().strftime("%H:%M:%S")
    print(f"[{now}] ⏳ جاري مسح السوق...")
    
    url_ticker = "https://fapi.binance.com/fapi/v1/ticker/24hr"
    try:
        response = requests.get(url_ticker)
        tickers = response.json()
    except Exception as e:
        print("❌ خطأ في الاتصال بـ Binance.")
        return

    # ترتيب العملات حسب أعلى حجم تداول
    tickers.sort(key=lambda x: float(x["quoteVolume"]), reverse=True)
    top_symbols = [t["symbol"] for t in tickers if t["symbol"].endswith("USDT")][:15]

    alerts_found = 0

    for symbol in top_symbols:
        # جلب تاريخ الفائدة المفتوحة (آخر 5 دقائق)
        url_oi = f"https://fapi.binance.com/futures/data/openInterestHist?symbol={symbol}&period=5m&limit=2"
        try:
            oi_data = requests.get(url_oi).json()
            
            if len(oi_data) == 2:
                old_oi = float(oi_data[0]["sumOpenInterest"])
                new_oi = float(oi_data[1]["sumOpenInterest"])
                
                # حساب نسبة التغير
                change_pct = ((new_oi - old_oi) / old_oi) * 100
                
                # إذا ارتفعت الفائدة المفتوحة أكثر من 1.5% في 5 دقائق
                if change_pct >= 1.5:
                    msg = f"🚨 <b>تنبيه سيولة!</b>\nالعملة: <b>#{symbol}</b>\nارتفاع OI: <b>+{change_pct:.2f}%</b> (5 دقائق)"
                    send_telegram(msg)
                    print(f"✅ {symbol}: +{change_pct:.2f}%")
                    alerts_found += 1
        except:
            pass # تجاهل الأخطاء للعملات التي لا تملك بيانات

    if alerts_found == 0:
        print(f"[{now}] 🔍 لا توجد انفجارات سيولة حالياً.")

# تشغيل الكود
scan_market()
