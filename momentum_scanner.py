import os
import time
import json
import requests
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]

CACHE_FILE = "momentum_cache.json"
BINANCE_SPOT = "https://data-api.binance.vision"
BINANCE_FUTURES = "https://fapi.binance.com"
OKX_BASE = "https://www.okx.com"

# ==========================================
# ⚙️ الشروط الأساسية
# ==========================================
MIN_24H_CHANGE = 10.0
MIN_24H_VOLUME = 2_000_000

MIN_VOL_5M = 25_000
MIN_CHANGE_5M = 0.8
MIN_RVOL_5M = 1.5

MIN_VOL_15M = 40_000
MIN_CHANGE_15M = 1.5
MIN_RVOL_15M = 1.3
MIN_24H_VOLUME_FOR_15M = 1_000_000

# 🔴 العملات الكبرى - شروط مضاعفة
TOP_COINS = {
    "BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "TRX", "AVAX", "DOT",
    "MATIC", "LINK", "LTC", "BCH", "SHIB", "PEPE", "UNI", "ATOM", "XLM", "ETC",
    "FIL", "APT", "ARB", "OP", "NEAR", "VET", "ICP", "IMX", "HBAR", "INJ",
    "SUI", "SEI", "TIA", "STX", "RNDR", "RENDER", "WLD", "TON", "FET", "AAVE",
    "MKR", "CRV", "LDO", "SNX", "COMP", "YFI", "SUSHI", "1INCH", "BAL", "KNC",
    "ZEC", "DASH", "XMR", "EOS", "NEO", "QTUM", "IOTA", "ONT", "ZIL", "ICX",
    "CRO", "FTM", "SAND", "MANA", "AXS", "GALA", "CHZ", "ENJ", "BAT", "ZRX",
}
TOP_COIN_MULT = 2.0

# ==========================================
# قوائم الاستبعاد
# ==========================================
STABLE_COINS = {
    "USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDE", "USDP", "USDD", "EUR",
    "USD1", "BFUSD", "RWUSD", "PYUSD", "AEUR", "XUSD", "USDJ", "VAI", "FRAX", "RLUSD"
}

KNOWN_STOCKS_AND_ETFS = {
    "TSLA", "AAPL", "NVDA", "MSFT", "META", "GOOGL", "GOOG", "AMZN", "NFLX",
    "AMD", "INTC", "AVGO", "QCOM", "TSM", "ORCL", "CRM", "ADBE", "CSCO",
    "IBM", "NOW", "SNOW", "PLTR", "AI", "SMCI", "ARM", "CRWD", "ZS", "DDOG",
    "NET", "MDB", "PANW", "FTNT", "OKTA", "TEAM", "WDAY", "ADSK", "CDNS",
    "SNPS", "MRVL", "MCHP", "TXN", "ADI", "NXPI", "ON", "LRCX", "AMAT",
    "KLAC", "ASML", "MU", "MUU", "SNDK", "AXTI", "WDC", "STX",
    "COIN", "MSTR", "HOOD", "SOFI", "PYPL", "MARA", "RIOT", "CLSK", "CIFR",
    "BTBT", "CORZ", "HUT", "IREN", "GLXY", "CRCL", "CRWV",
    "V", "MA", "JPM", "BAC", "WFC", "GS", "MS", "C", "BRK", "AXP", "BLK",
    "SCHW", "COF", "USB", "PNC", "TFC", "MTB", "FITB", "KEY", "RF", "CFG",
    "HBAN", "ZION", "CMA", "FRC", "SIVB", "WAL", "PACW",
    "MRNA", "PFE", "JNJ", "LLY", "UNH", "ABBV", "GILD", "BIIB", "REGN", "VRTX",
    "AMGN", "BMY", "MRK", "AZN", "NVO", "SNY", "GSK", "NVS", "ROG",
    "ISRG", "DXCM", "ILMN", "CRSP", "NTLA", "EDIT", "BEAM", "SRPT", "BMRN",
    "ALNY", "BIO", "TECH", "TMO", "DHR", "A", "WAT", "BDX", "BSX", "MDT",
    "SYK", "ZBH", "EW", "BAX", "IQV", "LH", "DGX", "CRL", "MTD",
    "WMT", "TGT", "HD", "LOW", "COST", "NKE", "SBUX", "MCD", "KO", "PEP",
    "DIS", "CMCSA", "ABNB", "UBER", "LYFT", "DASH", "BKNG", "EXPE",
    "MAR", "HLT", "H", "WH", "CHH", "IHG",
    "PG", "CL", "CLX", "KMB", "SPTN", "USFD", "SYY", "ADM", "TSN", "HRL",
    "GIS", "K", "KHC", "CAG", "CPB", "SJM", "INGR", "FLO",
    "F", "GM", "RIVN", "LCID", "NIO", "XPEV", "LI", "BYDDY", "STLA", "TM",
    "HMC", "RACE", "PII", "HOG",
    "XOM", "CVX", "COP", "NEE", "BA", "CAT", "DE", "GE", "MMM", "HON", "LMT",
    "RTX", "GD", "NOC", "TDG", "LHX", "HII", "UPS", "FDX", "UNP", "CSX",
    "NSC", "CP", "KSU", "CNI", "X", "CLF", "NUE", "STLD", "AA", "FCX",
    "RGLD", "NEM", "GOLD", "KGC", "AU", "ABX",
    "T", "VZ", "TMUS", "S", "LUMN", "CHTR", "DISH",
    "SPY", "QQQ", "VOO", "VTI", "IWM", "DIA", "VEA", "VWO", "EEM", "XLF",
    "XLE", "XLK", "XLV", "XLI", "XLP", "XLY", "XLC", "XLU", "XLRE", "XLB",
    "TQQQ", "SQQQ", "SOXL", "SOXS", "SOXX", "ARKK", "ARKG", "ARKW", "ARKQ",
    "TLT", "HYG", "LQD", "UVXY", "VXX", "SVXY", "GLD", "SLV", "USO", "UNG",
    "BABA", "JD", "PDD", "BIDU", "TCOM", "NTES", "TME", "IQ", "DIDI",
    "BILI", "FUTU", "TIGR", "YUMC", "TAL", "EDU", "NEW",
    "AAL", "DAL", "UAL", "LUV", "ALK", "JBLU", "SAVE", "HA",
    "W", "ETSY", "EBAY", "SHOP", "MELI", "SE", "CPNG",
    "KR", "SFM",
    "BNC", "CBRS", "LITE", "MARSCOIN",
    "SNXX", "NVDAB", "SNXXB", "SOXSB", "SOXLB",
    "MUB", "TQQQB", "SPYB", "QQQB", "HOODB", "COINB", "MSTRB",
}

