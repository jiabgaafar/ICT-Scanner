import os
import time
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
session.headers.update({"User-Agent": "Mozilla/5.0 BTC_Scanner/7.0"})

TG_BASE      = "https://api.telegram.org/bot"
BINANCE_BASE = "https://data-api.binance.vision/api/v3"
BYBIT_BASE   = "https://api.bybit.com"

def send_telegram(message):
    if not BOT_TOKEN or not CHAT_IDS: return False
    url = f"{TG_BASE}{BOT_TOKEN}/sendMessage"
    for chat_id in CHAT_IDS:
        try: 
            res = session.post(url, json={"chat_id": chat_id, "text": message, "parse_mode": "HTML"}, timeout=15)
            if res.status_code == 429:
                retry = res.json().get("parameters", {}).get("retry_after", 5)
                time.sleep(retry)
                session.post(url, json={"chat_id": chat_id, "text": message, "parse_mode": "HTML"}, timeout=15)
        except Exception: pass
        time.sleep(1.5)

def send_telegram_photo(photo_buf, caption, chat_id):
    photo_buf.seek(0)
    url = f"{TG_BASE}{BOT_TOKEN}/sendPhoto"
    files = {'photo': ('btc_chart.png', photo_buf, 'image/png')}
    data = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"}
    try:
        res = session.post(url, data=data, files=files, timeout=15)
        res_json = res.json()
        if res_json.get("ok"):
            print(f"✅ تم إرسال الصورة إلى: {chat_id}")
        elif res.status_code == 429:
            retry_after = res_json.get("parameters", {}).get("retry_after", 5)
            print(f"⚠️ تجاوز حد تيليجرام. الانتظار {retry_after} ثانية...")
            time.sleep(retry_after)
            photo_buf.seek(0)
            session.post(url, data=data, files=files, timeout=15)
    except Exception as e: 
        print(f"خطأ في الإرسال: {e}")
    time.sleep(2)

def generate_btc_chart():
    try:
        res = session.get(f"{BINANCE_BASE}/klines", params={"symbol": "BTCUSDT", "interval": "5m", "limit": 50}, timeout=10).json()
        if not isinstance(res, list): return None
        df = pd.DataFrame(res, columns=['time', 'open', 'high', 'low', 'close', 'volume', 'close_time', 'qav', 'num_trades', 'tbbav', 'tbqav', 'ignore'])
        df['time'] = pd.to_datetime(df['time'].astype(int), unit='ms')
        df.set_index('time', inplace=True)
        for col in ['open', 'high', 'low', 'close', 'volume']: df[col] = df[col].astype(float)

        delta = df['close'].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        rs = gain / loss
        df['rsi'] = 100 - (100 / (1 + rs))

        mc = mpf.make_marketcolors(up='#26a69a', down='#ef5350', edge='inherit', wick='inherit', volume='inherit')
        s = mpf.make_mpf_style(marketcolors=mc, facecolor='#131722', figcolor='#131722', edgecolor='#131722', gridcolor='#2a2e39', gridstyle='-', y_on_right=True, rc={'font.size': 9, 'axes.labelcolor': 'white', 'xtick.color': 'white', 'ytick.color': 'white'})
        apds = [mpf.make_addplot(df['rsi'], panel=2, color='#b2b5be', ylabel='RSI', ylim=(0, 100))]

        buf = io.BytesIO()
        mpf.plot(df, type='candle', style=s, volume=True, addplot=apds, panel_ratios=(6, 2, 2), savefig=dict(fname=buf, format='png', dpi=120, bbox_inches='tight', facecolor='#131722'))
        buf.seek(0)
        return buf
    except Exception as e:
        print(f"فشل توليد الشارت: {e}")
        return None

def format_money(amount):
    if amount >= 1_000_000_000: return f"${amount/1_000_000_000:.2f}B"
    if amount >= 1_000_000: return f"${amount/1_000_000:.2f}M"
    if amount >= 1_000: return f"${amount/1_000:.1f}K"
    return f"${amount:.0f}"

