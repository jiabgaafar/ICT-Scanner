import os
import time
import threading
import requests
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed

# ===== متغيرات البيئة الإلزامية =====
BOT_TOKEN = os.environ["BOT_TOKEN"].strip()
CHAT_ID = os.environ["CHAT_ID"].strip()

BASE_URL = "https://fapi.binance.com"

# ===== إعدادات عامة =====
CHANGE_COOLDOWN_SEC = int(os.getenv("CHANGE_COOLDOWN_SEC", "180"))
POLL_INTERVAL_SEC = int(os.getenv("POLL_INTERVAL_SEC", "30"))
MAX_WORKERS = int(os.getenv("MAX_WORKERS", "10"))

# ===== عتبات الفلاتر =====
MIN_QUOTE_VOL_24H = float(os.getenv("MIN_QUOTE_VOL_24H", "20000000"))
MOVE_15M_PCT = float(os.getenv("MOVE_15M_PCT", "3.0"))
RVOL_15M_MIN = float(os.getenv("RVOL_15M_MIN", "2.0"))
LIVE_VOL_MULT = float(os.getenv("LIVE_VOL_MULT", "1.5"))
LIVE_VOL_MIN_ELAPSED = int(os.getenv("LIVE_VOL_MIN_ELAPSED", "60"))
OI_SPIKE_PCT = float(os.getenv("OI_SPIKE_PCT", "5.0"))
OI_LOOKBACK_SEC = int(os.getenv("OI_LOOKBACK_SEC", "300"))
HIGH_FUNDING_ABS = float(os.getenv("HIGH_FUNDING_ABS", "0.0008"))
CROWDED_RATIO = float(os.getenv("CROWDED_RATIO", "0.75"))
CONTEXT_ENABLED = os.getenv("CONTEXT_ENABLED", "1") == "1"
ASCII_ONLY = os.getenv("ASCII_ONLY", "1") == "1"
EXCLUDE_STOCKS = os.getenv("EXCLUDE_STOCKS", "1") == "1"

# ===== عتبات التكرار عند التغيير =====
PRICE_CHANGE_RESEND_PCT = float(os.getenv("PRICE_CHANGE_RESEND_PCT", "1.0"))
FUNDING_CHANGE_RESEND = float(os.getenv("FUNDING_CHANGE_RESEND", "0.0005"))
OI_CHANGE_RESEND_PCT = float(os.getenv("OI_CHANGE_RESEND_PCT", "1.0"))
RVOL_CHANGE_RESEND = float(os.getenv("RVOL_CHANGE_RESEND", "0.5"))
LS_CHANGE_RESEND = float(os.getenv("LS_CHANGE_RESEND", "5.0"))

EXCLUDED_BASES = {
    "USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDE", "USDP", "USDD", "EUR"
}

# ===== قائمة الأسهم والـ ETFs المُرمّزة (تُستبعد) =====
EXCLUDED_STOCKS = {
    # أسهم شركات
    "AAPL", "MSFT", "GOOGL", "GOOG", "AMZN", "META", "NVDA", "TSLA",
    "AMD", "INTC", "NFLX", "BABA", "COIN", "MSTR", "HOOD", "PLTR",
    "CRCL", "DELL", "IBM", "NKE", "JPM", "MA", "DIS", "PYPL",
    "SHOP", "RIVN", "LCID", "NIO", "BIDU", "TSM", "ASML", "AVGO",
    "QCOM", "MU", "TXN", "ORCL", "CRM", "ADBE", "CSCO", "PEP",
    "KO", "MCD", "WMT", "COST", "TGT", "HD", "BAC", "WFC",
    "GS", "XOM", "CVX", "LLY", "PFE", "MRK", "UNH", "JNJ",
    "ABBV", "TMO", "ABT", "NVO", "SAP", "SONY", "TM", "GE",
    "BA", "CAT", "MMM", "HON", "UPS", "FDX", "SBUX", "UBER",
    "LYFT", "ABNB", "DASH", "SNOW", "WDAY", "TEAM", "ZM",
    "DOCU", "TWLO", "OKTA", "PANW", "CRWD", "ZS", "NET", "DDOG",
    "MDB", "RBLX", "AFRM", "SOFI", "GTLB", "SOPH", "FORM",
    "TWST", "VST", "AXTI", "NAVER", "BMNR", "DJT", "LITE", "SNDK",
    "MRNA", "NOK", "ACH", "TEM", "MUU", "NXPC", "SECZ", "ACHR",
    # ETFs ومؤشرات
    "SPY", "QQQ", "SQQQ", "TQQQ", "SOXL", "SOXS", "IWM", "VOO",
    "DIA", "ARKK", "XLE", "XLF", "XLK", "XLV", "XLY", "XLP",
    "XLI", "XLB", "XLU", "XLRE", "XLC", "VXX", "UVXY", "KORU",
    # اختياري: عملات مغطاة بالذهب (ليست أسهمًا) — أزل التعليق لاستبعادها
    # "PAXG", "XAUT",
}