BLACKLIST_TOKENS = {
    "NVDA", "TSLA", "GOOGL", "QQQB", "XAUT", "PAXG", "AAPL", "META", "AMZN"
}

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 MomentumRadar/5.0"})


def is_stock_token(base):
    if base in KNOWN_STOCKS_AND_ETFS:
        return True
    if base.endswith("B") and base[:-1] in KNOWN_STOCKS_AND_ETFS:
        return True
    if base.endswith("B") and len(base) >= 4:
        prefix = base[:-1]
        if 2 <= len(prefix) <= 5 and prefix in KNOWN_STOCKS_AND_ETFS:
            return True
    crypto_ending_b = {"BNB", "WB", "ARB", "MBOX", "BB", "BGB", "WOO", "B", "LAB"}
    if base in crypto_ending_b:
        return False
    return False


def safe_get(url, params=None, timeout=10):
    try:
        res = session.get(url, params=params, timeout=timeout)
        if res.status_code == 200:
            return res.json()
        return None
    except:
        return None


def send_telegram(message):
    if not BOT_TOKEN or not CHAT_IDS:
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    for cid in CHAT_IDS:
        try:
            session.post(
                url,
                json={"chat_id": cid, "text": message, "parse_mode": "HTML", "disable_web_page_preview": True},
                timeout=15
            )
        except:
            pass
        time.sleep(1)


def format_money(amount):
    if amount >= 1_000_000_000:
        return f"${amount/1_000_000_000:.2f}B"
    if amount >= 1_000_000:
        return f"${amount/1_000_000:.2f}M"
    if amount >= 1_000:
        return f"${amount/1_000:.1f}K"
    return f"${amount:.0f}"


def format_price(price):
    if price >= 100:
        return f"{price:,.2f}"
    elif price >= 1:
        return f"{price:.4f}"
    elif price >= 0.01:
        return f"{price:.5f}"
    elif price >= 0.0001:
        return f"{price:.6f}"
    return f"{price:.8f}"


def load_cache():
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r") as f:
                return json.load(f)
        except:
            return {}
    return {}


def save_cache(cache):
    try:
        with open(CACHE_FILE, "w") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
    except:
        pass


