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
GATE_BASE = "https://api.gateio.ws/api/v4"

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
session.headers.update({"User-Agent": "Mozilla/5.0 MomentumRadar/5.4"})

BINANCE_FUTURES_ENABLED = True
FUNDING_CACHE = {}
OI_CACHE = {}
OKX_SWAP_MAP = {}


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
        time.sleep(0.5)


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


def format_chg(chg):
    """يمنع ظهور -0.00%"""
    if abs(chg) < 0.005:
        return "0.00%"
    return f"{chg:+.2f}%"


def format_countdown(next_funding_ms):
    if not next_funding_ms:
        return ""
    now_ms = int(time.time() * 1000)
    diff = next_funding_ms - now_ms
    if diff < -3600000:
        return ""
    if diff <= 0:
        return "قريباً"
    mins = diff // 60000
    h, m = divmod(mins, 60)
    if h > 0:
        return f"بعد {h}س {m}د"
    return f"بعد {m}د"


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


def fetch_okx_swap_map():
    mapping = {}
    data = safe_get(f"{OKX_BASE}/api/v5/public/instruments", {"instType": "SWAP"}, timeout=10)
    if data and isinstance(data.get("data"), list):
        for item in data["data"]:
            inst = item.get("instId", "")
            if inst.endswith("-USDT-SWAP"):
                b = inst.replace("-USDT-SWAP", "")
                mapping[b] = inst
    return mapping


def get_okx_inst_and_ccy(symbol):
    base = symbol[:-4] if symbol.endswith("USDT") else symbol
    candidates = [base]
    if base.startswith("1000000"):
        candidates.append(base[7:])
    if base.startswith("1000"):
        candidates.append(base[4:])
    if base.startswith("1M"):
        candidates.append(base[2:])

    for c in candidates:
        if c in OKX_SWAP_MAP:
            return OKX_SWAP_MAP[c], c
    ccy = candidates[-1] if len(candidates) > 1 else base
    return f"{ccy}-USDT-SWAP", ccy


def get_gate_contract_candidates(symbol):
    base = symbol[:-4] if symbol.endswith("USDT") else symbol
    cands = [f"{base}_USDT"]
    if base.startswith("1000000"):
        cands.append(f"{base[7:]}_USDT")
    if base.startswith("1000"):
        cands.append(f"{base[4:]}_USDT")
    if base.startswith("1M"):
        cands.append(f"{base[2:]}_USDT")
    return cands


def fetch_premium_map():
    global BINANCE_FUTURES_ENABLED
    if not BINANCE_FUTURES_ENABLED:
        return {}

    data = safe_get(f"{BINANCE_FUTURES}/fapi/v1/premiumIndex", timeout=6)
    if not isinstance(data, list) or len(data) == 0:
        BINANCE_FUTURES_ENABLED = False
        print("ℹ️ Binance Futures (fapi) محظور جغرافياً من الخادم — سيتم استخدام OKX/Gate للتمويل و OI.")
        return {}

    prem_map = {}
    for item in data:
        sym = item.get("symbol")
        if not sym:
            continue
        try:
            fr = float(item.get("lastFundingRate", 0) or 0) * 100
        except:
            fr = 0.0
        try:
            nxt = int(item.get("nextFundingTime", 0) or 0)
        except:
            nxt = 0
        prem_map[sym] = {"funding": fr, "next_funding": None, "next_time": nxt, "source": "Binance"}
    return prem_map


def get_gate_funding_only(symbol):
    """جلب التمويل فقط من Gate.io دون لمس OI"""
    for contract in get_gate_contract_candidates(symbol):
        data = safe_get(f"{GATE_BASE}/futures/usdt/contracts/{contract}", timeout=8)
        if isinstance(data, dict) and "funding_rate" in data:
            try:
                fr = float(data.get("funding_rate", 0) or 0) * 100
            except:
                fr = 0.0
            nxt_fr = None
            if data.get("funding_rate_indicative") not in (None, ""):
                try:
                    nxt_fr = float(data["funding_rate_indicative"]) * 100
                except:
                    nxt_fr = None
            try:
                nxt_apply_raw = data.get("funding_next_apply", 0) or 0
                nxt_apply = int(float(nxt_apply_raw)) * 1000
            except:
                nxt_apply = 0
            return {"funding": fr, "next_funding": nxt_fr, "next_time": nxt_apply, "source": "Gate"}
    return None


