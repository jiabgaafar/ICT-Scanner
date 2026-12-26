import os
import time
import threading
import requests
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed

FUT_BASE = "https://fapi.binance.com"
SPOT_BASE = "https://api.binance.com"

FUT_BOT_TOKEN = (os.getenv("FUT_BOT_TOKEN") or os.getenv("BOT_TOKEN") or "").strip()
FUT_CHAT_ID = (os.getenv("FUT_CHAT_ID") or os.getenv("CHAT_ID") or "").strip()
SPOT_BOT_TOKEN = (os.getenv("SPOT_BOT_TOKEN") or FUT_BOT_TOKEN).strip()
SPOT_CHAT_ID = (os.getenv("SPOT_CHAT_ID") or FUT_CHAT_ID).strip()

POLL_INTERVAL_SEC = int(os.getenv("POLL_INTERVAL_SEC", "30"))
MAX_WORKERS = int(os.getenv("MAX_WORKERS", "8"))
CHANGE_COOLDOWN_SEC = int(os.getenv("CHANGE_COOLDOWN_SEC", "180"))

FUT_MIN_QUOTE_VOL_24H = float(os.getenv("FUT_MIN_QUOTE_VOL_24H", os.getenv("MIN_QUOTE_VOL_24H", "20000000")))
SPOT_MIN_QUOTE_VOL_24H = float(os.getenv("SPOT_MIN_QUOTE_VOL_24H", "2000000"))

MOVE_15M_PCT = float(os.getenv("MOVE_15M_PCT", "3.0"))
RVOL_15M_MIN = float(os.getenv("RVOL_15M_MIN", "2.0"))
LIVE_VOL_MULT = float(os.getenv("LIVE_VOL_MULT", "1.5"))
LIVE_VOL_MIN_ELAPSED = int(os.getenv("LIVE_VOL_MIN_ELAPSED", "60"))
CONTEXT_ENABLED = os.getenv("CONTEXT_ENABLED", "1") == "1"
ASCII_ONLY = os.getenv("ASCII_ONLY", "1") == "1"
EXCLUDE_STOCKS = os.getenv("EXCLUDE_STOCKS", "1") == "1"

OI_SPIKE_PCT = float(os.getenv("OI_SPIKE_PCT", "5.0"))
OI_LOOKBACK_SEC = int(os.getenv("OI_LOOKBACK_SEC", "300"))
HIGH_FUNDING_ABS = float(os.getenv("HIGH_FUNDING_ABS", "0.0008"))
CROWDED_RATIO = float(os.getenv("CROWDED_RATIO", "0.75"))

TAKER_HIGH = float(os.getenv("TAKER_HIGH", "0.58"))
TAKER_LOW = float(os.getenv("TAKER_LOW", "0.42"))
SPOT_BREAK_HIGH_MARGIN_PCT = float(os.getenv("SPOT_BREAK_HIGH_MARGIN_PCT", "0.1"))
SPOT_BREAK_LOW_MARGIN_PCT = float(os.getenv("SPOT_BREAK_LOW_MARGIN_PCT", "0.1"))
SPOT_BIG_MOVE_24H_PCT = float(os.getenv("SPOT_BIG_MOVE_24H_PCT", "10.0"))
SPOT_LIVE_TAKER_ENABLED = os.getenv("SPOT_LIVE_TAKER_ENABLED", "1") == "1"
SPOT_LIVE_TAKER_MIN_ELAPSED = int(os.getenv("SPOT_LIVE_TAKER_MIN_ELAPSED", "300"))

PRICE_CHANGE_RESEND_PCT = float(os.getenv("PRICE_CHANGE_RESEND_PCT", "1.0"))
FUNDING_CHANGE_RESEND = float(os.getenv("FUNDING_CHANGE_RESEND", "0.0005"))
OI_CHANGE_RESEND_PCT = float(os.getenv("OI_CHANGE_RESEND_PCT", "1.0"))
RVOL_CHANGE_RESEND = float(os.getenv("RVOL_CHANGE_RESEND", "0.5"))
LS_CHANGE_RESEND = float(os.getenv("LS_CHANGE_RESEND", "5.0"))
TAKER_CHANGE_RESEND = float(os.getenv("TAKER_CHANGE_RESEND", "0.05"))

FUT_VOL_ONLY_MIN_CHG = float(os.getenv("FUT_VOL_ONLY_MIN_CHG", "1.5"))
FUT_VOL_ONLY_MIN_OI = float(os.getenv("FUT_VOL_ONLY_MIN_OI", "2.0"))
SPOT_TAKER_ONLY_MIN_CHG = float(os.getenv("SPOT_TAKER_ONLY_MIN_CHG", "1.0"))
SPOT_TAKER_ONLY_MIN_RVOL = float(os.getenv("SPOT_TAKER_ONLY_MIN_RVOL", "1.5"))
SPOT_TAKER_ONLY_MIN_24H = float(os.getenv("SPOT_TAKER_ONLY_MIN_24H", "5.0"))

EXCLUDED_BASES = {
    "USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDE", "USDP",
    "USDD", "EUR", "EURC", "USD1", "U", "RLUSD"
}

EXCLUDED_STOCKS = {
    "AAPL", "MSFT", "GOOGL", "GOOG", "AMZN", "META", "NVDA", "TSLA",
    "AMD", "INTC", "NFLX", "BABA", "COIN", "MSTR", "HOOD", "PLTR",
    "CRCL", "DELL", "IBM", "NKE", "JPM", "DIS", "PYPL", "SHOP",
    "RIVN", "LCID", "NIO", "BIDU", "TSM", "ASML", "AVGO", "QCOM",
    "MU", "TXN", "ORCL", "CRM", "ADBE", "CSCO", "PEP", "KO",
    "MCD", "WMT", "COST", "TGT", "HD", "BAC", "WFC", "GS",
    "XOM", "CVX", "LLY", "PFE", "MRK", "UNH", "JNJ", "ABBV",
    "TMO", "ABT", "NVO", "SAP", "SONY", "TM", "GE", "BA",
    "CAT", "MMM", "HON", "UPS", "FDX", "SBUX", "UBER", "LYFT",
    "ABNB", "DASH", "SNOW", "WDAY", "TEAM", "ZM", "DOCU", "TWLO",
    "OKTA", "PANW", "CRWD", "ZS", "NET", "DDOG", "MDB", "RBLX",
    "AFRM", "SOFI", "GTLB", "SOPH", "FORM", "TWST", "VST", "AXTI",
    "NAVER", "BMNR", "DJT", "LITE", "SNDK", "MRNA", "NOK", "ACH",
    "TEM", "MUU", "NXPC", "SECZ", "ACHR", "GPRO", "ANT", "ANUU",
    "ZHIPU", "USAR", "XAG", "XAU", "CL", "XPT",
    "SKHYNIX", "EWY", "CRWV", "NBIS", "CBRS", "ZHONGJI",
    "SPY", "QQQ", "SQQQ", "TQQQ", "SOXL", "SOXS", "IWM", "VOO",
    "DIA", "ARKK", "XLE", "XLF", "XLK", "XLV", "XLY", "XLP",
    "XLI", "XLB", "XLU", "XLRE", "XLC", "VXX", "UVXY", "KORU",
    "PAXG", "XAUT"
}

AUTO_TRADFI_BASES = set()

LTR = "\u200e"


def ltr(s):
    return f"{LTR}{s}{LTR}"


def code_ltr(s):
    return f"<code>{LTR}{s}{LTR}</code>"


SIG_LABELS = {
    "MOVE": "⚡ حركة 15د",
    "RVOL": "📊 RVOL 15د",
    "LIVEVOL": "📊 حجم لحظي",
    "OI": "📈 قفزة OI",
    "FUND+": "🔥 تمويل موجب",
    "FUND-": "🧊 تمويل سالب",
    "LONG": "👥 ازدحام شرائي",
    "SHORT": "👥 ازدحام بيعي",
    "BUY": "🟢 شراء عدواني",
    "SELL": "🔴 بيع عدواني",
    "LIVEBUY": "🟢 شراء عدواني لحظي",
    "LIVESELL": "🔴 بيع عدواني لحظي",
    "H24BREAK": "🚀 كسر أعلى 24س",
    "L24BREAK": "🩸 كسر أدنى 24س",
    "BIG24": "🔥/🧊 تغير 24س",
}


def sig_labels(sig):
    if not sig:
        return []
    return [SIG_LABELS.get(x, x) for x in sig.split(",") if x]


def describe_sig_change(old_sig, new_sig):
    old = set(x for x in (old_sig or "").split(",") if x)
    new = set(x for x in (new_sig or "").split(",") if x)
    added = new - old
    removed = old - new
    parts = []
    if added:
        parts.append("ظهر: " + "، ".join(SIG_LABELS.get(x, x) for x in added))
    if removed:
        parts.append("اختفى: " + "، ".join(SIG_LABELS.get(x, x) for x in removed))
    return " | ".join(parts) if parts else "تغير نوع المحفز"


