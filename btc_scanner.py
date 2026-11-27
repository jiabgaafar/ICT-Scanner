import os
from datetime import datetime
import requests
import pandas as pd
import mplfinance as mpf
import io

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]
EVENT_NAME = os.getenv("GITHUB_EVENT_NAME", "")

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 BTC_Scanner/1.0"})

TG_BASE      = "https://api.telegram.org/bot"
BINANCE_BASE = "https://data-api.binance.vision/api/v3"
BYBIT_BASE   = "https://api.bybit.com"

# --- إرسال النصوص ---
def send_telegram(message):
    if not BOT_TOKEN or not CHAT_IDS: return False
    url = f"{TG_BASE}{BOT_TOKEN}/sendMessage"
    success = False
    for chat_id in CHAT_IDS:
        payload = {"chat_id": chat_id, "text": message, "parse_mode": "HTML"}
        try:
            if session.post(url, json=payload, timeout=15).json().get("ok"):
                print(f"✅ تم إرسال النص إلى: {chat_id}")
                success = True
        except Exception: pass
    return success

# --- إرسال الصور ---
def send_telegram_photo(photo_buf, caption, chat_id):
    photo_buf.seek(0)
    url = f"{TG_BASE}{BOT_TOKEN}/sendPhoto"
    files = {'photo': ('btc_chart.png', photo_buf, 'image/png')}
    data = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"}
    try:
        if session.post(url, data=data, files=files, timeout=15).json().get("ok"):
            print(f"✅ تم إرسال الصورة إلى: {chat_id}")
            return True
    except Exception: pass
    return False

# --- توليد شارت البيتكوين ---
def generate_btc_chart():
    try:
        res = session.get(f"{BINANCE_BASE}/klines", params={"symbol": "BTCUSDT", "interval": "5m", "limit": 50}, timeout=10).json()
        if not isinstance(res, list): return None

        df = pd.DataFrame(res, columns=['time', 'open', 'high', 'low', 'close', 'volume', 'close_time', 'qav', 'num_trades', 'tbbav', 'tbqav', 'ignore'])
        df['time'] = pd.to_datetime(df['time'].astype(int), unit='ms')
        df.set_index('time', inplace=True)
        
        for col in ['open', 'high', 'low', 'close', 'volume']:
            df[col] = df[col].astype(float)

        mc = mpf.make_marketcolors(up='#00ff88', down='#ff3333', edge='inherit', wick='inherit', volume='in')
        s  = mpf.make_mpf_style(marketcolors=mc, gridstyle=':', y_on_right=True, facecolor='#131722', edgecolor='#131722')

        buf = io.BytesIO()
        mpf.plot(df, type='candle', style=s, volume=True, savefig=dict(fname=buf, format='png', dpi=100, bbox_inches='tight'))
        buf.seek(0)
        return buf
    except Exception as e:
        print(f"فشل توليد الشارت: {e}")
        return None