def get_strength_icon(change_pct):
    abs_chg = abs(change_pct)
    is_bullish = change_pct > 0

    if is_bullish:
        if abs_chg >= 30: return "🚀🚀🚀", "قصوى"
        elif abs_chg >= 20: return "🚀🚀", "قوية"
        elif abs_chg >= 15: return "🚀", "متوسطة"
        else: return "📈", "عادية"
    else:
        if abs_chg >= 30: return "💀💀💀", "قصوى"
        elif abs_chg >= 20: return "💀💀", "قوية"
        elif abs_chg >= 15: return "💀", "متوسطة"
        else: return "📉", "عادية"


def get_extreme_warning(change_24h):
    """🚨 تحذير للحركات القصوى (> 30%)"""
    abs_chg = abs(change_24h)
    if abs_chg >= 30:
        if change_24h > 0:
            return (
                "🚨 <b>⚠️ تحذير: صعود قصوى (+30%+) — خطر تصحيح عالٍ!</b>\n"
                "⚠️ <i>قد تكون في قمة — لا تدخل متأخراً</i>\n"
                "━━━━━━━━━━━━━━━━━━\n"
            )
        else:
            return (
                "🚨 <b>⚠️ تحذير: هبوط قصوى (-30%+) — خطر انهيار!</b>\n"
                "⚠️ <i>لا تدخل Short — قد يكون قاع وارتداد</i>\n"
                "━━━━━━━━━━━━━━━━━━\n"
            )
    elif abs_chg >= 20:
        return "⚠️ <b>تنبيه: حركة قوية (20%+)</b>\n"
    return ""


def get_oi_funding(symbol):
    result = {"oi": "غير متوفر", "funding": "غير متوفر"}
    base = symbol.replace("USDT", "")

    try:
        oi_data = safe_get(f"{OKX_BASE}/api/v5/rubik/stat/contracts/open-interest-volume", {
            "ccy": base, "period": "5m"
        })
        if oi_data and oi_data.get("data") and len(oi_data["data"]) >= 2:
            data = oi_data["data"]
            new_oi = float(data[0][1])
            old_oi = float(data[1][1])
            if old_oi > 0:
                chg = ((new_oi - old_oi) / old_oi) * 100
                result["oi"] = f"{new_oi:,.0f} ({chg:+.2f}%)"
    except:
        pass

    try:
        inst_id = f"{base}-USDT-SWAP"
        fr_data = safe_get(f"{OKX_BASE}/api/v5/public/funding-rate", {"instId": inst_id})
        if fr_data and fr_data.get("data") and len(fr_data["data"]) > 0:
            fr = float(fr_data["data"][0]["fundingRate"]) * 100
            result["funding"] = f"{fr:+.4f}%"
    except:
        pass

    if result["oi"] == "غير متوفر" or result["funding"] == "غير متوفر":
        try:
            if result["oi"] == "غير متوفر":
                oi_res = safe_get(f"{BINANCE_FUTURES}/fapi/v1/openInterest", {"symbol": symbol})
                if oi_res and "openInterest" in oi_res:
                    oi_val = float(oi_res["openInterest"])
                    if oi_val > 0:
                        result["oi"] = f"{oi_val:,.0f}"

            if result["funding"] == "غير متوفر":
                fr_res = safe_get(f"{BINANCE_FUTURES}/fapi/v1/premiumIndex", {"symbol": symbol})
                if fr_res and "lastFundingRate" in fr_res:
                    fr = float(fr_res["lastFundingRate"]) * 100
                    result["funding"] = f"{fr:+.4f}%"
        except:
            pass

    return result


def get_klines(symbol, interval, limit=20):
    time.sleep(0.05)
    try:
        data = safe_get(f"{BINANCE_SPOT}/api/v3/klines", {
            "symbol": symbol, "interval": interval, "limit": limit
        })
        if data:
            return data
    except:
        pass
    return None