def is_excluded_stock(base):
    if not EXCLUDE_STOCKS:
        return False
    if base in EXCLUDED_STOCKS or base in AUTO_TRADFI_BASES:
        return True
    for st in EXCLUDED_STOCKS:
        if len(st) >= 4 and base.startswith(st):
            return True
    return False


def is_stablecoin_like(ticker):
    try:
        price = float(ticker.get("lastPrice", 0.0) or 0.0)
        chg = float(ticker.get("priceChangePercent", 0.0) or 0.0)
        if 0.985 <= price <= 1.015 and abs(chg) < 1.0:
            return True
    except Exception:
        pass
    return False


_local = threading.local()


def get_session():
    if not hasattr(_local, "session"):
        s = requests.Session()
        s.headers.update({"User-Agent": "CombinedAlerts/16.0"})
        _local.session = s
    return _local.session


def fetch_json(base_url, path, params=None, retries=3):
    url = f"{base_url}{path}"
    last_exc = None
    for _ in range(retries):
        try:
            r = get_session().get(url, params=params, timeout=20)
            if r.status_code in (429, 418):
                wait = min(int(r.headers.get("Retry-After", "2")), 10)
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r.json()
        except Exception as e:
            last_exc = e
            time.sleep(0.5)
    if last_exc:
        raise last_exc
    return None


def send_tg_html(token, chat_id, text):
    if not token or not chat_id:
        print("Missing Telegram token/chat_id; skip send")
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    for _ in range(2):
        try:
            r = requests.post(url, json=payload, timeout=15)
            if r.status_code == 429:
                time.sleep(min(int(r.headers.get("Retry-After", "1")), 5))
                continue
            if not r.ok:
                print(f"TG error {r.status_code}: {r.text[:200]}")
            return
        except Exception as e:
            print("TG request failed:", e)
            return


def rvol_from_klines(kl, completed=True):
    if not kl or len(kl) < 21:
        return None
    try:
        if completed:
            cur = float(kl[-2][7])
            prev = [float(k[7]) for k in kl[-22:-2]]
        else:
            cur = float(kl[-1][7])
            prev = [float(k[7]) for k in kl[:-1]]
        if not prev:
            return None
        avg = sum(prev) / len(prev)
        return cur / avg if avg > 0 else None
    except Exception:
        return None


def price_change_from_klines(kl):
    try:
        if kl and len(kl) >= 2:
            p = float(kl[-2][4]); c = float(kl[-1][4])
            if p > 0:
                return (c - p) / p * 100.0
    except Exception:
        pass
    return None


def live_vol_from_klines(kl, now):
    if not kl or len(kl) < 21:
        return None
    try:
        open_ts = float(kl[-1][0]) / 1000.0
        elapsed = now - open_ts
        if elapsed < LIVE_VOL_MIN_ELAPSED:
            return None
        cur_vol = float(kl[-1][7])
        full = [float(k[7]) for k in kl[-21:-1]]
        if not full:
            return None
        avg = sum(full) / len(full)
        if avg <= 0:
            return None
        expected = avg * (elapsed / 900.0)
        return cur_vol / expected if expected > 0 else None
    except Exception:
        return None


def load_auto_tradfi():
    auto = set()
    try:
        info = fetch_json(FUT_BASE, "/fapi/v1/exchangeInfo")
        for s in info.get("symbols", []):
            sym = s.get("symbol", "")
            if not sym.endswith("USDT"):
                continue
            base = sym[:-4]
            subtype = s.get("underlyingSubType") or []
            utype = str(s.get("underlyingType") or "").upper()
            ctype = str(s.get("contractType") or "").upper()
            blob = (utype + " " + ctype + " " + " ".join(map(str, subtype))).upper()
            if any(k in blob for k in ("STOCK", "EQUITY", "ETF", "TRADFI", "COMMODITY", "INDEX", "FOREX")):
                auto.add(base)
        print(f"Auto TradFi excluded: {len(auto)} | sample: {list(auto)[:10]}")
    except Exception as e:
        print("TradFi auto detect error:", e)
    return auto


# ============================================================
# ======================= الفيوتشر ============================
# ============================================================

fut_last_alert_ts = {}
fut_last_alert_state = {}
fut_oi_history = {}


def fut_is_valid_symbol(sym):
    if not sym.endswith("USDT"):
        return False
    base = sym[:-4]
    if base in EXCLUDED_BASES:
        return False
    if is_excluded_stock(base):
        return False
    if ASCII_ONLY and not base.isascii():
        return False
    return True


def fut_get_funding_map():
    try:
        premium = fetch_json(FUT_BASE, "/fapi/v1/premiumIndex")
        return {x.get("symbol"): float(x.get("lastFundingRate", 0.0) or 0.0)
                for x in premium if x.get("symbol")}
    except Exception as e:
        print("Futures premiumIndex error:", e)
        return {}


def fut_get_oi(sym):
    try:
        d = fetch_json(FUT_BASE, "/fapi/v1/openInterest", {"symbol": sym})
        return float(d.get("openInterest", 0.0) or 0.0)
    except Exception:
        return None


def fut_update_oi_history(sym, oi, now):
    if oi is None or oi <= 0:
        return
    h = fut_oi_history.get(sym)
    if h is None:
        h = deque(maxlen=40)
        fut_oi_history[sym] = h
    h.append((now, oi))
    cutoff = now - max(OI_LOOKBACK_SEC * 3, 900)
    while h and h[0][0] < cutoff:
        h.popleft()


def fut_get_oi_change_from_history(sym, now):
    h = fut_oi_history.get(sym)
    if not h or len(h) < 2:
        return None
    target_ts = now - OI_LOOKBACK_SEC
    chosen = None
    for ts, oi in h:
        if ts <= target_ts:
            chosen = (ts, oi)
    if chosen is None:
        ts, oi = h[0]
        if now - ts < 60:
            return None
        chosen = (ts, oi)
    old_oi = chosen[1]
    cur_oi = h[-1][1]
    return (cur_oi - old_oi) / old_oi * 100.0 if old_oi > 0 else None


def fut_get_klines(sym, interval, limit=22):
    try:
        return fetch_json(FUT_BASE, "/fapi/v1/klines", {"symbol": sym, "interval": interval, "limit": limit})
    except Exception:
        return None


def fut_get_long_short_ratio(sym, period):
    try:
        d = fetch_json(FUT_BASE, "/futures/data/globalLongShortAccountRatio", {"symbol": sym, "period": period, "limit": 1})
        if d and len(d) > 0:
            return float(d[0]["longAccount"]), float(d[0]["shortAccount"])
    except Exception:
        pass
    return None, None


def fut_get_oi_change_api(sym, period):
    try:
        d = fetch_json(FUT_BASE, "/futures/data/openInterestHist", {"symbol": sym, "period": period, "limit": 2})
        if d and len(d) >= 2:
            prev = float(d[-2]["sumOpenInterest"]); cur = float(d[-1]["sumOpenInterest"])
            if prev > 0:
                return (cur - prev) / prev * 100.0
    except Exception:
        pass
    return None


def fut_context_line(label, chg, rvol, oi, long_r, short_r):
    parts = []
    if chg is not None: parts.append(f"{chg:+.2f}%")
    if rvol is not None: parts.append(f"RVOL {rvol:.2f}x")
    if oi is not None: parts.append(f"OI {oi:+.2f}%")
    if long_r is not None and short_r is not None: parts.append(f"L/S {long_r*100:.0f}/{short_r*100:.0f}")
    if not parts: return None
    return f"{label}: {code_ltr(' | '.join(parts))}"


def fut_trigger_signature(reasons):
    t = []
    if any("حركة 15د" in r for r in reasons): t.append("MOVE")
    if any("قفزة OI" in r for r in reasons): t.append("OI")
    if any("تمويل موجب" in r for r in reasons): t.append("FUND+")
    if any("تمويل سالب" in r for r in reasons): t.append("FUND-")
    if any("ازدحام شرائي" in r for r in reasons): t.append("LONG")
    if any("ازدحام بيعي" in r for r in reasons): t.append("SHORT")
    return ",".join(t)


