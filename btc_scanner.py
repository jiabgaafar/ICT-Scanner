import os
from datetime import datetime
import requests
import pandas as pd
import mplfinance as mpf
import io

RAW_TOKEN = os.getenv("BOT_TOKEN", "").strip()
# تنظيف التوكن تلقائياً سواء كان رابطاً كاملاً أو رمزاً فقط
if "/bot" in RAW_TOKEN:
    BOT_TOKEN = RAW_TOKEN.split("/bot")[-1].strip("/")
else:
    BOT_TOKEN = RAW_TOKEN

RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]
EVENT_NAME = os.getenv("GITHUB_EVENT_NAME", "")

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 BTC_Scanner/1.0"})

TG_BASE  = "https://telegram.org"
OKX_BASE = "https://okx.com"

# --- إرسال النصوص ---
def send_telegram(message):
    if not BOT_TOKEN or not CHAT_IDS:
        print("❌ خطأ: BOT_TOKEN أو CHAT_ID فارغ في إعدادات Secrets!")
        return False
    url = f"{TG_BASE}{BOT_TOKEN}/sendMessage"
    success = False
    for chat_id in CHAT_IDS:
        payload = {"chat_id": chat_id, "text": message, "parse_mode": "HTML"}
        try:
            res = session.post(url, json=payload, timeout=15).json()
            if res.get("ok"):
                print(f"✅ تم إرسال النص إلى: {chat_id}")
                success = True
            else:
                print(f"❌ رفض تيليجرام الإرسال إلى ({chat_id}): {res}")
        except Exception as e:
            print(f"❌ خطأ في الاتصال بتيليجرام: {e}")
    return success

# --- إرسال الصور ---
def send_telegram_photo(photo_buf, caption, chat_id):
    photo_buf.seek(0)
    url = f"{TG_BASE}{BOT_TOKEN}/sendPhoto"
    files = {'photo': ('btc_chart.png', photo_buf, 'image/png')}
    data = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"}
    try:
        res = session.post(url, data=data, files=files, timeout=15).json()
        if res.get("ok"):
            print(f"✅ تم إرسال الصورة إلى: {chat_id}")
            return True
        else:
            print(f"❌ رفض تيليجرام إرسال الصورة إلى ({chat_id}): {res}")
    except Exception as e:
        print(f"❌ خطأ في إرسال الصورة: {e}")
    return False

# --- توليد شارت البيتكوين من OKX ---
def generate_btc_chart():
    try:
        res = session.get(f"{OKX_BASE}/api/v5/market/candles", params={"instId": "BTC-USDT-SWAP", "bar": "5m", "limit": 50}, timeout=10).json()
        raw_data = res.get("data", [])
        if not raw_data: return None

        raw_data.reverse()
        df = pd.DataFrame(raw_data, columns=['time', 'open', 'high', 'low', 'close', 'volume', 'volCcy', 'volCcyQuote', 'confirm'])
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

# ================== فحص حركة السعر والسيولة (Futures) ==================
def check_btc_price_and_volume():
    alerts = []
    try:
        res = session.get(f"{OKX_BASE}/api/v5/market/candles", params={"instId": "BTC-USDT-SWAP", "bar": "5m", "limit": 7}, timeout=10).json()
        raw_data = res.get("data", [])
        if len(raw_data) < 7: return alerts

        _, current, *previous = raw_data
        _, open_s, _, _, close_s, _, _, quote_vol_s, _ = current
        
        open_p = float(open_s)
        close_p = float(close_s)
        quote_vol_5m = float(quote_vol_s)
        
        avg_quote_vol = sum(float(c.pop(7)) for c in previous) / len(previous)
        
        if open_p <= 0 or avg_quote_vol <= 0: return alerts

        price_change = ((close_p - open_p) / open_p) * 100
        vol_mult = quote_vol_5m / avg_quote_vol

        if quote_vol_5m > 10000000 and vol_mult >= 1.5:
            if price_change >= 0.2:
                alerts.append({"text": f"🚀 <b>انفجار شرائي — عقود البيتكوين (BTC)</b>\n💵 السعر: <code>${close_p:,.2f}</code> (<b>+{price_change:.2f}%</b>)\n🔥 السيولة (5د): <b>${quote_vol_5m:,.0f}</b> (<b>{vol_mult:.1f}x</b> من المتوسط)"})
            elif price_change <= -0.2:
                alerts.append({"text": f"🩸 <b>انفجار بيعي — عقود البيتكوين (BTC)</b>\n💵 السعر: <code>${close_p:,.2f}</code> (<b>{price_change:.2f}%</b>)\n💸 السيولة (5د): <b>${quote_vol_5m:,.0f}</b> (<b>{vol_mult:.1f}x</b> من المتوسط)"})
    except Exception as e:
        print(f"خطأ في فحص سعر البيتكوين: {e}")
    return alerts

# ================== فحص العقود المفتوحة (OI) ==================
def check_btc_oi():
    alerts = []
    try:
        res = session.get(f"{OKX_BASE}/api/v5/rubik/stat/contracts/open-interest-volume", params={"ccy": "BTC", "period": "5m"}, timeout=10).json()
        data_list = res.get("data", [])
        
        if len(data_list) >= 2:
            latest_item, prev_item, *_ = data_list
            _, new_oi_s, _ = latest_item
            _, old_oi_s, _ = prev_item
            
            new_oi = float(new_oi_s)
            old_oi = float(old_oi_s)
            
            if old_oi > 0:
                oi_change = ((new_oi - old_oi) / old_oi) * 100
                if oi_change >= 0.5:
                    alerts.append({"text": f"🟢 <b>تدفق عقود ضخم (OI) — BTC</b>\n📈 ارتفاع OI (5د): <b>+{oi_change:.2f}%</b>\n💰 العقود المفتوحة: <b>{new_oi:,.0f} BTC</b>"})
                elif oi_change <= -0.5:
                    alerts.append({"text": f"🔴 <b>تصفية عقود (OI) — BTC</b>\n📉 انخفاض OI (5د): <b>{oi_change:.2f}%</b>\n💰 العقود المفتوحة: <b>{new_oi:,.0f} BTC</b>"})
    except Exception as e:
        print(f"خطأ في فحص عقود البيتكوين: {e}")
    return alerts

# ================== التشغيل الرئيسي ==================
def main():
    print("🚀 بدء رادار عقود البيتكوين (BTC)...")
    
    price_alerts = check_btc_price_and_volume()
    oi_alerts = check_btc_oi()
    
    all_alerts = price_alerts + oi_alerts

    if all_alerts:
        print(f"📊 تم رصد {len(all_alerts)} حركة في البيتكوين. جاري توليد الشارت...")
        chart_image = generate_btc_chart()
        
        for alert in all_alerts:
            for chat_id in CHAT_IDS:
                if chart_image:
                    send_telegram_photo(chart_image, alert.get('text'), chat_id)
                else:
                    send_telegram(alert.get('text'))
    else:
        print("ℹ️ البيتكوين هادئ حالياً. لا توجد حركة سيولة قوية.")
        if EVENT_NAME == "workflow_dispatch":
            send_telegram("✅ <b>رادار عقود البيتكوين يعمل بنجاح!</b>\nتم الفحص دون أي أخطاء، والسوق مستقر حالياً.")

if __name__ == "__main__":
    main()