def scan_symbol(symbol, ticker_info, cache, now):
    alerts = []
    try:
        price = float(ticker_info.get("lastPrice", 0))
        change_24h = float(ticker_info.get("priceChangePercent", 0))
        vol_24h = float(ticker_info.get("quoteVolume", 0))

        if price <= 0 or vol_24h < MIN_24H_VOLUME_FOR_15M:
            return alerts

        base = symbol.replace("USDT", "")
        is_top_coin = base in TOP_COINS
        mult = TOP_COIN_MULT if is_top_coin else 1.0

        # ===== 🔥 المستوى 1: 24 ساعة =====
        if abs(change_24h) >= MIN_24H_CHANGE * mult and vol_24h >= MIN_24H_VOLUME * mult:
            fp_key = f"24h_{symbol}"
            last_sent = cache.get(fp_key, 0)
            if now - last_sent > 3600:
                alert_type = "BUY" if change_24h > 0 else "SELL"
                alerts.append({
                    "level": "24h", "sym": symbol, "type": alert_type,
                    "price": price, "change": change_24h, "volume": vol_24h,
                    "fp": fp_key
                })

        k5 = get_klines(symbol, "5m", 20)
        k15 = get_klines(symbol, "15m", 20)

        # ===== ⚠️ المستوى 2: 5 دقائق =====
        if k5 and len(k5) >= 2:
            c5 = k5[-2]
            o5, cl5, v5 = float(c5[1]), float(c5[4]), float(c5[7])
            chg5 = ((cl5 - o5) / o5) * 100 if o5 > 0 else 0

            prev5 = k5[:-2]
            avg_v5 = sum(float(x[7]) for x in prev5) / len(prev5) if prev5 else 0
            rvol5 = v5 / avg_v5 if avg_v5 > 0 else 0

            if v5 >= MIN_VOL_5M * mult and abs(chg5) >= MIN_CHANGE_5M * mult and rvol5 >= MIN_RVOL_5M * mult:
                fp_key = f"5m_{symbol}_{c5[0]}"
                if fp_key not in cache:
                    alert_type = "BUY" if chg5 > 0 else "SELL"
                    alerts.append({
                        "level": "5m", "sym": symbol, "type": alert_type,
                        "price": cl5, "change": chg5, "volume": v5,
                        "rvol": rvol5, "trd": int(c5[8]), "fp": fp_key,
                        "change_24h": change_24h  # 🔴 للتحذير
                    })

        # ===== ✅ المستوى 3: 15 دقيقة =====
        if k15 and len(k15) >= 2:
            c15 = k15[-2]
            o15, cl15, v15 = float(c15[1]), float(c15[4]), float(c15[7])
            chg15 = ((cl15 - o15) / o15) * 100 if o15 > 0 else 0

            prev15 = k15[:-2]
            avg_v15 = sum(float(x[7]) for x in prev15) / len(prev15) if prev15 else 0
            rvol15 = v15 / avg_v15 if avg_v15 > 0 else 0

            if v15 >= MIN_VOL_15M * mult and abs(chg15) >= MIN_CHANGE_15M * mult and rvol15 >= MIN_RVOL_15M * mult:
                fp_key = f"15m_{symbol}_{c15[0]}"
                if fp_key not in cache:
                    alert_type = "BUY" if chg15 > 0 else "SELL"
                    alerts.append({
                        "level": "15m", "sym": symbol, "type": alert_type,
                        "price": cl15, "change": chg15, "volume": v15,
                        "rvol": rvol15, "trd": int(c15[8]),
                        "vol_24h": vol_24h, "change_24h": change_24h,
                        "fp": fp_key
                    })

    except:
        pass
    return alerts