def fut_meaningful_change(sym, sig, price, funding, oi_chg, rvol_15m, long15, chg15):
    prev = fut_last_alert_state.get(sym)
    if not prev:
        return True, "أول تنبيه"

    prev_sig = prev.get("sig") or ""

    if prev_sig == "":
        return True, "عاد المحفز: " + "، ".join(sig_labels(sig))

    if sig != prev_sig:
        return True, "تغير نوع المحفز — " + describe_sig_change(prev_sig, sig)

    if prev.get("price") and abs(price - prev["price"]) / prev["price"] * 100 >= PRICE_CHANGE_RESEND_PCT:
        return True, f"تغير السعر ({(price - prev['price']) / prev['price'] * 100:+.2f}%)"
    if abs(funding - prev.get("funding", 0.0)) >= FUNDING_CHANGE_RESEND:
        return True, f"تغير التمويل ({funding*100:+.4f}%)"
    if oi_chg is not None and prev.get("oi") is not None:
        if abs(oi_chg - prev["oi"]) >= OI_CHANGE_RESEND_PCT:
            return True, f"تغير OI 5د ({oi_chg:+.2f}%)"
    if rvol_15m is not None and prev.get("rvol") is not None:
        if rvol_15m >= 1.5 and abs(rvol_15m - prev["rvol"]) >= RVOL_CHANGE_RESEND:
            return True, f"تغير RVOL ({rvol_15m:.2f}x)"
    if long15 is not None and prev.get("long") is not None:
        if abs(long15 * 100 - prev["long"] * 100) >= LS_CHANGE_RESEND:
            return True, f"تغير نسبة الحسابات ({long15*100:.0f}%)"
    if chg15 is not None and prev.get("chg15") is not None:
        if (chg15 > 0 and prev["chg15"] < 0) or (chg15 < 0 and prev["chg15"] > 0):
            if abs(chg15 - prev["chg15"]) >= MOVE_15M_PCT * 0.5:
                return True, "انعكاس الاتجاه"
    return False, ""


def fut_build_explanation(p_chg, funding, oi_chg, p_rvol, live_vol, p_long, p_short,
                          c1h_chg, c1h_oi, c1h_long, c1h_short,
                          c4h_chg, c4h_oi, c4h_long, c4h_short):
    vals = [x for x in (p_chg, c1h_chg, c4h_chg) if x is not None]
    trend = sum(vals) / len(vals) if vals else 0.0
    dir_up = trend > 0.1
    dir_down = trend < -0.1

    long_crowded = any(x is not None and x >= CROWDED_RATIO for x in (p_long, c1h_long, c4h_long))
    short_crowded = any(x is not None and x >= CROWDED_RATIO for x in (p_short, c1h_short, c4h_short))

    high_pos_funding = funding >= HIGH_FUNDING_ABS
    high_neg_funding = funding <= -HIGH_FUNDING_ABS

    oi_vals = [x for x in (oi_chg, c1h_oi, c4h_oi) if x is not None]
    oi_avg = sum(oi_vals) / len(oi_vals) if oi_vals else 0.0
    oi_up = oi_avg > 0.3
    oi_down = oi_avg < -0.3

    high_vol = (p_rvol is not None and p_rvol >= RVOL_15M_MIN) or (live_vol is not None and live_vol >= LIVE_VOL_MULT)

    if long_crowded: crowding_label = "ازدحام شرائي"
    elif short_crowded: crowding_label = "ازدحام بيعي"
    elif high_pos_funding: crowding_label = "تمويل موجب متطرف"
    elif high_neg_funding: crowding_label = "تمويل سالب متطرف"
    else: crowding_label = ""

    if dir_up and oi_down:
        if high_neg_funding or short_crowded:
            return "🟢 <b>تصفية شورت / تغطية بيعية:</b> السعر يصعد مع انخفاض OI وتمويل سالب/حسابات بيعية؛ البائعون يغلقون مراكزهم إجبارياً."
        return "🟠 <b>صعود بإغلاق مراكز (Short Covering):</b> صعود مدعوم بتقليص المراكز لا بفتح شراء جديد؛ قد يكون ارتداداً هشاً."

    if dir_down and oi_down:
        if high_pos_funding or long_crowded:
            return "🔴 <b>تصفية لونج / إغلاق شرائي:</b> السعر يهبط مع انخفاض OI وتمويل موجب/حسابات شرائية؛ الشرائيون يغلقون مراكزهم."
        return "🔴 <b>هبوط بإغلاق مراكز (Long Liquidation):</b> ضغط بيعي ناتج عن إغلاق مراكز لا عن شورتات جديدة."

    if dir_up and oi_up:
        if high_neg_funding:
            return "🔥 <b>صعود مع ضغط بيعي شديد (وقود سكويز):</b> السعر و OI يرتفعان رغم تمويل سالب متطرف؛ شورتات جديدة تُفتح ويتم امتصاصها — أي استمرار للصعود قد يفجّر سكويز."
        if high_vol:
            return "🟢 <b>احتمال شراء اندفاعي:</b> صعود مدعوم بحجم مرتفع وزيادة OI (أموال جديدة تدخل شراءً)."
        return "🟢 <b>صعود مدعوم بفتح مراكز:</b> OI يرتفع مع السعر؛ استمرار محتمل إذا حافظ الحجم."

    if dir_down and oi_up:
        if high_pos_funding:
            return "🔥 <b>هبوط مع ضغط شرائي شديد (وقود تصفية لونج):</b> السعر يهبط و OI يرتفع رغم تمويل موجب متطرف؛ شرائيون جدد يدخلون في اتجاه معاكس — خطر تصفية جماعية."
        if high_vol:
            return "🔴 <b>احتمال بيع اندفاعي:</b> هبوط مدعوم بحجم مرتفع وزيادة OI (شورتات جديدة تدخل بيعاً)."
        return "🔴 <b>ضغط بيعي بفتح مراكز:</b> OI يرتفع مع هبوط السعر؛ بائعون جدد يدخلون السوق."

    if dir_up and (long_crowded or high_pos_funding):
        return f"⚠️ <b>{crowding_label} مع صعود:</b> الاتجاه صاعد لكن مع ازدحام/تمويل موجب؛ خطر تصفية لونج عند أي انعكاس مفاجئ."
    if dir_down and (short_crowded or high_neg_funding):
        return f"🧊 <b>{crowding_label} مع هبوط:</b> ضغط بيعي/تمويل سالب؛ لا تطارد البيع، وراقب ارتداداً لتصفية شورت."

    if dir_up and high_neg_funding and not oi_up:
        return "🟢 <b>ضغط شورت محتمل:</b> تمويل سالب متطرف مع صعود السعر؛ قد يتحول إلى سكويز إذا استمر الشراء."
    if dir_down and high_pos_funding and not oi_up:
        return "🔴 <b>خطر تصفية لونج محتمل:</b> تمويل موجب متطرف مع هبوط السعر؛ المراكز الشرائية تحت الضغط."

    if long_crowded:
        return "👥 <b>ازدحام شرائي بلا زخم واضح:</b> أغلبية الحسابات شرائية لكن السعر وOI هادئان؛ راقب كسراً صعودياً بتأكيد الحجم أو ارتداداً خادعاً (فخ)."
    if short_crowded:
        return "👥 <b>ازدحام بيعي بلا زخم واضح:</b> أغلبية الحسابات بيعية لكن السعر وOI هادئان؛ راقب كسراً هابطاً أو سكويز شورت عند أي ارتداد."

    if high_neg_funding:
        return "🧊 <b>تمويل سالب متطرف مع هدوء سعري/OI:</b> البائعون يدفعون تكلفة عالية؛ راقب ارتداداً أو إشارة دخول شراء لتصفية شورت."
    if high_pos_funding:
        return "🔥 <b>تمويل موجب متطرف مع هدوء سعري/OI:</b> الشرائيون يدفعون تكلفة عالية؛ راقب هبوطاً أو إشارة بيع لتصفية لونج."

    if high_vol:
        if live_vol is not None and live_vol >= LIVE_VOL_MULT:
            return f"📊 <b>حجم لحظي قوي:</b> معدل حجم الشمعة الحالية {live_vol:.2f}x من المتوسط — نشاط غير اعتيادي يستحق المراقبة."
        return "📊 <b>نشاط حجم مفاجئ:</b> RVOL مرتفع دون اتجاه/OI حاسم؛ راقب الكسر القادم."

    return "⚪ <b>إشارة مراقبة:</b> تحقق شرط فني؛ يلزم تأكيد الاتجاه وOI قبل القرار."