AUTO_STOCK_BASES = set()

last_alert_ts = {}
last_alert_state = {}
oi_history = {}

LTR = "\u200e"


def ltr(s):
    return f"{LTR}{s}{LTR}"


def code_ltr(s):
    return f"<code>{LTR}{s}{LTR}</code>"


_tg_session = requests.Session()
_tg_session.headers.update({"User-Agent": "CryptoOIFlowAlerts/9.0-15m"})

_local = threading.local()


def get_session():
    if not hasattr(_local, "session"):
        s = requests.Session()
        s.headers.update({"User-Agent": "CryptoOIFlowAlerts/9.0-15m"})
        _local.session = s
    return _local.session


def fetch_json(path: str, params=None, retries: int = 3):
    url = f"{BASE_URL}{path}"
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


def send_tg_html(text: str) -> None:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    for _ in range(2):
        try:
            r = _tg_session.post(url, json=payload, timeout=15)
            if r.status_code == 429:
                wait = min(int(r.headers.get("Retry-After", "1")), 5)
                time.sleep(wait)
                continue
            if not r.ok:
                print(f"خطأ تيليجرام {r.status_code}: {r.text}")
            return
        except Exception as e:
            print("فشل طلب تيليجرام:", e)
            return


def load_auto_stock_set():
    """
    محاولة اكتشاف أسهم/ETFs تلقائياً من exchangeInfo (إن توفر الحقل).
    إن لم يتوفر، نعتمد على القائمة الثابتة EXCLUDED_STOCKS.
    """
    auto = set()
    try:
        info = fetch_json("/fapi/v1/exchangeInfo")
        for s in info.get("symbols", []):
            sym = s.get("symbol", "")
            if not sym.endswith("USDT"):
                continue
            base = sym[:-4]
            subtype = s.get("underlyingSubType") or []
            utype = str(s.get("underlyingType") or "").upper()
            ctype = str(s.get("contractType") or "").upper()
            blob = (utype + " " + ctype + " " + " ".join(map(str, subtype))).upper()
            if any(k in blob for k in ("STOCK", "EQUITY", "ETF", "TRADFI")):
                auto.add(base)
        print(f"اكتشاف تلقائي: {len(auto)} أسهم/ETFs")
    except Exception as e:
        print("تعذّر الاكتشاف التلقائي للأسهم:", e)
    return auto


def is_valid_usdt_perp(symbol: str) -> bool:
    if not symbol.endswith("USDT"):
        return False
    base = symbol[:-4]
    if base in EXCLUDED_BASES:
        return False
    if EXCLUDE_STOCKS and (base in EXCLUDED_STOCKS or base in AUTO_STOCK_BASES):
        return False
    if ASCII_ONLY and not base.isascii():
        return False
    return True


def get_funding_map():
    try:
        premium = fetch_json("/fapi/v1/premiumIndex")
        return {
            x.get("symbol"): float(x.get("lastFundingRate", 0.0) or 0.0)
            for x in premium if x.get("symbol")
        }
    except Exception as e:
        print("خطأ premiumIndex:", e)
        return {}