def get_gate_oi_only(symbol):
    """جلب OI فقط من Gate.io مع دعم position_size و total_size"""
    for contract in get_gate_contract_candidates(symbol):
        oi_text = "غير متوفر"
        oi_chg = None

        # 1) محاولة جلب تغير OI 5د من contract_stats
        stats = safe_get(f"{GATE_BASE}/futures/usdt/contract_stats", {
            "contract": contract, "interval": "5m", "limit": 2
        }, timeout=8)
        if isinstance(stats, list) and len(stats) >= 2:
            try:
                s_sorted = sorted(stats, key=lambda x: x.get("time", 0))
                old_oi = float(s_sorted[-2]["open_interest"])
                new_oi = float(s_sorted[-1]["open_interest"])
                if old_oi > 0:
                    chg = ((new_oi - old_oi) / old_oi) * 100
                    oi_chg = chg
                    oi_text = f"{new_oi:,.0f} ({format_chg(chg)})"
            except:
                pass

        # 2) محاولة جلب القيمة الثابتة من contracts
        if oi_text == "غير متوفر":
            data = safe_get(f"{GATE_BASE}/futures/usdt/contracts/{contract}", timeout=8)
            if isinstance(data, dict):
                val = None
                for key in ("open_interest", "position_size"):
                    if data.get(key) not in (None, ""):
                        try:
                            val = float(data[key])
                            break
                        except:
                            pass
                if val is not None and val > 0:
                    oi_text = f"{val:,.0f}"

        # 3) محاولة أخيرة من tickers
        if oi_text == "غير متوفر":
            tickers = safe_get(f"{GATE_BASE}/futures/usdt/tickers", {"contract": contract}, timeout=8)
            if isinstance(tickers, list) and len(tickers) > 0:
                t = tickers[0]
                val = None
                for key in ("total_size", "position_size", "open_interest"):
                    if t.get(key) not in (None, ""):
                        try:
                            val = float(t[key])
                            break
                        except:
                            pass
                if val is not None and val > 0:
                    oi_text = f"{val:,.0f}"

        if oi_text != "غير متوفر":
            return {"oi": oi_text, "oi_chg": oi_chg}
    return None


def get_funding_info(symbol, prem_info=None):
    if symbol in FUNDING_CACHE:
        return FUNDING_CACHE[symbol]
    if prem_info:
        FUNDING_CACHE[symbol] = prem_info
        return prem_info

    info = None

    # 1) OKX أولاً (عند تعطيل Binance Futures)
    if not BINANCE_FUTURES_ENABLED:
        inst_id, _ = get_okx_inst_and_ccy(symbol)
        data = safe_get(f"{OKX_BASE}/api/v5/public/funding-rate", {"instId": inst_id}, timeout=8)
        if data and isinstance(data.get("data"), list) and len(data["data"]) > 0:
            item = data["data"][0]
            try:
                fr = float(item.get("fundingRate", 0) or 0) * 100
            except:
                fr = 0.0
            nxt_raw = item.get("nextFundingRate")
            try:
                nxt_fr = float(nxt_raw) * 100 if nxt_raw not in (None, "") else None
            except:
                nxt_fr = None
            try:
                ft = int(item.get("fundingTime", 0) or 0)
            except:
                ft = 0
            info = {"funding": fr, "next_funding": nxt_fr, "next_time": ft, "source": "OKX"}

    # 2) Binance Futures إن كان متاحاً
    if info is None and BINANCE_FUTURES_ENABLED:
        fr_data = safe_get(f"{BINANCE_FUTURES}/fapi/v1/premiumIndex", {"symbol": symbol}, timeout=8)
        if isinstance(fr_data, dict) and "lastFundingRate" in fr_data:
            try:
                fr = float(fr_data["lastFundingRate"]) * 100
                ft = int(fr_data.get("nextFundingTime", 0) or 0)
                info = {"funding": fr, "next_funding": None, "next_time": ft, "source": "Binance"}
            except:
                pass

    # 3) Gate.io للتمويل فقط (بدون لمس OI)
    if info is None:
        info = get_gate_funding_only(symbol)

    FUNDING_CACHE[symbol] = info
    return info