def check_btc():
    alerts = []
    try:
        # فحص السعر والسيولة باستخدام الشمعة المغلقة res[-2] لتجنب التلاعب
        res = session.get(f"{BINANCE_BASE}/klines", params={"symbol": "BTCUSDT", "interval": "5m", "limit": 7}, timeout=8).json()
        if not isinstance(res, list) or len(res) < 7: return alerts

        closed_candle = res[-2] 
        previous = res[:-2]
        
        open_p = float(closed_candle[1])
        close_p = float(closed_candle[4])
        quote_vol = float(closed_candle[7]) 
        taker_buy_vol = float(closed_candle[10]) 
        
        taker_sell_vol = quote_vol - taker_buy_vol
        
        avg_quote_vol = sum(float(c[7]) for c in previous) / len(previous)
        if open_p <= 0 or avg_quote_vol <= 0: return alerts

        price_change = ((close_p - open_p) / open_p) * 100
        vol_mult = quote_vol / avg_quote_vol
        buy_pct = (taker_buy_vol / quote_vol) * 100 if quote_vol > 0 else 50

        print(f"🔍 [BTC] Price: {close_p:,.2f} | Chg: {price_change:+.2f}% | Vol: {format_money(quote_vol)} | Buyers: {buy_pct:.1f}%")

        # التحقق من وجود سيولة قوية (تجاوز 2 مليون دولار و 1.1 ضعف المتوسط)
        if quote_vol > 2000000 and vol_mult >= 1.1:
            
            # 🟢 حالة الصعود
            if price_change >= 0.05:
                if buy_pct >= 50:
                    alerts.append({"text": f"🚀 <b>صعود حقيقي بسيولة شرائية — BTC</b>\n💵 السعر: <code>${close_p:,.2f}</code> (<b>+{price_change:.2f}%</b>)\n🔥 إجمالي السيولة: <b>{format_money(quote_vol)}</b> (<b>{vol_mult:.1f}x</b>)\n🟢 المشترين: <b>{format_money(taker_buy_vol)} ({buy_pct:.1f}%)</b>\n🔴 البائعين: <b>{format_money(taker_sell_vol)} ({100-buy_pct:.1f}%)</b>"})
                else:
                    alerts.append({"text": f"⚠️ <b>صعود بضغط بيعي (Short Squeeze) — BTC</b>\n💵 السعر: <code>${close_p:,.2f}</code> (<b>+{price_change:.2f}%</b>)\n🔥 إجمالي السيولة: <b>{format_money(quote_vol)}</b>\n🟢 المشترين: <b>{format_money(taker_buy_vol)} ({buy_pct:.1f}%)</b>\n🔴 البائعين: <b>{format_money(taker_sell_vol)} ({100-buy_pct:.1f}%)</b>\n💡 <i>السعر صعد رغم كثرة البيع (تصفية شورتات).</i>"})
            
            # 🔴 حالة النزول
            elif price_change <= -0.05:
                if buy_pct < 50:
                    alerts.append({"text": f"🩸 <b>هبوط حقيقي بسيولة بيعية (تصريف) — BTC</b>\n💵 السعر: <code>${close_p:,.2f}</code> (<b>{price_change:.2f}%</b>)\n🔥 إجمالي السيولة: <b>{format_money(quote_vol)}</b> (<b>{vol_mult:.1f}x</b>)\n🟢 المشترين: <b>{format_money(taker_buy_vol)} ({buy_pct:.1f}%)</b>\n🔴 البائعين: <b>{format_money(taker_sell_vol)} ({100-buy_pct:.1f}%)</b>"})
                else:
                    alerts.append({"text": f"⚠️ <b>هبوط بضغط شرائي (امتصاص/خداع) — BTC</b>\n💵 السعر: <code>${close_p:,.2f}</code> (<b>{price_change:.2f}%</b>)\n🔥 إجمالي السيولة: <b>{format_money(quote_vol)}</b>\n🟢 المشترين: <b>{format_money(taker_buy_vol)} ({buy_pct:.1f}%)</b>\n🔴 البائعين: <b>{format_money(taker_sell_vol)} ({100-buy_pct:.1f}%)</b>\n💡 <i>السعر نزل رغم كثرة الشراء (أوامر بيع مخفية/حيتان).</i>"})

        # فحص العقود المفتوحة (OI)
        res_bybit = session.get(f"{BYBIT_BASE}/v5/market/open-interest", params={"category": "linear", "symbol": "BTCUSDT", "intervalTime": "5min", "limit": 2}, timeout=8)
        if res_bybit.status_code == 200:
            data_list = res_bybit.json().get("result", {}).get("list", [])
            if len(data_list) >= 2:
                new_oi = float(data_list[0]["openInterest"])
                old_oi = float(data_list[1]["openInterest"])
                if old_oi > 0:
                    oi_change = ((new_oi - old_oi) / old_oi) * 100
                    print(f"🔍 [BTC OI] Change: {oi_change:+.3f}%")
                    
                    if oi_change >= 0.15:
                        alerts.append({"text": f"🟢 <b>تدفق عقود ضخم (OI) — BTC</b>\n📈 ارتفاع OI: <b>+{oi_change:.2f}%</b>\n💰 العقود: <b>{new_oi:,.0f} BTC</b>\n💡 <i>(دخول أموال جديدة للسوق).</i>"})
                    elif oi_change <= -0.15:
                        alerts.append({"text": f"🔴 <b>تصفية عقود (OI) — BTC</b>\n📉 انخفاض OI: <b>{oi_change:.2f}%</b>\n💰 العقود: <b>{new_oi:,.0f} BTC</b>\n💡 <i>(إغلاق مراكز أو تصفية إجبارية).</i>"})

    except Exception as e:
        print(f"خطأ في فحص البيتكوين: {e}")
    return alerts

def main():
    print("🚀 بدء رادار البيتكوين (تحليل الصعود والنزول)...")
    all_alerts = check_btc()

    if all_alerts:
        print(f"📊 تم رصد {len(all_alerts)} حركة في البيتكوين. جاري الإرسال...")
        chart_image = generate_btc_chart()
        for alert in all_alerts:
            for chat_id in CHAT_IDS:
                if chart_image: send_telegram_photo(chart_image, alert['text'], chat_id)
                else: send_telegram(alert['text'])
    else:
        print("ℹ️ البيتكوين هادئ حالياً. لا توجد حركة سيولة قوية.")
        if EVENT_NAME == "workflow_dispatch":
            send_telegram("✅ <b>رادار البيتكوين يعمل!</b>\nتم الفحص بنجاح، والبيتكوين مستقر حالياً.")

if __name__ == "__main__":
    main()