# ================== فحص حركة السعر والسيولة (Spot/Futures) ==================
def check_btc_price_and_volume():
    alerts = []
    try:
        # جلب بيانات شمعة 5 دقائق للبيتكوين من Binance
        res = session.get(f"{BINANCE_BASE}/klines", params={"symbol": "BTCUSDT", "interval": "5m", "limit": 7}, timeout=8).json()
        if not isinstance(res, list) or len(res) < 7: return alerts

        current = res[-2] # الشمعة المغلقة
        previous = res[:-2]
        
        open_p = float(current[1])
        close_p = float(current[4])
        vol_5m = float(current[5]) # حجم التداول بالبيتكوين
        quote_vol_5m = float(current[7]) # حجم التداول بالدولار
        
        avg_vol = sum(float(c[5]) for c in previous) / len(previous)
        avg_quote_vol = sum(float(c[7]) for c in previous) / len(previous)
        
        if open_p <= 0 or avg_vol <= 0: return alerts

        price_change = ((close_p - open_p) / open_p) * 100
        vol_mult = quote_vol_5m / avg_quote_vol

        # شروط البيتكوين: سيولة 5 دقائق تتجاوز 10 مليون دولار، وحركة سعرية 0.2%، وسيولة أعلى من المتوسط بـ 1.5 مرة
        if quote_vol_5m > 10000000 and vol_mult >= 1.5:
            if price_change >= 0.2:
                alerts.append({"text": f"🚀 <b>انفجار شرائي — البيتكوين (BTC)</b>\n💵 السعر: <code>${close_p:,.2f}</code> (<b>+{price_change:.2f}%</b>)\n🔥 السيولة (5د): <b>${quote_vol_5m:,.0f}</b> (<b>{vol_mult:.1f}x</b> من المتوسط)"})
            elif price_change <= -0.2:
                alerts.append({"text": f"🩸 <b>انفجار بيعي — البيتكوين (BTC)</b>\n💵 السعر: <code>${close_p:,.2f}</code> (<b>{price_change:.2f}%</b>)\n💸 السيولة (5د): <b>${quote_vol_5m:,.0f}</b> (<b>{vol_mult:.1f}x</b> من المتوسط)"})
    except Exception as e:
        print(f"خطأ في فحص سعر البيتكوين: {e}")
    return alerts

# ================== فحص العقود المفتوحة (OI) ==================
def check_btc_oi():
    alerts = []
    try:
        # جلب تغيرات العقود المفتوحة من Bybit
        res = session.get(f"{BYBIT_BASE}/v5/market/open-interest", params={"category": "linear", "symbol": "BTCUSDT", "intervalTime": "5min", "limit": 2}, timeout=8).json()
        data_list = res.get("result", {}).get("list", [])
        
        if len(data_list) >= 2:
            new_oi = float(data_list[0]["openInterest"])
            old_oi = float(data_list[1]["openInterest"])
            
            if old_oi > 0:
                oi_change = ((new_oi - old_oi) / old_oi) * 100
                # تغير بنسبة 0.5% في عقود البيتكوين يعتبر ضخماً جداً
                if oi_change >= 0.5:
                    alerts.append({"text": f"🟢 <b>تدفق عقود ضخم (OI) — BTC</b>\n📈 ارتفاع OI (5د): <b>+{oi_change:.2f}%</b>\n💰 العقود المفتوحة: <b>{new_oi:,.0f} BTC</b>"})
                elif oi_change <= -0.5:
                    alerts.append({"text": f"🔴 <b>تصفية عقود (OI) — BTC</b>\n📉 انخفاض OI (5د): <b>{oi_change:.2f}%</b>\n💰 العقود المفتوحة: <b>{new_oi:,.0f} BTC</b>"})
    except Exception as e:
        print(f"خطأ في فحص عقود البيتكوين: {e}")
    return alerts

# ================== التشغيل الرئيسي ==================
def main():
    print("🚀 بدء رادار البيتكوين (BTC) فقط...")
    
    price_alerts = check_btc_price_and_volume()
    oi_alerts = check_btc_oi()
    
    all_alerts = price_alerts + oi_alerts

    if all_alerts:
        print(f"📊 تم رصد {len(all_alerts)} حركة في البيتكوين. جاري توليد الشارت...")
        chart_image = generate_btc_chart()
        
        for alert in all_alerts:
            for chat_id in CHAT_IDS:
                if chart_image:
                    send_telegram_photo(chart_image, alert['text'], chat_id)
                else:
                    send_telegram(alert['text'])
    else:
        print("ℹ️ البيتكوين هادئ حالياً. لا توجد حركة سيولة قوية.")
        if EVENT_NAME == "workflow_dispatch":
            send_telegram("✅ <b>رادار البيتكوين يعمل!</b>\nتم الفحص بنجاح، والبيتكوين مستقر حالياً (لا توجد سيولة غير طبيعية).")

if __name__ == "__main__":
    main()