def format_funding_text(info):
    if not info:
        return "غير متوفر", None
    fr = info.get("funding")
    nxt = info.get("next_funding")
    ft = info.get("next_time", 0)
    cd = format_countdown(ft)
    suffix = f" ⏳ {cd}" if cd else ""

    if nxt is not None and abs(nxt - fr) >= 0.0005:
        txt = f"{fr:+.4f}% (حالي) | {nxt:+.4f}% (تقديري){suffix}"
        val = nxt
    else:
        txt = f"{fr:+.4f}%{suffix}"
        val = fr
    return txt, val


def get_oi_info(symbol):
    if symbol in OI_CACHE and OI_CACHE[symbol]["oi"] != "غير متوفر":
        return OI_CACHE[symbol]

    oi_text = "غير متوفر"
    oi_chg = None

    # 1) Binance Futures إن كان متاحاً
    if BINANCE_FUTURES_ENABLED:
        try:
            oi_hist = safe_get(f"{BINANCE_FUTURES}/futures/data/openInterestHist", {
                "symbol": symbol, "period": "5m", "limit": 2
            }, timeout=8)
            if isinstance(oi_hist, list) and len(oi_hist) >= 2:
                new_oi = float(oi_hist[-1]["sumOpenInterest"])
                old_oi = float(oi_hist[-2]["sumOpenInterest"])
                if old_oi > 0:
                    chg = ((new_oi - old_oi) / old_oi) * 100
                    oi_chg = chg
                    oi_text = f"{new_oi:,.0f} ({format_chg(chg)})"
        except:
            pass

    # 2) OKX ثانياً (المصدر الأساسي حالياً)
    if oi_text == "غير متوفر":
        _, ccy = get_okx_inst_and_ccy(symbol)
        try:
            oi_data = safe_get(f"{OKX_BASE}/api/v5/rubik/stat/contracts/open-interest-volume", {
                "ccy": ccy, "period": "5m"
            }, timeout=8)
            if oi_data and isinstance(oi_data.get("data"), list) and len(oi_data["data"]) >= 2:
                data = oi_data["data"]
                new_oi = float(data[0][1])
                old_oi = float(data[1][1])
                if old_oi > 0:
                    chg = ((new_oi - old_oi) / old_oi) * 100
                    oi_chg = chg
                    oi_text = f"{new_oi:,.0f} ({format_chg(chg)})"
        except:
            pass

    # 3) Gate.io كاحتياطي أخير فقط عند فشل OKX
    if oi_text == "غير متوفر":
        gate_oi = get_gate_oi_only(symbol)
        if gate_oi:
            oi_text = gate_oi["oi"]
            oi_chg = gate_oi["oi_chg"]

    res = {"oi": oi_text, "oi_chg": oi_chg}
    OI_CACHE[symbol] = res
    return res