def get_oi(symbol: str):
    try:
        d = fetch_json("/fapi/v1/openInterest", {"symbol": symbol})
        return float(d.get("openInterest", 0.0) or 0.0)
    except Exception:
        return None


def update_oi_history(sym, oi, now):
    if oi is None or oi <= 0:
        return
    h = oi_history.get(sym)
    if h is None:
        h = deque(maxlen=40)
        oi_history[sym] = h
    h.append((now, oi))
    cutoff = now - max(OI_LOOKBACK_SEC * 3, 900)
    while h and h[0][0] < cutoff:
        h.popleft()


def get_oi_change_from_history(sym, now):
    h = oi_history.get(sym)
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
    if old_oi > 0:
        return (cur_oi - old_oi) / old_oi * 100.0
    return None


def get_klines(symbol: str, interval: str, limit: int = 22):
    try:
        return fetch_json("/fapi/v1/klines", {
            "symbol": symbol, "interval": interval, "limit": limit
        })
    except Exception:
        return None


def get_long_short_ratio(symbol: str, period: str):
    try:
        d = fetch_json("/futures/data/globalLongShortAccountRatio", {
            "symbol": symbol, "period": period, "limit": 1
        })
        if d and len(d) > 0:
            return float(d[0]["longAccount"]), float(d[0]["shortAccount"])
    except Exception:
        pass
    return None, None


def get_oi_change(symbol: str, period: str):
    try:
        d = fetch_json("/futures/data/openInterestHist", {
            "symbol": symbol, "period": period, "limit": 2
        })
        if d and len(d) >= 2:
            prev = float(d[-2]["sumOpenInterest"])
            cur = float(d[-1]["sumOpenInterest"])
            if prev > 0:
                return (cur - prev) / prev * 100.0
    except Exception:
        pass
    return None


def rvol_from_klines(kl, completed: bool = True):
    if not kl or len(kl) < 21:
        return None
    try:
        if completed:
            cur = float(kl[-2][7])
            prev_vols = [float(k[7]) for k in kl[-22:-2]]
        else:
            cur = float(kl[-1][7])
            prev_vols = [float(k[7]) for k in kl[:-1]]
        if not prev_vols:
            return None
        avg = sum(prev_vols) / len(prev_vols)
        if avg > 0:
            return cur / avg
    except Exception:
        pass
    return None


def price_change_from_klines(kl):
    try:
        if kl and len(kl) >= 2:
            prev_close = float(kl[-2][4])
            cur_close = float(kl[-1][4])
            if prev_close > 0:
                return (cur_close - prev_close) / prev_close * 100.0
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
        full_vols = [float(k[7]) for k in kl[-21:-1]]
        if not full_vols:
            return None
        avg_vol = sum(full_vols) / len(full_vols)
        if avg_vol <= 0:
            return None
        expected = avg_vol * (elapsed / 900.0)
        if expected <= 0:
            return None
        return cur_vol / expected
    except Exception:
        return None


def context_line(label, chg, rvol, oi, long_r, short_r):
    parts = []
    if chg is not None:
        parts.append(f"{chg:+.2f}%")
    if rvol is not None:
        parts.append(f"RVOL {rvol:.2f}x")
    if oi is not None:
        parts.append(f"OI {oi:+.2f}%")
    if long_r is not None and short_r is not None:
        parts.append(f"L/S {long_r * 100:.0f}/{short_r * 100:.0f}")
    if not parts:
        return None
    return f"{label}: {code_ltr(' | '.join(parts))}"


def trigger_signature(reasons):
    types = []
    if any("حركة 15د" in r for r in reasons): types.append("MOVE")
    if any("RVOL 15د" in r for r in reasons): types.append("RVOL")
    if any("حجم لحظي" in r for r in reasons): types.append("LIVEVOL")
    if any("قفزة OI" in r for r in reasons): types.append("OI")
    if any("تمويل موجب" in r for r in reasons): types.append("FUND+")
    if any("تمويل سالب" in r for r in reasons): types.append("FUND-")
    if any("ازدحام شرائي" in r for r in reasons): types.append("LONG")
    if any("ازدحام بيعي" in r for r in reasons): types.append("SHORT")
    return ",".join(types)