def fut_check_symbol(ticker, funding_map):
    sym = ticker.get("symbol", "")
    if not fut_is_valid_symbol(sym):
        return None

    qvol = float(ticker.get("quoteVolume", 0.0) or 0.0)
    if qvol < FUT_MIN_QUOTE_VOL_24H:
        return None
    if is_stablecoin_like(ticker):
        return None

    price = float(ticker.get("lastPrice", 0.0) or 0.0)
    now = time.time()

    oi = fut_get_oi(sym)
    if oi is not None and oi > 0:
        fut_update_oi_history(sym, oi, now)
    oi_chg = fut_get_oi_change_from_history(sym, now)

    if now - fut_last_alert_ts.get(sym, 0.0) < CHANGE_COOLDOWN_SEC:
        return None

    reasons = []
    funding = funding_map.get(sym, 0.0)
    p_chg = p_rvol = live_vol = None
    p_long = p_short = None

    kl15 = fut_get_klines(sym, "15m", 22)
    if kl15 and len(kl15) >= 1:
        o = float(kl15[-1][1]); c = float(kl15[-1][4])
        p_chg = ((c - o) / o * 100.0) if o else None
        if p_chg is not None and abs(p_chg) >= MOVE_15M_PCT:
            reasons.append(f"⚡ حركة 15د {code_ltr(f'{p_chg:+.2f}%')}")

    p_rvol = rvol_from_klines(kl15, completed=True) if kl15 else None
    if p_rvol is not None and p_rvol >= RVOL_15M_MIN:
        reasons.append(f"📊 RVOL 15د {code_ltr(f'{p_rvol:.2f}x')}")

    live_vol = live_vol_from_klines(kl15, now) if kl15 else None
    if live_vol is not None and live_vol >= LIVE_VOL_MULT:
        reasons.append(f"📊 حجم لحظي {code_ltr(f'{live_vol:.2f}x')}")

    if oi_chg is not None and oi_chg >= OI_SPIKE_PCT:
        reasons.append(f"📈 قفزة OI 5د {code_ltr(f'{oi_chg:+.2f}%')}")

    if abs(funding) >= HIGH_FUNDING_ABS:
        if funding >= 0:
            reasons.append(f"🔥 تمويل موجب {code_ltr(f'{funding*100:+.4f}%')}")
        else:
            reasons.append(f"🧊 تمويل سالب {code_ltr(f'{funding*100:+.4f}%')}")

    p_long, p_short = fut_get_long_short_ratio(sym, "15m")
    if p_long is not None:
        if p_long >= CROWDED_RATIO:
            reasons.append(f"👥 ازدحام شرائي {code_ltr(f'{p_long*100:.0f}%')}")
        elif p_short is not None and p_short >= CROWDED_RATIO:
            reasons.append(f"👥 ازدحام بيعي {code_ltr(f'{p_short*100:.0f}%')}")

    if not reasons:
        st = fut_last_alert_state.get(sym)
        if st:
            st["sig"] = ""
        return None

    vol_only = all(("حجم لحظي" in r or "RVOL 15د" in r) for r in reasons)
    if vol_only:
        confirmed = (
            (p_chg is not None and abs(p_chg) >= FUT_VOL_ONLY_MIN_CHG) or
            (oi_chg is not None and abs(oi_chg) >= FUT_VOL_ONLY_MIN_OI) or
            abs(funding) >= HIGH_FUNDING_ABS * 2
        )
        if not confirmed:
            return None

    sig = fut_trigger_signature(reasons)
    changed, change_reason = fut_meaningful_change(
        sym, sig, price, funding, oi_chg, p_rvol, p_long, p_chg
    )
    if not changed:
        return None

    c1h_chg = c1h_rvol = c1h_oi = c1h_long = c1h_short = None
    c4h_chg = c4h_rvol = c4h_oi = c4h_long = c4h_short = None
    ctx_lines = []

    if CONTEXT_ENABLED:
        kl1h = fut_get_klines(sym, "1h", 22)
        c1h_chg = price_change_from_klines(kl1h) if kl1h else None
        c1h_rvol = rvol_from_klines(kl1h, completed=True) if kl1h else None
        c1h_oi = fut_get_oi_change_api(sym, "1h")
        c1h_long, c1h_short = fut_get_long_short_ratio(sym, "1h")
        line1h = fut_context_line("ساعة", c1h_chg, c1h_rvol, c1h_oi, c1h_long, c1h_short)
        if line1h: ctx_lines.append(line1h)

        kl4h = fut_get_klines(sym, "4h", 22)
        c4h_chg = price_change_from_klines(kl4h) if kl4h else None
        c4h_rvol = rvol_from_klines(kl4h, completed=True) if kl4h else None
        c4h_oi = fut_get_oi_change_api(sym, "4h")
        c4h_long, c4h_short = fut_get_long_short_ratio(sym, "4h")
        line4h = fut_context_line("4س", c4h_chg, c4h_rvol, c4h_oi, c4h_long, c4h_short)
        if line4h: ctx_lines.append(line4h)

    if any("حركة 15د" in r for r in reasons):
        icon = "🟢" if (p_chg is not None and p_chg >= 0) else "🔴"
    elif abs(funding) >= HIGH_FUNDING_ABS:
        icon = "🔥" if funding >= 0 else "🧊"
    elif any("ازدحام" in r for r in reasons):
        icon = "👥"
    elif any("قفزة OI" in r for r in reasons):
        icon = "📈"
    else:
        icon = "📊"

    explanation = fut_build_explanation(
        p_chg, funding, oi_chg, p_rvol, live_vol, p_long, p_short,
        c1h_chg, c1h_oi, c1h_long, c1h_short,
        c4h_chg, c4h_oi, c4h_long, c4h_short
    )

    prev_count = (fut_last_alert_state.get(sym) or {}).get("count", 0)
    new_count = prev_count + 1

    lines = [
        f"🟦 {icon} <b>[فيوتشر] {ltr(sym)}</b>",
        f"💵 السعر: {code_ltr(f'${price}')} | 📦 حجم 24س: {code_ltr(f'${qvol/1e6:.1f}M')}",
        f"⚡ المحفزات: {' • '.join(reasons)}",
        f"💰 التمويل: {code_ltr(f'{funding*100:+.4f}%')}",
    ]
    if p_long is not None and p_short is not None:
        lines.append(f"👥 حسابات 15د: {code_ltr(f'{p_long*100:.0f}% شراء / {p_short*100:.0f}% بيع')}")
    if ctx_lines:
        lines.append("──────────")
        lines.extend(ctx_lines)
    lines.append("──────────")
    lines.append(f"🧠 <b>القراءة:</b> {explanation}")
    if change_reason and change_reason not in ("أول تنبيه", ""):
        lines.append(f"🔁 <b>سبب التكرار (تكرار رقم {new_count}):</b> {change_reason}")

    fut_last_alert_ts[sym] = now
    fut_last_alert_state[sym] = {
        "sig": sig, "price": price, "funding": funding,
        "oi": oi_chg if oi_chg is not None else 0.0,
        "rvol": p_rvol if p_rvol is not None else 0.0,
        "long": p_long if p_long is not None else 0.0,
        "chg15": p_chg if p_chg is not None else 0.0,
        "count": new_count,
        "ts": now,
    }
    return "\n".join(lines)


def futures_loop():
    if not FUT_BOT_TOKEN or not FUT_CHAT_ID:
        return
    while True:
        started = time.time()
        try:
            funding_map = fut_get_funding_map()
            tickers = fetch_json(FUT_BASE, "/fapi/v1/ticker/24hr")
            if not tickers:
                time.sleep(10); continue
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                futures = [ex.submit(fut_check_symbol, t, funding_map) for t in tickers]
                for fut in as_completed(futures):
                    try:
                        msg = fut.result()
                    except Exception as e:
                        print("Futures worker error:", e); continue
                    if msg:
                        send_tg_html(FUT_BOT_TOKEN, FUT_CHAT_ID, msg)
                        time.sleep(0.05)
        except Exception as e:
            print("Futures loop error:", e)
        elapsed = time.time() - started
        time.sleep(max(5.0, POLL_INTERVAL_SEC - elapsed))


# ============================================================
# ======================= السبوت =============================
# ============================================================

spot_valid_symbols = set()
spot_last_alert_ts = {}
spot_last_alert_state = {}


def spot_load_symbols():
    try:
        info = fetch_json(SPOT_BASE, "/api/v3/exchangeInfo")
        syms = set()
        for s in info.get("symbols", []):
            if s.get("quoteAsset") != "USDT": continue
            if s.get("status") != "TRADING": continue
            if not s.get("isSpotTradingAllowed", False): continue
            syms.add(s.get("symbol"))
        print(f"Valid spot USDT pairs: {len(syms)}")
        return syms
    except Exception as e:
        print("Spot exchangeInfo error:", e); return set()


def spot_is_valid(sym):
    if sym not in spot_valid_symbols: return False
    base = sym[:-4]
    if base in EXCLUDED_BASES: return False
    if is_excluded_stock(base): return False
    if ASCII_ONLY and not base.isascii(): return False
    return True


def spot_get_klines(sym, interval, limit=22):
    try:
        return fetch_json(SPOT_BASE, "/api/v3/klines", {"symbol": sym, "interval": interval, "limit": limit})
    except Exception:
        return None


def spot_taker_ratio(kl, current=False):
    if not kl or len(kl) < 2: return None
    try:
        k = kl[-1] if current else kl[-2]
        tq = float(k[7]); tb = float(k[10])
        if tq > 0: return tb / tq
    except Exception:
        pass
    return None