def interpret_oi_funding(oi_chg, funding, price_chg, level="15m"):
    lines = []

    if level in ("5m", "15m") and oi_chg is not None and price_chg is not None:
        if abs(oi_chg) < 0.15:
            lines.append("⚪ OI مستقر (لا تغير مؤثر في 5د)")
        else:
            up = price_chg > 0
            if up and oi_chg > 0:
                lines.append("🟢 OI يرتفع مع الصعود: أموال شرائية جديدة تدعم الحركة")
            elif up and oi_chg < 0:
                lines.append("🟡 OI ينخفض مع الصعود: إغلاق شورتات (Short Squeeze)")
            elif (not up) and oi_chg > 0:
                lines.append("🔴 OI يرتفع مع الهبوط: مراكز بيع جديدة تدعم الهبوط")
            elif (not up) and oi_chg < 0:
                lines.append("🟡 OI ينخفض مع الهبوط: تصفية/إغلاق لونجات (Long Squeeze)")

    if funding is not None:
        if funding >= 0.10:
            lines.append("🚨 تمويل موجب متطرف: ازدحام شرائي (خطر تصفية Longs)")
        elif funding <= -0.10:
            lines.append("🚨 تمويل سالب متطرف: ازدحام بيعي (احتمال Short Squeeze)")
        elif funding >= 0.03:
            lines.append("🟠 تمويل موجب مرتفع: ميل شرائي")
        elif funding <= -0.03:
            lines.append("🔵 تمويل سالب مرتفع: ميل بيعي")
        else:
            lines.append("⚪ تمويل متوازن")

    return "\n".join(lines)


def get_klines(symbol, interval, limit=20):
    time.sleep(0.01)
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

        if abs(change_24h) >= MIN_24H_CHANGE * mult and vol_24h >= MIN_24H_VOLUME * mult:
            fp_key = f"24h_{symbol}"
            last_sent = cache.get(fp_key, 0)
            if now - last_sent > 14400:
                alert_type = "BUY" if change_24h > 0 else "SELL"
                alerts.append({
                    "level": "24h", "sym": symbol, "type": alert_type,
                    "price": price, "change": change_24h, "volume": vol_24h,
                    "fp": fp_key
                })

        k5 = get_klines(symbol, "5m", 20)
        k15 = get_klines(symbol, "15m", 20)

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
                        "change_24h": change_24h
                    })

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


def build_alert_message(r, prem_map=None):
    sym_clean = r["sym"].replace("USDT", "")
    prem_info = (prem_map or {}).get(r["sym"])

    change_24h_context = r.get("change_24h", r.get("change", 0))
    warning = get_extreme_warning(change_24h_context)

    if r["level"] == "24h":
        strength_icon, strength_label = get_strength_icon(r["change"])
        icon = "🔥" if r["type"] == "BUY" else "💀"
        title = "صعود يومي قوي" if r["type"] == "BUY" else "هبوط يومي قوي"

        fund_info = get_funding_info(r["sym"], prem_info)
        fund_txt, fund_val = format_funding_text(fund_info)
        oi_info = get_oi_info(r["sym"])
        insight = interpret_oi_funding(None, fund_val, r["change"], level="24h")
        insight_line = f"\n🧭 <b>القراءة:</b>\n{insight}" if insight else ""

        return (
            f"{warning}"
            f"{icon} <b>{title} (24س) • #{sym_clean}USDT</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"📊 <b>التغير (24س):</b> <b>{format_chg(r['change'])}</b>\n"
            f"{strength_icon} <b>القوة:</b> {strength_label}\n"
            f"💵 <b>السعر:</b> <code>${format_price(r['price'])}</code>\n"
            f"💰 <b>السيولة (24س):</b> {format_money(r['volume'])}\n"
            f"🏦 <b>OI (5د):</b> {oi_info['oi']}\n"
            f"💸 <b>Funding (حالي/تقديري):</b> {fund_txt}"
            f"{insight_line}\n"
            f"💡 <i>عملة في زخم قوي — للمراقبة</i>"
        )

    elif r["level"] == "5m":
        fund_info = get_funding_info(r["sym"], prem_info)
        fund_txt, fund_val = format_funding_text(fund_info)
        warn_f = " ⚠️" if (fund_val is not None and abs(fund_val) >= 0.05) else ""

        return (
            f"{warning}"
            f"⚠️ <b>إنذار مبكر ({r['type']}) • #{sym_clean}USDT</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"⚡ <b>فريم 5د</b>\n"
            f"💵 <b>السعر:</b> <code>${format_price(r['price'])}</code>\n"
            f"📊 <b>التغير:</b> <b>{format_chg(r['change'])}</b>\n"
            f"🔥 <b>RVOL:</b> {r['rvol']:.2f}x\n"
            f"💰 <b>السيولة:</b> {format_money(r['volume'])}\n"
            f"🔢 <b>الصفقات:</b> {r['trd']:,}\n"
            f"💸 <b>Funding (حالي/تقديري):</b> {fund_txt}{warn_f}\n"
            f"💡 <i>انتظر تأكيد 15 دقيقة</i>"
        )

    else:  # 15m
        strength_icon, _ = get_strength_icon(r["change_24h"])
        icon = "🚀" if r["type"] == "BUY" else "🩸"
        title = "اختراق صعودي مؤكد" if r["type"] == "BUY" else "كسر هبوطي مؤكد"

        fund_info = get_funding_info(r["sym"], prem_info)
        fund_txt, fund_val = format_funding_text(fund_info)
        oi_info = get_oi_info(r["sym"])
        insight = interpret_oi_funding(oi_info["oi_chg"], fund_val, r["change"], level="15m")
        insight_line = f"\n🧭 <b>القراءة:</b>\n{insight}" if insight else ""

        return (
            f"{warning}"
            f"{icon} <b>{title} • #{sym_clean}USDT</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"✅ <b>فريم 15د (مؤكد)</b>\n"
            f"💵 <b>السعر:</b> <code>${format_price(r['price'])}</code>\n"
            f"📊 <b>التغير (15د):</b> <b>{format_chg(r['change'])}</b>\n"
            f"📈 <b>التغير (24س):</b> {format_chg(r['change_24h'])} {strength_icon}\n"
            f"🔥 <b>RVOL:</b> {r['rvol']:.2f}x\n"
            f"💰 <b>السيولة (15د):</b> {format_money(r['volume'])}\n"
            f"📊 <b>السيولة (24س):</b> {format_money(r['vol_24h'])}\n"
            f"🔢 <b>الصفقات:</b> {r['trd']:,}\n"
            f"🏦 <b>OI (5د):</b> {oi_info['oi']}\n"
            f"💸 <b>Funding (حالي/تقديري):</b> {fund_txt}"
            f"{insight_line}"
        )