def meaningful_change(sym, sig, price, funding, oi_chg, rvol_15m, long15, chg15):
    prev = last_alert_state.get(sym)
    if not prev:
        return True, "أول تنبيه"
    if sig != prev.get("sig"):
        if prev.get("sig") is None:
            return True, "عاد المحفز بعد اختفائه"
        return True, "تغير نوع المحفز"
    if prev.get("price") and abs(price - prev["price"]) / prev["price"] * 100 >= PRICE_CHANGE_RESEND_PCT:
        return True, "تغير السعر"
    if abs(funding - prev.get("funding", 0.0)) >= FUNDING_CHANGE_RESEND:
        return True, "تغير التمويل"
    if oi_chg is not None and prev.get("oi") is not None:
        if abs(oi_chg - prev["oi"]) >= OI_CHANGE_RESEND_PCT:
            return True, "تغير OI"
    if rvol_15m is not None and prev.get("rvol") is not None:
        if abs(rvol_15m - prev["rvol"]) >= RVOL_CHANGE_RESEND:
            return True, "تغير RVOL"
    if long15 is not None and prev.get("long") is not None:
        if abs(long15 * 100 - prev["long"] * 100) >= LS_CHANGE_RESEND:
            return True, "تغير نسبة الحسابات"
    if chg15 is not None and prev.get("chg15") is not None:
        if (chg15 > 0 and prev["chg15"] < 0) or (chg15 < 0 and prev["chg15"] > 0):
            if abs(chg15 - prev["chg15"]) >= MOVE_15M_PCT * 0.5:
                return True, "انعكاس الاتجاه"
    return False, ""


