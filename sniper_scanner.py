import os
import json
import time
import requests
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]
CACHE_FILE = "sniper_cache.json"

BINANCE_BASE = "https://data-api.binance.vision"
MIN_VOLUME_24H = 1_000_000 
PUMP_THRESHOLD = 3.0       

STABLE_COINS = {
    "USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDE", "USDP", "USDD", "EUR", 
    "USD1", "BFUSD", "RWUSD", "PYUSD", "AEUR", "XUSD", "USDJ", "VAI", "FRAX", "RLUSD"
}

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 SniperBot/3.0 (Dual & Flow)"})

def load_cache():
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return {}
    return {}

def save_cache(cache):
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)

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

def get_klines(symbol, interval, limit=2):
    url = f"{BINANCE_BASE}/api/v3/klines"
    params = {"symbol": symbol, "interval": interval, "limit": limit}
    try:
        res = session.get(url, params=params, timeout=10)
        if res.status_code == 200: return res.json()
    except: pass
    return None

def analyze_coin(symbol_data):
    symbol = symbol_data["symbol"]
    vol_24h = symbol_data["volume"]
    
    # جلب شموع 5m و 15m
    k5 = get_klines(symbol, "5m", 2)
    k15 = get_klines(symbol, "15m", 2)
    
    if not k5 or not k15 or len(k5) < 2 or len(k15) < 2: return []
    
    alerts = []
    
    # تحليل شمعة 5 دقائق
    c5 = k5[-2]
    open5, close5 = float(c5[1]), float(c5[4])
    change5 = ((close5 - open5) / open5) * 100 if open5 > 0 else 0
    time5 = str(c5[0])
    
    # تحليل شمعة 15 دقيقة
    c15 = k15[-2]
    open15, close15 = float(c15[1]), float(c15[4])
    change15 = ((close15 - open15) / open15) * 100 if open15 > 0 else 0
    time15 = str(c15[0])
    
    # دالة مساعدة لحساب تدفق الأموال
    def calc_flow(candle):
        total_base = float(candle[5])
        quote_vol = float(candle[7])
        taker_buy_base = float(candle[10])
        buy_pct = (taker_buy_base / total_base * 100) if total_base > 0 else 50
        buy_money = quote_vol * (buy_pct / 100)
        sell_money = quote_vol - buy_money
        return buy_pct, buy_money, sell_money, quote_vol

    if change5 >= PUMP_THRESHOLD:
        buy_pct, buy_money, sell_money, quote_vol = calc_flow(c5)
        alerts.append({
            "type": "5m", "symbol": symbol, "change": change5, "price": close5, "time": time5,
            "trd_5m": int(c5[8]), "trd_15m": int(c15[8]), "vol_24h": vol_24h,
            "buy_pct": buy_pct, "buy_money": buy_money, "sell_money": sell_money, "quote_vol": quote_vol
        })
        
    if change15 >= PUMP_THRESHOLD:
        buy_pct, buy_money, sell_money, quote_vol = calc_flow(c15)
        alerts.append({
            "type": "15m", "symbol": symbol, "change": change15, "price": close15, "time": time15,
            "trd_5m": int(c5[8]), "trd_15m": int(c15[8]), "vol_24h": vol_24h,
            "buy_pct": buy_pct, "buy_money": buy_money, "sell_money": sell_money, "quote_vol": quote_vol
        })
        
    return alerts

def main():
    print("🎯 بدء القناص المزدوج (5m / 15m) مع تحليل السيولة...")
    cache = load_cache()
    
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
            vol = float(t["quoteVolume"])
            if vol < MIN_VOLUME_24H: continue
            valid_coins.append({"symbol": symbol, "volume": vol})

        # ترتيب العملات وأخذ أفضل 100 (لتسريع العملية وتفادي الحظر)
        valid_coins.sort(key=lambda x: x["volume"], reverse=True)
        top_coins = valid_coins[:100]

        print(f"🔍 جاري فحص {len(top_coins)} عملة...")
        
        all_alerts = []
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {executor.submit(analyze_coin, coin): coin for coin in top_coins}
            for future in as_completed(futures):
                res = future.result()
                if res: all_alerts.extend(res)

        alerts_sent = 0
        for alert in all_alerts:
            symbol = alert["symbol"]
            # بصمة فريدة (اسم العملة + نوع الفريم + وقت الشمعة)
            fingerprint = f"{symbol}_{alert['type']}_{alert['time']}"
            
            if fingerprint in cache: continue 

            # جلب عدد صفقات الساعة (يتم جلبها فقط عند وجود إشارة لتوفير الطلبات)
            k1h = get_klines(symbol, "1h", 2)
            trd_1h = int(k1h[-2][8]) if k1h else 0

            icon = "🚨" if alert["type"] == "5m" else "🎯"
            title = "انفجار سريع" if alert["type"] == "5m" else "تأكيد اتجاه"
            
            msg = (
                f"{icon} <b>{title} ({alert['type']}) • #{symbol}</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"📈 <b>التغير:</b> +{alert['change']:.2f}% (فريم {alert['type']})\n"
                f"💵 <b>السعر:</b> <code>${alert['price']:.6f}</code>\n"
                f"🔥 <b>السيولة (24س):</b> {format_money(alert['vol_24h'])}\n\n"
                f"📊 <b>عدد الصفقات (TRD):</b>\n"
                f" • 5 دقائق: {alert['trd_5m']:,} صفقة\n"
                f" • 15 دقيقة: {alert['trd_15m']:,} صفقة\n"
                f" • 1 ساعة: {trd_1h:,} صفقة\n\n"
                f"💰 <b>الأموال الداخلة (في الشمعة):</b>\n"
                f" 🟢 شراء: {format_money(alert['buy_money'])} ({alert['buy_pct']:.1f}%)\n"
                f" 🔴 بيع: {format_money(alert['sell_money'])} ({100-alert['buy_pct']:.1f}%)\n"
                f" ⚖️ إجمالي التداول: {format_money(alert['quote_vol'])}"
            )
            
            if send_telegram(msg):
                cache[fingerprint] = datetime.utcnow().isoformat()
                alerts_sent += 1
                time.sleep(2)

        if alerts_sent > 0:
            save_cache(cache)
            print(f"🎉 تم إرسال {alerts_sent} إشارة قوية.")
        else:
            print("ℹ️ لا توجد تحركات قوية تطابق الشروط حالياً.")

    except Exception as e:
        print(f"❌ خطأ عام: {e}")

if __name__ == "__main__":
    main()
