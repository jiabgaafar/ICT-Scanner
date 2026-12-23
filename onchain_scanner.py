import os
import time
import threading
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

# ===== متغيرات البيئة الإلزامية =====
BOT_TOKEN = os.environ["BOT_TOKEN"].strip()
CHAT_ID = os.environ["CHAT_ID"].strip()

BASE_URL = "https://fapi.binance.com"

# ===== إعدادات عامة =====
COOLDOWN_SEC = int(os.getenv("COOLDOWN_SEC", "900"))
POLL_INTERVAL_SEC = int(os.getenv("POLL_INTERVAL_SEC", "45"))
MAX_WORKERS = int(os.getenv("MAX_WORKERS", "10"))

# ===== عتبات الفلاتر =====
MIN_QUOTE_VOL_24H = float(os.getenv("MIN_QUOTE_VOL_24H", "20000000"))
# الشمعة الأساسية أصبحت 15د، مع دعم الأسماء القديمة
MOVE_15M_PCT = float(os.getenv("MOVE_15M_PCT", os.getenv("MOVE_5M_PCT", "3.0")))
RVOL_15M_MIN = float(os.getenv("RVOL_15M_MIN", os.getenv("RVOL_5M_MIN", "2.0")))
OI_SPIKE_PCT = float(os.getenv("OI_SPIKE_PCT", "5.0"))
HIGH_FUNDING_ABS = float(os.getenv("HIGH_FUNDING_ABS", "0.0008"))
CROWDED_RATIO = float(os.getenv("CROWDED_RATIO", "0.75"))
CONTEXT_ENABLED = os.getenv("CONTEXT_ENABLED", "1") == "1"
ASCII_ONLY = os.getenv("ASCII_ONLY", "1") == "1"

EXCLUDED_BASES = {
    "USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDE", "USDP", "USDD", "EUR"
}

last_alert_ts = {}
prev_oi = {}

LTR = "\u200e"


def ltr(s):
    return f"{LTR}{s}{LTR}"


def code_ltr(s):
    """كتلة LTR آمنة لتيليجرام لمنع انكسار الأسطر وقلب الإشارات."""
    return f"<code>{LTR}{s}{LTR}</code>"


_tg_session = requests.Session()
_tg_session.headers.update({"User-Agent": "CryptoOIFlowAlerts/7.0-15m"})

_local = threading.local()


def get_session():
    if not hasattr(_local, "session"):
        s = requests.Session()
        s.headers.update({"User-Agent": "CryptoOIFlowAlerts/7.0-15m"})
        _local.session = s
    return _local.session


def fetch_json(path: str, params=None):
    r = get_session().get(f"{BASE_URL}{path}", params=params, timeout=15)
    r.raise_for_status()
    return r.json()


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


def is_valid_usdt_perp(symbol: str) -> bool:
    if not symbol.endswith("USDT"):
        return False
    base = symbol[:-4]
    if base in EXCLUDED_BASES:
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


