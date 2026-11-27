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

TG_BASE  = "https://telegram.org"
OKX_BASE = "https://okx.com"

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

# --- توليد شارت البيتكوين من OKX ---
def generate_btc_chart():
    try:
        res = session.get(f"{OKX_BASE}/api/v5/market/candles", params={"instId": "BTC-USDT-SWAP", "bar": "5m", "limit": 50}, timeout=10).json()
        raw_data = res.get("data", [])
        if not raw_data: return None

        # OKX ترتب الشموع من الأحدث للأقدم، لذا نعكسها للرسم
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

        # في OKX: العنصر 0 هو الشمعة الحالية المفتوحة، العنصر 1 هو آخر شمعة مغلقة
        current = raw_data[1]
        previous = raw_data[2:]
        
        open_p = float(current[1])
        close_p = float(current[4])
        quote_vol_5m = float(current[7]) # السيولة بالدولار
        
        avg_quote_vol = sum(float(c[7]) for c in previous) / len(previous)
        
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
            # data_list[0][1] هي قيمة العقود المفتوحة الأحدث، و data_list[1][1] التي قبلها
            new_oi = float(data_list[0][1])
            old_oi = float(data_list[1][1])
            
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
                    send_telegram_photo(chart_image, alert['text'], chat_id)
                else:
                    send_telegram(alert['text'])
    else:
        print("ℹ️ البيتكوين هادئ حالياً. لا توجد حركة سيولة قوية.")
        if EVENT_NAME == "workflow_dispatch":
            send_telegram("✅ <b>رادار عقود البيتكوين يعمل بنجاح!</b>\nتم الفحص دون أي أخطاء، والسوق مستقر حالياً.")

if __name__ == "__main__":
    main()