def spot_context_line(label, chg, rvol, taker):
    parts = []
    if chg is not None: parts.append(f"{chg:+.2f}%")
    if rvol is not None: parts.append(f"RVOL {rvol:.2f}x")
    if taker is not None: parts.append(f"شراء {taker*100:.0f}%")
    if not parts: return None
    return f"{label}: {code_ltr(' | '.join(parts))}"


def spot_trigger_signature(reasons):
    t = []
    if any("حركة 15د" in r for r in reasons): t.append("MOVE")
    if any("شراء عدواني لحظي" in r for r in reasons): t.append("LIVEBUY")
    elif any("شراء عدواني" in r for r in reasons): t.append("BUY")
    if any("بيع عدواني لحظي" in r for r in reasons): t.append("LIVESELL")
    elif any("بيع عدواني" in r for r in reasons): t.append("SELL")
    if any("كسر أعلى 24س" in r for r in reasons): t.append("H24BREAK")
    if any("كسر أدنى 24س" in r for r in reasons): t.append("L24BREAK")
    if any("تغير 24س" in r for r in reasons): t.append("BIG24")
    return ",".join(t)


def spot_meaningful_change(sym, sig, price, rvol, taker, chg15):
    prev = spot_last_alert_state.get(sym)
    if not prev:
        return True, "أول تنبيه"

    prev_sig = prev.get("sig") or ""

    if prev_sig == "":
        return True, "عاد المحفز: " + "، ".join(sig_labels(sig))

    if sig != prev_sig:
        return True, "تغير نوع المحفز — " + describe_sig_change(prev_sig, sig)

    if prev.get("price") and abs(price - prev["price"]) / prev["price"] * 100 >= PRICE_CHANGE_RESEND_PCT:
        return True, f"تغير السعر ({(price - prev['price']) / prev['price'] * 100:+.2f}%)"
    if rvol is not None and prev.get("rvol") is not None:
        if rvol >= 1.5 and abs(rvol - prev["rvol"]) >= RVOL_CHANGE_RESEND:
            return True, f"تغير RVOL ({rvol:.2f}x)"
    if taker is not None and prev.get("taker") is not None:
        if abs(taker - prev["taker"]) >= TAKER_CHANGE_RESEND:
            return True, f"تغير نسبة الشراء ({taker*100:.0f}%)"
    if chg15 is not None and prev.get("chg15") is not None:
        if (chg15 > 0 and prev["chg15"] < 0) or (chg15 < 0 and prev["chg15"] > 0):
            if abs(chg15 - prev["chg15"]) >= MOVE_15M_PCT * 0.5:
                return True, "انعكاس الاتجاه"
    return False, ""


def spot_build_explanation(p_chg, p_rvol, live_vol, taker, taker_live,
                           c1h_chg, c1h_taker, c4h_chg, c4h_taker,
                           breakout_high, breakdown_low, big_move_24h, chg_24h):
    vals = [x for x in (p_chg, c1h_chg, c4h_chg) if x is not None]
    trend = sum(vals) / len(vals) if vals else 0.0

    high_vol = (p_rvol is not None and p_rvol >= RVOL_15M_MIN) or (live_vol is not None and live_vol >= LIVE_VOL_MULT)
    buy_aggr = (taker is not None and taker >= TAKER_HIGH) or (taker_live is not None and taker_live >= TAKER_HIGH)
    sell_aggr = (taker is not None and taker <= TAKER_LOW) or (taker_live is not None and taker_live <= TAKER_LOW)

    if breakout_high:
        if buy_aggr and high_vol:
            return "🚀 <b>اختراق أعلى 24س بشراء عدواني:</b> السعر عند قمة اليوم مع حجم مرتفع وشراء مسيطر — احتمال استمرار الاختراق إذا ثبت فوق القمة."
        if buy_aggr:
            return "🚀 <b>اختراق أعلى 24س:</b> السعر يتداول عند أعلى مستوى 24س مع شراء عدواني — راقب تثبيت الاختراق."
        if sell_aggr:
            return "🟠 <b>اختبار أعلى 24س بضغط بيعي:</b> السعر عند القمة لكن البائعين عدوانيون — خطر فشل الاختراق."
        return "🚀 <b>كسر أعلى 24س:</b> السعر يقترب/يلامس قمة اليوم؛ يلزم تأكيد بحجم وشراء عدواني."

    if breakdown_low:
        if sell_aggr and high_vol:
            return "🩸 <b>كسر أدنى 24س ببيع عدواني:</b> السعر عند قاع اليوم مع حجم مرتفع وبائعين مسيطرين — احتمال استمرار الهبوط."
        if sell_aggr:
            return "🩸 <b>كسر أدنى 24س:</b> السعر يتداول عند أدنى مستوى 24س مع بيع عدواني — راقب استمرار الكسر."
        if buy_aggr:
            return "🟠 <b>اختبار أدنى 24س بشراء عدواني:</b> السعر عند القاع لكن المشترين عدوانيون — احتمال ارتداد."
        return "🩸 <b>كسر أدنى 24س:</b> السعر يقترب/يلامس قاع اليوم؛ يلزم تأكيد بحجم وبيع عدواني."

    if big_move_24h:
        if chg_24h > 0:
            if buy_aggr:
                return f"🔥 <b>قفزة 24س ({chg_24h:+.2f}%) بشراء عدواني:</b> زخم قوي على مدار اليوم مع تحكم مشترين — قد يستمر لكن احترس من جني أرباح."
            return f"🔥 <b>تغير 24س كبير ({chg_24h:+.2f}%):</b> تحرك قوي خلال اليوم؛ يفضل انتظار تأكيد أو تصحيح."
        if sell_aggr:
            return f"🧊 <b>هبوط 24س ({chg_24h:+.2f}%) ببيع عدواني:</b> ضغط بيعي قوي على مدار اليوم — احذر محاولات استمرار الهبوط."
        return f"🧊 <b>تغير 24س كبير ({chg_24h:+.2f}%):</b> هبوط قوي خلال اليوم؛ راقب إشارات انعكاس."

    dir_up = trend > 0.1
    dir_down = trend < -0.1

    if dir_up and high_vol and buy_aggr:
        return "🟢 <b>اختراق / شراء عدواني:</b> صعود مع حجم مرتفع وشراء عدواني مسيطر — احتمال استمرار إذا حافظ السوق على الزخم."
    if dir_up and high_vol and not buy_aggr:
        return "🟠 <b>ارتفاع هش:</b> صعود بحجم مرتفع لكن الشراء غير عدواني — قد يكون فخاً صعودياً أو تصريفاً تدريجياً."
    if dir_up and buy_aggr and not high_vol:
        return "🟢 <b>تراكم مبكر:</b> صعود مع شراء عدواني دون حجم انفجاري — راقب اختراقاً بحجم أعلى."
    if dir_down and high_vol and sell_aggr:
        return "🔴 <b>تصريف / ضغط بيعي:</b> هبوط مع حجم مرتفع وبيع عدواني — احتمال استمرار الهبوط."
    if dir_down and high_vol and not sell_aggr:
        return "🟠 <b>هبوط بامتصاص:</b> هبوط بحجم مرتفع لكن الشراء لم يستسلم — قد يكون تجميعاً مبكراً."
    if dir_down and sell_aggr and not high_vol:
        return "🔴 <b>بيع هادئ:</b> هبوط مع بيع عدواني دون حجم كبير — ضغط متدرج."
    if dir_down and buy_aggr:
        return "🟢 <b>امتصاص / تجميع محتمل:</b> السعر يهبط لكن المشترون عدوانيون — تجميع مبكر محتمل؛ انتظر تأكيد انعكاس."
    if dir_up and sell_aggr:
        return "🔴 <b>تصريف في القوة:</b> السعر يصعد لكن البائعون عدوانيون — احتمال توزيع على المشترين."

    if high_vol:
        if live_vol is not None and live_vol >= LIVE_VOL_MULT:
            return f"📊 <b>حجم لحظي قوي:</b> معدل الحجم {live_vol:.2f}x من المتوسط — نشاط غير اعتيادي؛ راقب الاتجاه."
        return "📊 <b>نشاط حجم مفاجئ:</b> RVOL مرتفع دون اتجاه واضح؛ راقب الاختراق القادم."

    if buy_aggr:
        return "🟢 <b>شراء عدواني:</b> نسبة الشراء في الشمعة مرتفعة — راقب استمرار الزخم."
    if sell_aggr:
        return "🔴 <b>بيع عدواني:</b> نسبة البيع في الشمعة مرتفعة — ضغط بيعي."

    return "⚪ <b>إشارة مراقبة:</b> تحقق شرط فني؛ يلزم تأكيد الاتجاه والحجم."