def build_explanation(p_chg, funding, oi_chg_prev, p_rvol, p_long, p_short,
                      c1h_chg, c1h_oi, c1h_long, c1h_short,
                      c4h_chg, c4h_oi, c4h_long, c4h_short):
    # 1) اتجاه مركب (15د + 1س + 4س)
    vals = [x for x in (p_chg, c1h_chg, c4h_chg) if x is not None]
    trend = sum(vals) / len(vals) if vals else 0.0
    dir_up = trend > 0.1
    dir_down = trend < -0.1

    # 2) ازدحام الحسابات
    long_crowded = any(x is not None and x >= CROWDED_RATIO for x in (p_long, c1h_long, c4h_long))
    short_crowded = any(x is not None and x >= CROWDED_RATIO for x in (p_short, c1h_short, c4h_short))

    high_pos_funding = funding >= HIGH_FUNDING_ABS
    high_neg_funding = funding <= -HIGH_FUNDING_ABS

    # 3) حالة OI
    oi_vals = [x for x in (oi_chg_prev, c1h_oi, c4h_oi) if x is not None]
    oi_avg = sum(oi_vals) / len(oi_vals) if oi_vals else 0.0
    oi_up = oi_avg > 0.3
    oi_down = oi_avg < -0.3

    high_vol = p_rvol is not None and p_rvol >= RVOL_15M_MIN

    if long_crowded:
        crowding_label = "ازدحام شرائي"
    elif short_crowded:
        crowding_label = "ازدحام بيعي"
    elif high_pos_funding:
        crowding_label = "تمويل موجب متطرف"
    elif high_neg_funding:
        crowding_label = "تمويل سالب متطرف"
    else:
        crowding_label = ""

    # === حالات السكويز / التصفية ===
    if dir_up and oi_down:
        if high_neg_funding or short_crowded:
            return "🟢 <b>تصفية شورت / تغطية بيعية:</b> السعر يصعد مع انخفاض OI وتمويل سالب/حسابات بيعية؛ البائعون يغلقون مراكزهم إجبارياً."
        return "🟠 <b>صعود بإغلاق مراكز (Short Covering):</b> صعود مدعوم بتقليص المراكز لا بفتح شراء جديد؛ قد يكون ارتداداً هشاً."

    if dir_down and oi_down:
        if high_pos_funding or long_crowded:
            return "🔴 <b>تصفية لونج / إغلاق شرائي:</b> السعر يهبط مع انخفاض OI وتمويل موجب/حسابات شرائية؛ الشرائيون يغلقون مراكزهم."
        return "🔴 <b>هبوط بإغلاق مراكز (Long Liquidation):</b> ضغط بيعي ناتج عن إغلاق مراكز لا عن شورتات جديدة."

    # === حالات الترند الحقيقي ===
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

    # === ازدحام/تمويل متطرف مع اتجاه واضح ===
    if dir_up and (long_crowded or high_pos_funding):
        return f"⚠️ <b>{crowding_label} مع صعود:</b> الاتجاه صاعد لكن مع ازدحام/تمويل موجب؛ خطر تصفية لونج عند أي انعكاس مفاجئ."

    if dir_down and (short_crowded or high_neg_funding):
        return f"🧊 <b>{crowding_label} مع هبوط:</b> ضغط بيعي/تمويل سالب؛ لا تطارد البيع، وراقب ارتداداً لتصفية شورت."

    # === حالات التمويل المتطرف بدون OI واضح ===
    if dir_up and high_neg_funding and not oi_up:
        return "🟢 <b>ضغط شورت محتمل:</b> تمويل سالب متطرف مع صعود السعر؛ قد يتحول إلى سكويز إذا استمر الشراء."

    if dir_down and high_pos_funding and not oi_up:
        return "🔴 <b>خطر تصفية لونج محتمل:</b> تمويل موجب متطرف مع هبوط السعر؛ المراكز الشرائية تحت الضغط."

    # === حالات الازدحام أو التمويل المتطرف مع هدوء الاتجاه/OI ===
    if long_crowded:
        return "👥 <b>ازدحام شرائي بلا زخم واضح:</b> أغلبية الحسابات شرائية لكن السعر وOI هادئان؛ راقب كسراً صعودياً بتأكيد الحجم أو ارتداداً خادعاً (فخ)."

    if short_crowded:
        return "👥 <b>ازدحام بيعي بلا زخم واضح:</b> أغلبية الحسابات بيعية لكن السعر وOI هادئان؛ راقب كسراً هابطاً أو سكويز شورت عند أي ارتداد."

    if high_neg_funding:
        return "🧊 <b>تمويل سالب متطرف مع هدوء سعري/OI:</b> البائعون يدفعون تكلفة عالية؛ راقب ارتداداً أو إشارة دخول شراء لتصفية شورت."

    if high_pos_funding:
        return "🔥 <b>تمويل موجب متطرف مع هدوء سعري/OI:</b> الشرائيون يدفعون تكلفة عالية؛ راقب هبوطاً أو إشارة بيع لتصفية لونج."

    # === RVOL فقط ===
    if high_vol:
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

    # تحديث OI قبل فحص التهدئة
    oi = get_oi(sym)
    oi_chg_prev = None
    if oi is not None and oi > 0:
        if sym in prev_oi and prev_oi[sym] > 0:
            oi_chg_prev = (oi - prev_oi[sym]) / prev_oi[sym] * 100.0
        prev_oi[sym] = oi

    if now - last_alert_ts.get(sym, 0.0) < COOLDOWN_SEC:
        return None

    reasons = []
    funding = funding_map.get(sym, 0.0)

    # ===== الشمعة الأساسية: 15 دقيقة =====
    p_chg = None
    p_rvol = None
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

    if oi_chg_prev is not None and oi_chg_prev >= OI_SPIKE_PCT:
        reasons.append(f"📈 قفزة OI {code_ltr(f'{oi_chg_prev:+.2f}%')}")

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
        return None

    # ===== سياق: 1 ساعة + 4 ساعات =====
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

    # ===== الأيقونة الرئيسية =====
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
        p_chg, funding, oi_chg_prev, p_rvol, p_long, p_short,
        c1h_chg, c1h_oi, c1h_long, c1h_short,
        c4h_chg, c4h_oi, c4h_long, c4h_short
    )

    # ===== بناء الرسالة النهائية =====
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

    last_alert_ts[sym] = now
    return "\n".join(lines)


def main():
    send_tg_html("✅ بوت تنبيهات OI والتدفقات (v7 — شمعة 15د) يعمل الآن.")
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