def build_explanation(p_chg, funding, oi_chg, p_rvol, live_vol, p_long, p_short,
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

    high_vol = (p_rvol is not None and p_rvol >= RVOL_15M_MIN) or \
               (live_vol is not None and live_vol >= LIVE_VOL_MULT)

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


def check_symbol(ticker: dict, funding_map: dict):
    sym = ticker.get("symbol", "")
    if not is_valid_usdt_perp(sym):
        return None

    qvol = float(ticker.get("quoteVolume", 0.0) or 0.0)
    if qvol < MIN_QUOTE_VOL_24H:
        return None

    price = float(ticker.get("lastPrice", 0.0) or 0.0)
    now = time.time()

    oi = get_oi(sym)
    if oi is not None and oi > 0:
        update_oi_history(sym, oi, now)
    oi_chg = get_oi_change_from_history(sym, now)

    if now - last_alert_ts.get(sym, 0.0) < CHANGE_COOLDOWN_SEC:
        return None

    reasons = []
    funding = funding_map.get(sym, 0.0)
    p_chg = None
    p_rvol = None
    live_vol = None
    p_long, p_short = None, None

    kl15 = get_klines(sym, "15m", 22)
    if kl15 and len(kl15) >= 1:
        o = float(kl15[-1][1])
        c = float(kl15[-1][4])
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
            reasons.append(f"🔥 تمويل موجب {code_ltr(f'{funding * 100:+.4f}%')}")
        else:
            reasons.append(f"🧊 تمويل سالب {code_ltr(f'{funding * 100:+.4f}%')}")

    p_long, p_short = get_long_short_ratio(sym, "15m")
    if p_long is not None:
        if p_long >= CROWDED_RATIO:
            reasons.append(f"👥 ازدحام شرائي {code_ltr(f'{p_long * 100:.0f}%')}")
        elif p_short is not None and p_short >= CROWDED_RATIO:
            reasons.append(f"👥 ازدحام بيعي {code_ltr(f'{p_short * 100:.0f}%')}")

    if not reasons:
        if sym in last_alert_state:
            last_alert_state[sym]["sig"] = None
        return None

    sig = trigger_signature(reasons)
    changed, change_reason = meaningful_change(
        sym, sig, price, funding, oi_chg, p_rvol, p_long, p_chg
    )
    if not changed:
        return None

    c1h_chg = c1h_rvol = c1h_oi = c1h_long = c1h_short = None
    c4h_chg = c4h_rvol = c4h_oi = c4h_long = c4h_short = None
    ctx_lines = []

    if CONTEXT_ENABLED:
        kl1h = get_klines(sym, "1h", 22)
        c1h_chg = price_change_from_klines(kl1h) if kl1h else None
        c1h_rvol = rvol_from_klines(kl1h, completed=True) if kl1h else None
        c1h_oi = get_oi_change(sym, "1h")
        c1h_long, c1h_short = get_long_short_ratio(sym, "1h")
        line1h = context_line("ساعة", c1h_chg, c1h_rvol, c1h_oi, c1h_long, c1h_short)
        if line1h:
            ctx_lines.append(line1h)

        kl4h = get_klines(sym, "4h", 22)
        c4h_chg = price_change_from_klines(kl4h) if kl4h else None
        c4h_rvol = rvol_from_klines(kl4h, completed=True) if kl4h else None
        c4h_oi = get_oi_change(sym, "4h")
        c4h_long, c4h_short = get_long_short_ratio(sym, "4h")
        line4h = context_line("4س", c4h_chg, c4h_rvol, c4h_oi, c4h_long, c4h_short)
        if line4h:
            ctx_lines.append(line4h)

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

    explanation = build_explanation(
        p_chg, funding, oi_chg, p_rvol, live_vol, p_long, p_short,
        c1h_chg, c1h_oi, c1h_long, c1h_short,
        c4h_chg, c4h_oi, c4h_long, c4h_short
    )

    lines = [
        f"{icon} <b>{ltr(sym)}</b>",
        f"💵 السعر: {code_ltr(f'${price}')} | 📦 حجم 24س: {code_ltr(f'${qvol / 1e6:.1f}M')}",
        f"⚡ المحفزات: {' • '.join(reasons)}",
        f"💰 التمويل: {code_ltr(f'{funding * 100:+.4f}%')}",
    ]
    if p_long is not None and p_short is not None:
        lines.append(
            f"👥 حسابات 15د: {code_ltr(f'{p_long * 100:.0f}% شراء / {p_short * 100:.0f}% بيع')}"
        )
    if ctx_lines:
        lines.append("──────────")
        lines.extend(ctx_lines)
    lines.append("──────────")
    lines.append(f"🧠 <b>القراءة:</b> {explanation}")
    if change_reason and change_reason not in ("أول تنبيه", ""):
        lines.append(f"🔁 <b>سبب التكرار:</b> {change_reason}")

    last_alert_ts[sym] = now
    last_alert_state[sym] = {
        "sig": sig,
        "price": price,
        "funding": funding,
        "oi": oi_chg if oi_chg is not None else 0.0,
        "rvol": p_rvol if p_rvol is not None else 0.0,
        "long": p_long if p_long is not None else 0.0,
        "chg15": p_chg if p_chg is not None else 0.0,
        "ts": now,
    }
    return "\n".join(lines)


def main():
    global AUTO_STOCK_BASES
    if EXCLUDE_STOCKS:
        AUTO_STOCK_BASES = load_auto_stock_set()
    send_tg_html("✅ بوت تنبيهات OI والتدفقات (v9 — الأسهم مستبعدة) يعمل الآن.")
    while True:
        started = time.time()
        try:
            funding_map = get_funding_map()
            tickers = fetch_json("/fapi/v1/ticker/24hr")
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                futures = [ex.submit(check_symbol, t, funding_map) for t in tickers]
                for fut in as_completed(futures):
                    try:
                        msg = fut.result()
                    except Exception as e:
                        print("خطأ في خيط العمل:", e)
                        continue
                    if msg:
                        send_tg_html(msg)
                        time.sleep(0.05)
        except Exception as e:
            print("خطأ في الدورة:", e)

        elapsed = time.time() - started
        sleep_for = max(5.0, POLL_INTERVAL_SEC - elapsed)
        time.sleep(sleep_for)


if __name__ == "__main__":
    main()