def spot_check_symbol(ticker):
    sym = ticker.get("symbol", "")
    if not spot_is_valid(sym): return None
    qvol = float(ticker.get("quoteVolume", 0.0) or 0.0)
    if qvol < SPOT_MIN_QUOTE_VOL_24H: return None
    if is_stablecoin_like(ticker): return None

    price = float(ticker.get("lastPrice", 0.0) or 0.0)
    now = time.time()
    if now - spot_last_alert_ts.get(sym, 0.0) < CHANGE_COOLDOWN_SEC: return None

    chg_24h = float(ticker.get("priceChangePercent", 0.0) or 0.0)
    high_24h = float(ticker.get("highPrice", 0.0) or 0.0)
    low_24h = float(ticker.get("lowPrice", 0.0) or 0.0)
    dist_high = ((price - high_24h) / high_24h * 100.0) if high_24h > 0 else None
    dist_low = ((price - low_24h) / low_24h * 100.0) if low_24h > 0 else None

    breakout_high = dist_high is not None and dist_high >= -SPOT_BREAK_HIGH_MARGIN_PCT
    breakdown_low = dist_low is not None and dist_low <= SPOT_BREAK_LOW_MARGIN_PCT
    big_move_24h = abs(chg_24h) >= SPOT_BIG_MOVE_24H_PCT

    reasons = []
    p_chg = p_rvol = live_vol = None
    taker = taker_now = None
    elapsed = 0.0

    kl15 = spot_get_klines(sym, "15m", 22)
    if kl15 and len(kl15) >= 1:
        o = float(kl15[-1][1]); c = float(kl15[-1][4])
        p_chg = ((c - o) / o * 100.0) if o else None
        try:
            open_ts = float(kl15[-1][0]) / 1000.0
            elapsed = now - open_ts
        except Exception:
            elapsed = 0.0
        if p_chg is not None and abs(p_chg) >= MOVE_15M_PCT:
            reasons.append(f"⚡ حركة 15د {code_ltr(f'{p_chg:+.2f}%')}")

    p_rvol = rvol_from_klines(kl15, completed=True) if kl15 else None
    if p_rvol is not None and p_rvol >= RVOL_15M_MIN:
        reasons.append(f"📊 RVOL 15د {code_ltr(f'{p_rvol:.2f}x')}")

    live_vol = live_vol_from_klines(kl15, now) if kl15 else None
    if live_vol is not None and live_vol >= LIVE_VOL_MULT:
        reasons.append(f"📊 حجم لحظي {code_ltr(f'{live_vol:.2f}x')}")

    taker = spot_taker_ratio(kl15, current=False) if kl15 else None
    taker_now = spot_taker_ratio(kl15, current=True) if kl15 else None

    if taker is not None:
        if taker >= TAKER_HIGH:
            reasons.append(f"🟢 شراء عدواني {code_ltr(f'{taker*100:.0f}%')} (15د مكتمل)")
        elif taker <= TAKER_LOW:
            reasons.append(f"🔴 بيع عدواني {code_ltr(f'{taker*100:.0f}%')} (15د مكتمل)")

    if SPOT_LIVE_TAKER_ENABLED and taker_now is not None and elapsed >= SPOT_LIVE_TAKER_MIN_ELAPSED:
        if taker_now >= TAKER_HIGH:
            reasons.append(f"🟢 شراء عدواني لحظي {code_ltr(f'{taker_now*100:.0f}%')}")
        elif taker_now <= TAKER_LOW:
            reasons.append(f"🔴 بيع عدواني لحظي {code_ltr(f'{taker_now*100:.0f}%')}")

    if breakout_high:
        reasons.append(f"🚀 كسر أعلى 24س (يبعد {code_ltr(f'{dist_high:+.2f}%')} عن القمة)")
    if breakdown_low:
        reasons.append(f"🩸 كسر أدنى 24س (يبعد {code_ltr(f'{dist_low:+.2f}%')} عن القاع)")
    if big_move_24h:
        arrow = "🔥" if chg_24h > 0 else "🧊"
        reasons.append(f"{arrow} تغير 24س {code_ltr(f'{chg_24h:+.2f}%')}")

    if not reasons:
        st = spot_last_alert_state.get(sym)
        if st:
            st["sig"] = ""
        return None

    taker_only = all(("شراء عدواني" in r or "بيع عدواني" in r) for r in reasons)
    if taker_only:
        confirmed = (
            (p_chg is not None and abs(p_chg) >= SPOT_TAKER_ONLY_MIN_CHG) or
            (p_rvol is not None and p_rvol >= SPOT_TAKER_ONLY_MIN_RVOL) or
            (live_vol is not None and live_vol >= 1.2) or
            abs(chg_24h) >= SPOT_TAKER_ONLY_MIN_24H or
            breakout_high or breakdown_low
        )
        if not confirmed:
            return None

    sig = spot_trigger_signature(reasons)
    changed, change_reason = spot_meaningful_change(sym, sig, price, p_rvol, taker, p_chg)
    if not changed:
        return None

    c1h_chg = c1h_rvol = c1h_taker = None
    c4h_chg = c4h_rvol = c4h_taker = None
    ctx_lines = []

    if CONTEXT_ENABLED:
        kl1h = spot_get_klines(sym, "1h", 22)
        c1h_chg = price_change_from_klines(kl1h) if kl1h else None
        c1h_rvol = rvol_from_klines(kl1h, completed=True) if kl1h else None
        c1h_taker = spot_taker_ratio(kl1h, current=False) if kl1h else None
        line = spot_context_line("ساعة", c1h_chg, c1h_rvol, c1h_taker)
        if line: ctx_lines.append(line)

        kl4h = spot_get_klines(sym, "4h", 22)
        c4h_chg = price_change_from_klines(kl4h) if kl4h else None
        c4h_rvol = rvol_from_klines(kl4h, completed=True) if kl4h else None
        c4h_taker = spot_taker_ratio(kl4h, current=False) if kl4h else None
        line = spot_context_line("4س", c4h_chg, c4h_rvol, c4h_taker)
        if line: ctx_lines.append(line)

    if any("حركة 15د" in r for r in reasons):
        icon = "🟢" if (p_chg is not None and p_chg >= 0) else "🔴"
    elif any("شراء عدواني" in r for r in reasons): icon = "🟢"
    elif any("بيع عدواني" in r for r in reasons): icon = "🔴"
    elif any("كسر أعلى 24س" in r for r in reasons): icon = "🚀"
    elif any("كسر أدنى 24س" in r for r in reasons): icon = "🩸"
    else: icon = "📊"

    taker_live_for_expl = taker_now if (SPOT_LIVE_TAKER_ENABLED and elapsed >= SPOT_LIVE_TAKER_MIN_ELAPSED) else None

    explanation = spot_build_explanation(
        p_chg, p_rvol, live_vol, taker, taker_live_for_expl,
        c1h_chg, c1h_taker, c4h_chg, c4h_taker,
        breakout_high, breakdown_low, big_move_24h, chg_24h
    )

    prev_count = (spot_last_alert_state.get(sym) or {}).get("count", 0)
    new_count = prev_count + 1

    lines = [
        f"🟩 {icon} <b>[سبوت] {ltr(sym)}</b>",
        f"💵 السعر: {code_ltr(f'${price}')} | 📦 حجم 24س: {code_ltr(f'${qvol/1e6:.1f}M')}",
        f"⚡ المحفزات: {' • '.join(reasons)}",
    ]
    if taker is not None:
        taker_line = f"🛒 شراء عدواني 15د (مكتمل): {code_ltr(f'{taker*100:.0f}%')}"
        if taker_now is not None:
            taker_line += f" | لحظي: {code_ltr(f'{taker_now*100:.0f}%')}"
        lines.append(taker_line)

    lines.append("──────────")
    if ctx_lines: lines.extend(ctx_lines)
    if chg_24h is not None and dist_high is not None and dist_low is not None:
        lines.append(f"24س: {code_ltr(f'{chg_24h:+.2f}%')} | من الأعلى: {code_ltr(f'{dist_high:+.2f}%')} | من الأدنى: {code_ltr(f'{dist_low:+.2f}%')}")
    lines.append("──────────")
    lines.append(f"🧠 <b>القراءة:</b> {explanation}")
    if change_reason and change_reason not in ("أول تنبيه", ""):
        lines.append(f"🔁 <b>سبب التكرار (تكرار رقم {new_count}):</b> {change_reason}")

    spot_last_alert_ts[sym] = now
    spot_last_alert_state[sym] = {
        "sig": sig, "price": price,
        "rvol": p_rvol if p_rvol is not None else 0.0,
        "taker": taker if taker is not None else 0.0,
        "chg15": p_chg if p_chg is not None else 0.0,
        "count": new_count,
        "ts": now,
    }
    return "\n".join(lines)