def build_alert_message(r):
    """🔴 يبني رسالة الإشارة مع تحذير الحركات القصوى"""
    sym_clean = r["sym"].replace("USDT", "")

    # 🚨 تحذير الحركة القصوى (بناءً على 24س)
    change_24h_context = r.get("change_24h", r.get("change", 0)) if r["level"] == "24h" else r.get("change_24h", 0)
    warning = get_extreme_warning(change_24h_context)

    if r["level"] == "24h":
        strength_icon, strength_label = get_strength_icon(r["change"])
        icon = "🔥" if r["type"] == "BUY" else "💀"
        title = "صعود يومي قوي" if r["type"] == "BUY" else "هبوط يومي قوي"
        deriv = get_oi_funding(r["sym"])
        return (
            f"{warning}"
            f"{icon} <b>{title} (24س) • #{sym_clean}USDT</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"📊 <b>التغير (24س):</b> <b>{r['change']:+.2f}%</b>\n"
            f"{strength_icon} <b>القوة:</b> {strength_label}\n"
            f"💵 <b>السعر:</b> <code>${format_price(r['price'])}</code>\n"
            f"💰 <b>السيولة (24س):</b> {format_money(r['volume'])}\n"
            f"🏦 <b>OI:</b> {deriv['oi']}\n"
            f"💸 <b>Funding:</b> {deriv['funding']}\n"
            f"💡 <i>عملة في زخم قوي — للمراقبة</i>"
        )

    elif r["level"] == "5m":
        return (
            f"{warning}"
            f"⚠️ <b>إنذار مبكر ({r['type']}) • #{sym_clean}USDT</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"⚡ <b>فريم 5د</b>\n"
            f"💵 <b>السعر:</b> <code>${format_price(r['price'])}</code>\n"
            f"📊 <b>التغير:</b> <b>{r['change']:+.2f}%</b>\n"
            f"🔥 <b>RVOL:</b> {r['rvol']:.2f}x\n"
            f"💰 <b>السيولة:</b> {format_money(r['volume'])}\n"
            f"🔢 <b>الصفقات:</b> {r['trd']:,}\n"
            f"💡 <i>انتظر تأكيد 15 دقيقة</i>"
        )

    else:  # 15m
        strength_icon, strength_label = get_strength_icon(r["change_24h"])
        icon = "🚀" if r["type"] == "BUY" else "🩸"
        title = "اختراق صعودي مؤكد" if r["type"] == "BUY" else "كسر هبوطي مؤكد"
        deriv = get_oi_funding(r["sym"])
        return (
            f"{warning}"
            f"{icon} <b>{title} • #{sym_clean}USDT</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"✅ <b>فريم 15د (مؤكد)</b>\n"
            f"💵 <b>السعر:</b> <code>${format_price(r['price'])}</code>\n"
            f"📊 <b>التغير (15د):</b> <b>{r['change']:+.2f}%</b>\n"
            f"📈 <b>التغير (24س):</b> {r['change_24h']:+.2f}% {strength_icon}\n"
            f"🔥 <b>RVOL:</b> {r['rvol']:.2f}x\n"
            f"💰 <b>السيولة (15د):</b> {format_money(r['volume'])}\n"
            f"📊 <b>السيولة (24س):</b> {format_money(r['vol_24h'])}\n"
            f"🔢 <b>الصفقات:</b> {r['trd']:,}\n"
            f"🏦 <b>OI:</b> {deriv['oi']}\n"
            f"💸 <b>Funding:</b> {deriv['funding']}"
        )


def main():
    print("🔥 بدء رادار الزخم v5 (إرسال فوري — بدون حد)...")
    cache = load_cache()
    now = time.time()

    tickers = safe_get(f"{BINANCE_SPOT}/api/v3/ticker/24hr", timeout=15)
    if not tickers:
        print("❌ فشل جلب قائمة الرموز.")
        return

    valid = []
    skipped_stocks = 0
    for t in tickers:
        sym = t.get("symbol", "")
        if not sym.endswith("USDT"):
            continue
        base = sym.replace("USDT", "")
        if base in STABLE_COINS:
            continue
        if base in BLACKLIST_TOKENS:
            continue
        if is_stock_token(base):
            skipped_stocks += 1
            continue
        try:
            vol = float(t.get("quoteVolume", 0))
            if vol < MIN_24H_VOLUME_FOR_15M:
                continue
            valid.append({"symbol": sym, "info": t})
        except:
            continue

    valid.sort(key=lambda x: float(x["info"].get("quoteVolume", 0)), reverse=True)
    print(f"🔍 جاري فحص {len(valid)} عملة (استُبعد {skipped_stocks} سهم xStock)...")

    alerts_sent = 0
    total_found = 0

    # 🔴 الإرسال الفوري — أول ما يظهر تنبيه، يُرسل مباشرة
    with ThreadPoolExecutor(max_workers=8) as ex:
        futures = {
            ex.submit(scan_symbol, v["symbol"], v["info"], cache, now): v["symbol"]
            for v in valid
        }
        for fut in as_completed(futures):
            res = fut.result()
            if not res:
                continue
            for r in res:
                total_found += 1
                if r["fp"] in cache:
                    continue

                # 🔴 إرسال فوري بمجرد اكتشاف الإشارة
                msg = build_alert_message(r)
                send_telegram(msg)
                cache[r["fp"]] = now
                alerts_sent += 1
                time.sleep(1.5)  # تأخير بسيط لمنع حظر تيليجرام

    save_cache(cache)

    if alerts_sent == 0:
        print("ℹ️ لا توجد عملات مطابقة للشروط حالياً.")
        if os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch":
            send_telegram("✅ <b>رادار الزخم يعمل!</b>\nتم الفحص، ولا توجد فرص حالياً.")

    print(f"✅ انتهى التشغيل. تم إرسال {alerts_sent}/{total_found} إشارة (استُبعد {skipped_stocks} سهم).")


if __name__ == "__main__":
    main()