def main():
    global OKX_SWAP_MAP

    print("🔥 بدء رادار الزخم v5.4 (OKX أولاً + Gate احتياطي + إصلاح الكاش)...")
    cache = load_cache()
    now = time.time()

    OKX_SWAP_MAP = fetch_okx_swap_map()
    print(f"🔗 تم تحميل {len(OKX_SWAP_MAP)} عقد دائم من OKX للربط الاحتياطي.")

    prem_map = fetch_premium_map()
    if prem_map:
        print(f"💸 تم جلب التمويل الحالي/التقديري لـ {len(prem_map)} عقد دائم من Binance.")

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

    collected = []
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
                if r["fp"] in cache:
                    continue
                collected.append(r)

    # ترتيب الأولويات: 15د المؤكد ← 5د المبكر ← 24س
    level_priority = {"15m": 0, "5m": 1, "24h": 2}
    collected.sort(key=lambda x: (
        level_priority.get(x["level"], 9),
        -abs(x.get("change", 0))
    ))

    alerts_sent = 0
    total_found = len(collected)

    for r in collected:
        if r["fp"] in cache:
            continue
        msg = build_alert_message(r, prem_map)
        send_telegram(msg)
        cache[r["fp"]] = now
        alerts_sent += 1
        time.sleep(0.8)

    save_cache(cache)

    if alerts_sent == 0:
        print("ℹ️ لا توجد عملات مطابقة للشروط حالياً.")
        if os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch":
            send_telegram("✅ <b>رادار الزخم يعمل!</b>\nتم الفحص، ولا توجد فرص حالياً.")

    print(f"✅ انتهى التشغيل. تم إرسال {alerts_sent}/{total_found} إشارة (استُبعد {skipped_stocks} سهم).")


if __name__ == "__main__":
    main()