def spot_loop():
    if not SPOT_BOT_TOKEN or not SPOT_CHAT_ID:
        return
    while True:
        started = time.time()
        try:
            tickers = fetch_json(SPOT_BASE, "/api/v3/ticker/24hr")
            if not tickers:
                time.sleep(10); continue
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                futures = [ex.submit(spot_check_symbol, t) for t in tickers]
                for fut in as_completed(futures):
                    try:
                        msg = fut.result()
                    except Exception as e:
                        print("Spot worker error:", e); continue
                    if msg:
                        send_tg_html(SPOT_BOT_TOKEN, SPOT_CHAT_ID, msg)
                        time.sleep(0.05)
        except Exception as e:
            print("Spot loop error:", e)
        elapsed = time.time() - started
        time.sleep(max(5.0, POLL_INTERVAL_SEC - elapsed))


# ============================================================
# ==================== رادار التأكيد (وحدة مستقلة) ==========
# ============================================================

SCREENER_BOT_TOKEN = (os.getenv("SCREENER_BOT_TOKEN") or FUT_BOT_TOKEN).strip()
SCREENER_CHAT_ID = (os.getenv("SCREENER_CHAT_ID") or FUT_CHAT_ID).strip()

SCREENER_POLL_SEC = int(os.getenv("SCREENER_POLL_SEC", "90"))
SCREENER_COOLDOWN_SEC = int(os.getenv("SCREENER_COOLDOWN_SEC", "600"))
SCREENER_MIN_VOL = float(os.getenv("SCREENER_MIN_VOL", "20000000"))
SCREENER_MAX_SYMBOLS = int(os.getenv("SCREENER_MAX_SYMBOLS", "150"))

SCREENER_TRD15_MIN = float(os.getenv("SCREENER_TRD15_MIN", "2.0"))
SCREENER_TRD1H_MIN = float(os.getenv("SCREENER_TRD1H_MIN", "1.8"))
SCREENER_RVOL15_MIN = float(os.getenv("SCREENER_RVOL15_MIN", "1.8"))
SCREENER_OI1H_MIN = float(os.getenv("SCREENER_OI1H_MIN", "2.5"))
SCREENER_FUNDING_ABS = float(os.getenv("SCREENER_FUNDING_ABS", "0.0008"))
SCREENER_MIN_SIGNALS = int(os.getenv("SCREENER_MIN_SIGNALS", "2"))

scr_last_ts = {}
scr_last_state = {}

SCR_LABELS = {
    "TRD15": "قفزة صفقات 15د",
    "TRD1H": "قفزة صفقات 1س",
    "RVOL15": "RVOL 15د",
    "OI_UP": "ارتفاع OI 1س",
    "OI_DOWN": "انخفاض OI 1س",
    "FUND_POS": "تمويل موجب",
    "FUND_NEG": "تمويل سالب",
}


def scr_trades_ratio(kl, completed=True):
    if not kl or len(kl) < 21:
        return None
    try:
        cur = float(kl[-2][8]) if completed else float(kl[-1][8])
        prev = [float(k[8]) for k in (kl[-22:-2] if completed else kl[:-1])]
        if not prev:
            return None
        avg = sum(prev) / len(prev)
        return cur / avg if avg > 0 else None
    except Exception:
        return None


def scr_oi_change_1h(sym):
    try:
        d = fetch_json(FUT_BASE, "/futures/data/openInterestHist",
                       {"symbol": sym, "period": "1h", "limit": 2})
        if d and len(d) >= 2:
            prev = float(d[-2]["sumOpenInterest"])
            cur = float(d[-1]["sumOpenInterest"])
            if prev > 0:
                return (cur - prev) / prev * 100.0
    except Exception:
        pass
    return None


def scr_build_meaning(sig_types, funding, oi1h, trd15, trd1h, rvol15):
    has_activity = ("TRD15" in sig_types) or ("TRD1H" in sig_types) or ("RVOL15" in sig_types)
    oi_up = "OI_UP" in sig_types
    oi_down = "OI_DOWN" in sig_types
    fund_pos = funding >= SCREENER_FUNDING_ABS
    fund_neg = funding <= -SCREENER_FUNDING_ABS

    if has_activity and oi_up and fund_pos:
        return ("نشاط تداول/سيولة غير اعتيادي مع ارتفاع OI وتمويل موجب: أموال جديدة تدخل مع ازدحام شرائي. "
                "قد يكون اندفاعاً صعودياً، لكنه يرفع خطر تصفية اللونج عند أي انعكاس مفاجئ.")

    if has_activity and oi_up and fund_neg:
        return ("نشاط تداول/سيولة غير اعتيادي مع ارتفاع OI وتمويل سالب: مراكز جديدة تُفتح مع ازدحام بيعي. "
                "قد يكون ضغط بيعي، مع احتمال سكويز شورت إذا صعد السعر بقوة.")

    if has_activity and oi_down and fund_pos:
        return ("نشاط تداول/سيولة مرتفع مع انخفاض OI وتمويل موجب: إغلاق مراكز شرائية/تصفية لونج محتملة. "
                "الحركة مدعومة بإغلاق مراكز لا بفتح شراء جديد.")

    if has_activity and oi_down and fund_neg:
        return ("نشاط تداول/سيولة مرتفع مع انخفاض OI وتمويل سالب: إغلاق مراكز بيعية/تغطية شورت محتملة. "
                "الحركة مدعومة بإغلاق مراكز لا بفتح جديد.")

    if has_activity and oi_up:
        return ("نشاط تداول/سيولة غير اعتيادي مع ارتفاع OI: أموال جديدة تدخل السوق ومراكز جديدة تُفتح. "
                "راقب اتجاه السعر والتمويل لتحديد ما إذا كان شراءً أم بيعاً.")

    if has_activity and oi_down:
        return ("نشاط تداول/سيولة مرتفع مع انخفاض OI: غالباً إغلاق مراكز/تصفيات. "
                "الحركة قد تكون هشة لأنها ناتجة عن تقليص مراكز لا عن فتح مراكز جديدة.")

    if has_activity and fund_pos:
        return ("نشاط تداول/سيولة غير اعتيادي مع تمويل موجب: السوق مزدحم بالشراء. "
                "احترس من خطر تصفية اللونج عند أي هبوط مفاجئ.")

    if has_activity and fund_neg:
        return ("نشاط تداول/سيولة غير اعتيادي مع تمويل سالب: السوق مزدحم بالبيع. "
                "احترس من احتمال سكويز شورت عند أي ارتداد.")

    if has_activity:
        return ("نشاط تداول/سيولة غير اعتيادي دون تأكيد واضح من OI أو التمويل. "
                "إشارة للمراقبة وليست تأكيداً للاتجاه.")

    if fund_pos:
        return "تمويل موجب متطرف: ازدحام شرائي؛ خطر تصفية لونج عند الانعكاس."

    if fund_neg:
        return "تمويل سالب متطرف: ازدحام بيعي؛ احتمال سكويز شورت عند الارتداد."

    return "اجتماع إشارات فنية متعددة؛ يلزم تأكيد إضافي من السعر والحجم."


def scr_repeat_reason(sym, sig_types, price, funding, trd15, trd1h, rvol15, oi1h):
    prev = scr_last_state.get(sym)
    if not prev:
        return ""

    parts = []
    old_types = set(prev.get("types", []))
    new_types = set(sig_types)

    added = new_types - old_types
    removed = old_types - new_types

    if added:
        parts.append("ظهرت إشارات: " + "، ".join(SCR_LABELS.get(x, x) for x in added))
    if removed:
        parts.append("اختفت إشارات: " + "، ".join(SCR_LABELS.get(x, x) for x in removed))

    old_price = prev.get("price")
    if old_price and abs(price - old_price) / old_price * 100 >= 1.0:
        parts.append(f"تغير السعر ({(price - old_price) / old_price * 100:+.2f}%)")

    old_funding = prev.get("funding", 0.0)
    if abs(funding - old_funding) >= 0.0003:
        parts.append(f"تغير التمويل ({funding * 100:+.4f}%)")

    old_oi = prev.get("oi1h")
    if oi1h is not None and old_oi is not None and abs(oi1h - old_oi) >= 0.5:
        parts.append(f"تغير OI 1س ({oi1h:+.2f}%)")

    old_trd15 = prev.get("trd15")
    if trd15 is not None and old_trd15 is not None and abs(trd15 - old_trd15) >= 0.5:
        parts.append(f"تغير TRD15 ({trd15:.2f}x)")

    old_trd1h = prev.get("trd1h")
    if trd1h is not None and old_trd1h is not None and abs(trd1h - old_trd1h) >= 0.5:
        parts.append(f"تغير TRD1H ({trd1h:.2f}x)")

    old_rvol = prev.get("rvol15")
    if rvol15 is not None and old_rvol is not None and abs(rvol15 - old_rvol) >= 0.5:
        parts.append(f"تغير RVOL15 ({rvol15:.2f}x)")

    if parts:
        return "؛ ".join(parts)

    return "إعادة إرسال دورية بعد انتهاء مدة التهدئة (لا يوجد تغيير جوهري في القيم)."


