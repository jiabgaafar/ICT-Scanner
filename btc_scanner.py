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
session.headers.update({"User-Agent": "Mozilla/5.0 BTC_Scanner/4.0"})

TG_BASE      = "https://api.telegram.org/bot"
BINANCE_BASE = "https://data-api.binance.vision/api/v3"
BYBIT_BASE   = "https://api.bybit.com"

def send_telegram(message):
    if not BOT_TOKEN or not CHAT_IDS: return False
    url = f"{TG_BASE}{BOT_TOKEN}/sendMessage"
    for chat_id in CHAT_IDS:
        try: session.post(url, json={"chat_id": chat_id, "text": message, "parse_mode": "HTML"}, timeout=15)
        except Exception: pass

def send_telegram_photo(photo_buf, caption, chat_id):
    photo_buf.seek(0)
    url = f"{TG_BASE}{BOT_TOKEN}/sendPhoto"
    files = {'photo': ('btc_chart.png', photo_buf, 'image/png')}
    try:
        if session.post(url, data={"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"}, files=files, timeout=15).json().get("ok"):
            print(f"✅ تم إرسال الصورة إلى: {chat_id}")
    except Exception: pass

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

def check_btc():
    alerts = []
    try:
        res = session.get(f"{BINANCE_BASE}/klines", params={"symbol": "BTCUSDT", "interval": "5m", "limit": 7}, timeout=8).json()
        if not isinstance(res, list) or len(res) < 7: return alerts

        current = res[-1] 
        previous = res[:-1]
        open_p, close_p, quote_vol_5m = float(current[1]), float(current[4]), float(current[7])
        if close_p <= 0: return alerts
        base_vol = quote_vol_5m / close_p
        
        avg_quote_vol = sum(float(c[7]) for c in previous) / len(previous)
        if open_p <= 0 or avg_quote_vol <= 0: return alerts

        price_change = ((close_p - open_p) / open_p) * 100
        vol_mult = quote_vol_5m / avg_quote_vol

        if quote_vol_5m > 3000000 and vol_mult >= 1.2:
            if price_change >= 0.05:
                alerts.append({"text": f"BTC/USDT [Binance]\nBig Whales Buying Activity 🟢\n{base_vol:,.2f} BTC have been bought\n💰 Price: {close_p:,.2f} USDT ({price_change:+.2f}%)\n📊 Order Size: {quote_vol_5m/1000:,.2f}K USDT\n⏳ Duration: 5 minutes"})
            elif price_change <= -0.05:
                alerts.append({"text": f"BTC/USDT [Binance]\nBig Whales Selling Activity 🔴\n{base_vol:,.2f} BTC have been sold\n💰 Price: {close_p:,.2f} USDT ({price_change:+.2f}%)\n📊 Order Size: {quote_vol_5m/1000:,.2f}K USDT\n⏳ Duration: 5 minutes"})

        res_bybit = session.get(f"{BYBIT_BASE}/v5/market/open-interest", params={"category": "linear", "symbol": "BTCUSDT", "intervalTime": "5min", "limit": 2}, timeout=8)
        if res_bybit.status_code == 200:
            data_list = res_bybit.json().get("result", {}).get("list", [])
            if len(data_list) >= 2:
                new_oi = float(data_list[0]["openInterest"])
                old_oi = float(data_list[1]["openInterest"])
                if old_oi > 0:
                    oi_change = ((new_oi - old_oi) / old_oi) * 100
                    if oi_change >= 0.3:
                        alerts.append({"text": f"BTC/USDT [Bybit - OI]\nBig Whales Entering 🟢\n📈 OI Surge: +{oi_change:.2f}%\n💰 Open Interest: {new_oi:,.0f} BTC"})
                    elif oi_change <= -0.3:
                        alerts.append({"text": f"BTC/USDT [Bybit - OI]\nBig Whales Exiting 🔴\n📉 OI Drop: {oi_change:.2f}%\n💰 Open Interest: {new_oi:,.0f} BTC"})

    except Exception as e: pass
    return alerts

def main():
    print("🚀 بدء رادار البيتكوين...")
    all_alerts = check_btc()

    if all_alerts:
        print(f"📊 تم رصد {len(all_alerts)} حركة. جاري توليد الشارت...")
        chart_image = generate_btc_chart()
        for alert in all_alerts:
            for chat_id in CHAT_IDS:
                if chart_image: send_telegram_photo(chart_image, alert['text'], chat_id)
                else: send_telegram(alert['text'])
    else:
        print("ℹ️ البيتكوين هادئ حالياً.")
        if EVENT_NAME == "workflow_dispatch":
            send_telegram("✅ <b>رادار البيتكوين يعمل!</b>\nالبيتكوين مستقر حالياً.")

if __name__ == "__main__":
    main()