def scr_check_symbol(ticker, funding_map):
    sym = ticker.get("symbol", "")
    if not fut_is_valid_symbol(sym):
        return None

    qvol = float(ticker.get("quoteVolume", 0.0) or 0.0)
    if qvol < SCREENER_MIN_VOL:
        return None
    if is_stablecoin_like(ticker):
        return None

    now = time.time()
    if now - scr_last_ts.get(sym, 0.0) < SCREENER_COOLDOWN_SEC:
        return None

    signals = []
    sig_types = []

    trd15 = trd1h = rvol15 = oi1h = None
    funding = funding_map.get(sym, 0.0)

    kl15 = fut_get_klines(sym, "15m", 22)
    if kl15 and len(kl15) >= 22:
        trd15 = scr_trades_ratio(kl15, completed=True)
        rvol15 = rvol_from_klines(kl15, completed=True)

        if trd15 is not None and trd15 >= SCREENER_TRD15_MIN:
            sig_types.append("TRD15")
            signals.append(f"🔢 قفزة صفقات 15د {code_ltr(f'{trd15:.2f}x')}")

        if rvol15 is not None and rvol15 >= SCREENER_RVOL15_MIN:
            sig_types.append("RVOL15")
            signals.append(f"📊 RVOL 15د {code_ltr(f'{rvol15:.2f}x')}")

    kl1h = fut_get_klines(sym, "1h", 22)
    if kl1h and len(kl1h) >= 22:
        trd1h = scr_trades_ratio(kl1h, completed=True)
        if trd1h is not None and trd1h >= SCREENER_TRD1H_MIN:
            sig_types.append("TRD1H")
            signals.append(f"🔢 قفزة صفقات 1س {code_ltr(f'{trd1h:.2f}x')}")

    oi1h = scr_oi_change_1h(sym)
    if oi1h is not None and abs(oi1h) >= SCREENER_OI1H_MIN:
        if oi1h > 0:
            sig_types.append("OI_UP")
            signals.append(f"📈 تغير OI 1س {code_ltr(f'{oi1h:+.2f}%')}")
        else:
            sig_types.append("OI_DOWN")
            signals.append(f"📉 تغير OI 1س {code_ltr(f'{oi1h:+.2f}%')}")

    if abs(funding) >= SCREENER_FUNDING_ABS:
        if funding >= 0:
            sig_types.append("FUND_POS")
            signals.append(f"🔥 تمويل موجب {code_ltr(f'{funding * 100:+.4f}%')}")
        else:
            sig_types.append("FUND_NEG")
            signals.append(f"🧊 تمويل سالب {code_ltr(f'{funding * 100:+.4f}%')}")

    if len(signals) < SCREENER_MIN_SIGNALS:
        return None

    price = float(ticker.get("lastPrice", 0.0) or 0.0)

    repeat_reason = scr_repeat_reason(
        sym, sig_types, price, funding, trd15, trd1h, rvol15, oi1h
    )

    # منع الإرسال الدوري الفارغ (لا تغيير جوهري)
    if repeat_reason and repeat_reason.startswith("إعادة إرسال دورية"):
        return None

    meaning = scr_build_meaning(sig_types, funding, oi1h, trd15, trd1h, rvol15)

    summary = []
    if trd15 is not None:
        summary.append(f"TRD15 {trd15:.2f}x")
    if trd1h is not None:
        summary.append(f"TRD1H {trd1h:.2f}x")
    if rvol15 is not None:
        summary.append(f"RVOL15 {rvol15:.2f}x")
    if oi1h is not None:
        summary.append(f"OI1H {oi1h:+.2f}%")

    prev_count_scr = (scr_last_state.get(sym) or {}).get("count", 0)
    new_count_scr = prev_count_scr + 1

    lines = [
        f"🟨 <b>[رادار التأكيد] {ltr(sym)}</b>",
        f"💵 السعر: {code_ltr(f'${price}')} | 📦 حجم 24س: {code_ltr(f'${qvol / 1e6:.1f}M')}",
        f"⚡ الإشارات ({len(signals)}): {' • '.join(signals)}",
        f"💰 التمويل: {code_ltr(f'{funding * 100:+.4f}%')}",
    ]

    if summary:
        lines.append("📊 " + code_ltr(" | ".join(summary)))

    lines.append("──────────")
    lines.append(f"🧭 <b>دلالة السلوك:</b> {meaning}")

    if repeat_reason:
        lines.append(f"🔁 <b>سبب التكرار (تكرار رقم {new_count_scr}):</b> {repeat_reason}")

    scr_last_ts[sym] = now
    scr_last_state[sym] = {
        "types": sig_types,
        "price": price,
        "funding": funding,
        "trd15": trd15 if trd15 is not None else 0.0,
        "trd1h": trd1h if trd1h is not None else 0.0,
        "rvol15": rvol15 if rvol15 is not None else 0.0,
        "oi1h": oi1h if oi1h is not None else 0.0,
        "count": new_count_scr,
        "ts": now,
    }
    return "\n".join(lines)


def screener_loop():
    if not SCREENER_BOT_TOKEN or not SCREENER_CHAT_ID:
        print("Confirmation radar disabled: missing token/chat_id")
        return

    print("Confirmation radar loop started.")
    while True:
        started = time.time()
        try:
            funding_map = fut_get_funding_map()
            tickers = fetch_json(FUT_BASE, "/fapi/v1/ticker/24hr")

            if tickers:
                tickers_sorted = sorted(
                    tickers,
                    key=lambda t: float(t.get("quoteVolume", 0) or 0),
                    reverse=True
                )
                tickers_use = tickers_sorted[:SCREENER_MAX_SYMBOLS]

                with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                    futures = [ex.submit(scr_check_symbol, t, funding_map) for t in tickers_use]
                    for fut in as_completed(futures):
                        try:
                            msg = fut.result()
                        except Exception as e:
                            print("Confirmation radar worker error:", e)
                            continue
                        if msg:
                            send_tg_html(SCREENER_BOT_TOKEN, SCREENER_CHAT_ID, msg)
                            time.sleep(0.05)
        except Exception as e:
            print("Confirmation radar loop error:", e)

        elapsed = time.time() - started
        time.sleep(max(5.0, SCREENER_POLL_SEC - elapsed))


# ============================================================
# ========================= التشغيل ==========================
# ============================================================

def main():
    global spot_valid_symbols, AUTO_TRADFI_BASES
    print(f"Futures vol threshold: {FUT_MIN_QUOTE_VOL_24H/1e6:.1f}M | Spot vol threshold: {SPOT_MIN_QUOTE_VOL_24H/1e6:.1f}M")

    if EXCLUDE_STOCKS:
        AUTO_TRADFI_BASES = load_auto_tradfi()

    if not FUT_BOT_TOKEN or not FUT_CHAT_ID:
        print("WARNING: FUT_BOT_TOKEN / FUT_CHAT_ID missing -> futures disabled")
    if not SPOT_BOT_TOKEN or not SPOT_CHAT_ID:
        print("WARNING: SPOT_BOT_TOKEN / SPOT_CHAT_ID missing -> spot disabled")

    if FUT_BOT_TOKEN and FUT_CHAT_ID:
        send_tg_html(FUT_BOT_TOKEN, FUT_CHAT_ID,
                     "✅ بوت التنبيهات المدمج v16 يعمل الآن.\n"
                     "🟦 [فيوتشر] • 🟩 [سبوت] • 🟨 [رادار التأكيد]")

    if SPOT_BOT_TOKEN and SPOT_CHAT_ID and (SPOT_CHAT_ID != FUT_CHAT_ID or SPOT_BOT_TOKEN != FUT_BOT_TOKEN):
        send_tg_html(SPOT_BOT_TOKEN, SPOT_CHAT_ID,
                     "✅ بوت تنبيهات السبوت v16 يعمل الآن (حد الحجم 2M).")

    if SPOT_BOT_TOKEN and SPOT_CHAT_ID:
        spot_valid_symbols = spot_load_symbols()

    threads = []
    if FUT_BOT_TOKEN and FUT_CHAT_ID:
        t = threading.Thread(target=futures_loop, daemon=True); t.start(); threads.append(t)
    if SPOT_BOT_TOKEN and SPOT_CHAT_ID:
        t = threading.Thread(target=spot_loop, daemon=True); t.start(); threads.append(t)
    if SCREENER_BOT_TOKEN and SCREENER_CHAT_ID:
        t = threading.Thread(target=screener_loop, daemon=True); t.start(); threads.append(t)

    if not threads:
        print("No bot configuration found. Exiting."); return
    while True:
        time.sleep(60)


if __name__ == "__main__":
    main()
