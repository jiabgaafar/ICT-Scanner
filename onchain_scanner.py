import os
import time
import json
import requests
from datetime import datetime, timezone

# ====== الإعدادات ======
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]
KOTE_API_KEY = os.getenv("KOTE_API_KEY", "").strip()

CHANNEL_NAME = os.getenv("CHANNEL_NAME", "Crypto Whale Sniper🐋").strip()
BOT_NAME = "أون تشين BTC"

CACHE_FILE = os.getenv("CACHE_FILE", "onchain_btc_cache.json").strip()
BINANCE_SPOT = "https://data-api.binance.vision"
OKX_BASE = "https://www.okx.com"

# وضع التشغيل: 0 = مستمر 24/7 (Railway)، 1 = دورة واحدة ثم خروج (GitHub Actions)
RUN_ONCE = os.getenv("RUN_ONCE", "0").strip() == "1"
LOOP_INTERVAL_SEC = int(os.getenv("LOOP_INTERVAL_SEC", "300"))

# ====== عتبات التنبيه ======
NETFLOW_ALERT_BTC = 3000       # BTC
RESERVE_ALERT_PCT = 1.5        # %
WHALE_ALERT_PCT = 1.0          # %
OI_ALERT_PCT = 1.5             # % (5د)
FUNDING_EXTREME = 0.05         # %
RVOL_ALERT = 2.0               # x

# فترات تهدئة التنبيهات (ثانية)
COOLDOWNS = {
    "oi": 1800,       # 30 د
    "funding": 3600,  # 60 د
    "rvol": 1800,     # 30 د
    "netflow": 1800,  # 30 د
    "reserve": 3600,  # 60 د
    "whales": 3600,   # 60 د
}
PERIODIC_REPORT_SEC = 14400  # تقرير دوري كل 4 ساعات

TRIGGER_LABELS = {
    "OI": "تغير OI",
    "Funding": "تمويل متطرف",
    "RVOL": "حجم نسبي مرتفع",
    "Netflow": "تدفق منصات",
    "Reserve": "تغير الاحتياطي",
    "Whales": "تحرك الحيتان",
}

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 OnChainBTC/8.3"})
DEBUG = os.getenv("DEBUG", "").strip() == "1"


# ====== أدوات عامة ======
def safe_get(url, params=None, timeout=10):
    try:
        res = session.get(url, params=params, timeout=timeout)
        if res.status_code == 200:
            return res.json()
        if DEBUG:
            print(f"⚠️ HTTP {res.status_code} from {url}")
    except Exception as e:
        if DEBUG:
            print(f"⚠️ safe_get: {e}")
    return None


def send_telegram(message):
    if not BOT_TOKEN or not CHAT_IDS:
        return False
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    any_ok = False
    for cid in CHAT_IDS:
        payload = {
            "chat_id": cid,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        try:
            res = session.post(url, json=payload, timeout=15)
            if res.status_code == 429:
                retry_after = 5
                try:
                    retry_after = float(res.json().get("parameters", {}).get("retry_after", 5))
                except Exception:
                    pass
                time.sleep(retry_after)
                res = session.post(url, json=payload, timeout=15)
            if res.status_code == 200:
                any_ok = True
            elif DEBUG:
                print(f"⚠️ Telegram {cid}: HTTP {res.status_code} - {res.text[:200]}")
        except Exception as e:
            print(f"❌ فشل الإرسال إلى {cid}: {e}")
        time.sleep(1.5)
    return any_ok


def format_money(amount):
    sign = "-" if amount < 0 else ""
    a = abs(amount)
    if a >= 1_000_000_000:
        return f"{sign}${a/1_000_000_000:.2f}B"
    if a >= 1_000_000:
        return f"{sign}${a/1_000_000:.2f}M"
    if a >= 1_000:
        return f"{sign}${a/1_000:.1f}K"
    return f"{sign}${a:.0f}"


def format_btc(amount):
    if amount is None:
        return "—"
    if abs(amount) >= 1_000_000:
        return f"{amount/1_000_000:.2f}M BTC"
    if abs(amount) >= 1_000:
        return f"{amount/1_000:.1f}K BTC"
    return f"{amount:,.0f} BTC"


def format_chg(chg):
    if chg is None:
        return "—"
    if abs(chg) < 0.005:
        return "0.00%"
    return f"{chg:+.2f}%"


def format_countdown(next_ms):
    if not next_ms:
        return ""
    now_ms = int(time.time() * 1000)
    diff = next_ms - now_ms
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
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


def save_cache(cache):
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"⚠️ save_cache: {e}")


def should_alert(key, cache, now):
    last = cache.get("alerts", {}).get(key, 0)
    return (now - last) >= COOLDOWNS.get(key, 1800)


def mark_alert(key, cache, now):
    if "alerts" not in cache or not isinstance(cache["alerts"], dict):
        cache["alerts"] = {}
    cache["alerts"][key] = now


# ====== KoteCharts ======
def init_kotecharts():
    try:
        from kotecharts import KoteCharts
        return KoteCharts(api_key=KOTE_API_KEY)
    except Exception as e:
        print(f"❌ kotecharts: {e}")
        return None


def kc_latest(kc, chart_id):
    try:
        data = kc.latest(chart_id)
        if isinstance(data, dict):
            if DEBUG:
                print(f"🔍 {chart_id} keys: {list(data.keys())}")
            return data
        return {}
    except Exception as e:
        print(f"⚠️ فشل جلب {chart_id}: {e}")
        return {}


def extract_whale(whale_data):
    keys_10k = ['btc10kPlus', 'btc_10k_plus', 'whale_10k_plus', 'over_10k', 'over10k']
    keys_1k = ['btc1kTo10k', 'btc_1k_to_10k', 'whale_1k_10k', 'from_1k_to_10k']
    keys_100 = ['btc100To1k', 'btc_100_to_1k', 'shark_100_1k', 'from_100_to_1k']

    def g(keys):
        for k in keys:
            if k in whale_data and whale_data[k] not in (None, ""):
                try:
                    return float(whale_data[k])
                except Exception:
                    pass
        return None

    return g(keys_10k), g(keys_1k), g(keys_100)


# ====== Binance/OKX ======
def get_btc_price_fallback():
    data = safe_get(f"{BINANCE_SPOT}/api/v3/ticker/24hr", {"symbol": "BTCUSDT"}, timeout=10)
    if isinstance(data, dict):
        try:
            return float(data.get("lastPrice", 0) or 0)
        except Exception:
            pass
    return 0.0


def get_btc_rvol(interval="15m", limit=20):
    klines = safe_get(f"{BINANCE_SPOT}/api/v3/klines", {
        "symbol": "BTCUSDT", "interval": interval, "limit": limit
    }, timeout=10)
    if not isinstance(klines, list) or len(klines) < 3:
        return None
    try:
        c = klines[-2]
        o = float(c[1])
        cl = float(c[4])
        v = float(c[7])
        chg = ((cl - o) / o) * 100 if o > 0 else 0.0
        prev = klines[:-2]
        avg = sum(float(x[7]) for x in prev) / len(prev) if prev else 0.0
        rvol = v / avg if avg > 0 else 0.0
        return {"rvol": rvol, "vol_usd": v, "change": chg, "close": cl, "interval": interval}
    except Exception as e:
        if DEBUG:
            print(f"⚠️ RVOL error: {e}")
        return None


def get_btc_oi_okx():
    res = {"oi_usd": None, "oi_btc": None, "oi_chg": None}

    rubik = safe_get(f"{OKX_BASE}/api/v5/rubik/stat/contracts/open-interest-volume", {
        "ccy": "BTC", "period": "5m"
    }, timeout=10)
    if rubik and isinstance(rubik.get("data"), list) and len(rubik["data"]) >= 2:
        try:
            rows = rubik["data"]
            new_oi = float(rows[0][1])
            old_oi = float(rows[1][1])
            res["oi_usd"] = new_oi
            res["oi_chg"] = ((new_oi - old_oi) / old_oi) * 100 if old_oi > 0 else 0.0
        except Exception as e:
            if DEBUG:
                print(f"⚠️ OI rubik error: {e}")

    pub = safe_get(f"{OKX_BASE}/api/v5/public/open-interest", {
        "instType": "SWAP", "instId": "BTC-USDT-SWAP"
    }, timeout=10)
    if pub and isinstance(pub.get("data"), list) and len(pub["data"]) > 0:
        try:
            item = pub["data"][0]
            if item.get("oiCcy") not in (None, ""):
                res["oi_btc"] = float(item["oiCcy"])
        except Exception as e:
            if DEBUG:
                print(f"⚠️ OI public error: {e}")

    if res["oi_usd"] is None and res["oi_btc"] is None:
        return None
    return res


def get_btc_funding_okx():
    data = safe_get(f"{OKX_BASE}/api/v5/public/funding-rate", {
        "instId": "BTC-USDT-SWAP"
    }, timeout=10)
    if not data or not isinstance(data.get("data"), list) or len(data["data"]) == 0:
        return None
    try:
        item = data["data"][0]
        fr = float(item.get("fundingRate", 0) or 0) * 100
        nxt = None
        if item.get("nextFundingRate") not in (None, ""):
            nxt = float(item["nextFundingRate"]) * 100
        ft = int(item.get("fundingTime", 0) or 0)
        return {"funding": fr, "next_funding": nxt, "next_time": ft}
    except Exception as e:
        if DEBUG:
            print(f"⚠️ Funding error: {e}")
        return None


# ====== القراءة المركبة ======
def interpret_combined(net_btc, oi_chg, funding, rvol, change_15m,
                       reserve_chg_pct=None, whale_chg_pct=None):
    lines = []

    if net_btc is not None:
        if net_btc < -1000:
            lines.append("🟢 تدفق سلبي قوي (سحب من المنصات) = تجميع")
        elif net_btc < 0:
            lines.append("🟢 تدفق سلبي (سحب) = ميل للتجميع")
        elif net_btc > 1000:
            lines.append("🔴 تدفق موجب قوي (إيداع للمنصات) = نية بيع")
        elif net_btc > 0:
            lines.append("🔴 تدفق موجب = ميل للتوزيع")

    if reserve_chg_pct is not None:
        if reserve_chg_pct <= -0.5:
            lines.append("🟢 احتياطي المنصات ينخفض = ضغط شراء محتمل")
        elif reserve_chg_pct >= 0.5:
            lines.append("🔴 احتياطي المنصات يرتفع = ضغط بيع محتمل")

    if whale_chg_pct is not None:
        if whale_chg_pct >= 0.5:
            lines.append("🐋 الحيتان تزيد أرصدتها = تجميع")
        elif whale_chg_pct <= -0.5:
            lines.append("🐋 الحيتان تخفض أرصدتها = توزيع")

    if oi_chg is not None and change_15m is not None:
        if abs(oi_chg) < 0.15:
            lines.append("⚪ OI مستقر (لا تغير مؤثر)")
        else:
            up = change_15m > 0
            if up and oi_chg > 0:
                lines.append("🟢 OI يرتفع مع الصعود = أموال شرائية جديدة")
            elif up and oi_chg < 0:
                lines.append("🟡 OI ينخفض مع الصعود = إغلاق شورتات")
            elif not up and oi_chg > 0:
                lines.append("🔴 OI يرتفع مع الهبوط = شورتات جديدة")
            elif not up and oi_chg < 0:
                lines.append("🟡 OI ينخفض مع الهبوط = تصفية لونجات")

    if funding is not None:
        if funding >= 0.10:
            lines.append("🚨 تمويل موجب متطرف = ازدحام شرائي (خطر تصحيح)")
        elif funding <= -0.10:
            lines.append("🚨 تمويل سالب متطرف = ازدحام بيعي (احتمال Short Squeeze)")
        elif funding >= 0.03:
            lines.append("🟠 تمويل موجب مرتفع = ميل شرائي")
        elif funding <= -0.03:
            lines.append("🔵 تمويل سالب مرتفع = ميل بيعي")

    if rvol is not None and rvol >= RVOL_ALERT:
        direction = "صعودي" if (change_15m or 0) > 0 else "هبوطي"
        lines.append(f"🔥 RVOL مرتفع ({rvol:.2f}x) = زخم {direction}")

    return "\n".join(lines)


# ====== دورة الفحص ======
def run_once():
    if not KOTE_API_KEY:
        print("❌ KOTE_API_KEY غير موجود")
        return

    now = time.time()
    cache = load_cache()
    kc = init_kotecharts()

    # 1) On-chain
    netflow_data = kc_latest(kc, "exchange-netflow") if kc else {}
    reserve_data = kc_latest(kc, "exchange-reserve") if kc else {}
    whale_data = kc_latest(kc, "whale-accumulation-score") if kc else {}

    net_btc = None
    price_usd = 0.0
    if netflow_data:
        try:
            net_btc = float(netflow_data.get("exNetBtc", 0))
        except Exception:
            net_btc = None
        try:
            price_usd = float(netflow_data.get("usd", 0) or 0)
        except Exception:
            price_usd = 0.0

    reserve_btc = None
    if reserve_data:
        try:
            reserve_btc = float(reserve_data.get("reserve", reserve_data.get("exReserveBtc", 0)))
        except Exception:
            reserve_btc = None

    b_10k, b_1k, b_100 = extract_whale(whale_data)
    whale_total = None
    if any(x is not None for x in (b_10k, b_1k, b_100)):
        whale_total = sum(x for x in (b_10k, b_1k, b_100) if x is not None)

    if price_usd <= 0:
        price_usd = get_btc_price_fallback()

    # 2) المشتقات
    oi_data = get_btc_oi_okx()
    fund_data = get_btc_funding_okx()
    rvol_data = get_btc_rvol("15m", 20)

    has_onchain = any([net_btc is not None, reserve_btc is not None, whale_total is not None])
    has_derivs = any([oi_data, fund_data, rvol_data])

    if not has_onchain and not has_derivs:
        print("❌ لا توجد بيانات متاحة من أي مصدر — إلغاء الإرسال")
        return

    # 3) التغيرات عن آخر قراءة
    chgs = {}
    if reserve_btc is not None and cache.get("reserve_btc"):
        chgs["reserve_pct"] = (reserve_btc - cache["reserve_btc"]) / cache["reserve_btc"] * 100
    if whale_total is not None and cache.get("whale_total"):
        chgs["whale_pct"] = (whale_total - cache["whale_total"]) / cache["whale_total"] * 100

    # 4) القراءة المركبة
    change_15m = rvol_data["change"] if rvol_data else None
    combined = interpret_combined(
        net_btc=net_btc,
        oi_chg=oi_data["oi_chg"] if oi_data else None,
        funding=fund_data["funding"] if fund_data else None,
        rvol=rvol_data["rvol"] if rvol_data else None,
        change_15m=change_15m,
        reserve_chg_pct=chgs.get("reserve_pct"),
        whale_chg_pct=chgs.get("whale_pct"),
    )

    # 5) قرار الإرسال
    triggers = []
    if oi_data and oi_data["oi_chg"] is not None and abs(oi_data["oi_chg"]) >= OI_ALERT_PCT and should_alert("oi", cache, now):
        triggers.append("OI")
    if fund_data and abs(fund_data["funding"]) >= FUNDING_EXTREME and should_alert("funding", cache, now):
        triggers.append("Funding")
    if rvol_data and rvol_data["rvol"] >= RVOL_ALERT and should_alert("rvol", cache, now):
        triggers.append("RVOL")
    if net_btc is not None and abs(net_btc) >= NETFLOW_ALERT_BTC and should_alert("netflow", cache, now):
        triggers.append("Netflow")
    if reserve_btc is not None and "reserve_pct" in chgs and abs(chgs["reserve_pct"]) >= RESERVE_ALERT_PCT and should_alert("reserve", cache, now):
        triggers.append("Reserve")
    if whale_total is not None and "whale_pct" in chgs and abs(chgs["whale_pct"]) >= WHALE_ALERT_PCT and should_alert("whales", cache, now):
        triggers.append("Whales")

    is_manual = os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"
    last_report = cache.get("last_report", 0)
    need_periodic = (now - last_report) >= PERIODIC_REPORT_SEC

    should_send = bool(triggers) or is_manual or need_periodic or not cache

    # 6) بناء الرسالة
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    onchain_lines = []
    if net_btc is not None:
        flow = "🟢 تجميع (سحب)" if net_btc < 0 else ("🔴 توزيع (إيداع)" if net_btc > 0 else "⚪ محايد")
        onchain_lines.append(f"• صافي التدفق: <b>{net_btc:,.0f} BTC</b>")
        onchain_lines.append(f"  {flow} | {format_money(net_btc * price_usd)}")
    if reserve_btc is not None:
        delta = f" ({chgs['reserve_pct']:+.2f}%)" if "reserve_pct" in chgs else ""
        onchain_lines.append(f"• الاحتياطي: <b>{reserve_btc:,.0f} BTC</b>{delta}")
        onchain_lines.append(f"  {format_money(reserve_btc * price_usd)}")
    if whale_total is not None:
        delta = f" ({chgs['whale_pct']:+.2f}%)" if "whale_pct" in chgs else ""
        onchain_lines.append(f"• الحيتان: <b>{format_btc(whale_total)}</b>{delta}")
        if b_10k is not None:
            onchain_lines.append(f"  🐋+10k: {b_10k:,.0f}")
        if b_1k is not None:
            onchain_lines.append(f"  🐋1k-10k: {b_1k:,.0f}")
        if b_100 is not None:
            onchain_lines.append(f"  🦈100-1k: {b_100:,.0f}")

    deriv_lines = []
    if oi_data:
        oi_parts = []
        if oi_data.get("oi_btc") is not None:
            oi_parts.append(f"{oi_data['oi_btc']:,.0f} BTC")
        if oi_data.get("oi_usd") is not None:
            oi_parts.append(format_money(oi_data["oi_usd"]))
        oi_main = " | ".join(oi_parts) if oi_parts else "—"
        oi_chg_txt = format_chg(oi_data.get("oi_chg")) if oi_data.get("oi_chg") is not None else "—"
        deriv_lines.append(f"• OI: <b>{oi_main}</b> ({oi_chg_txt})")
    if fund_data:
        cd = format_countdown(fund_data["next_time"])
        suffix = f" ⏳ {cd}" if cd else ""
        nxt_txt = ""
        if fund_data["next_funding"] is not None and abs(fund_data["next_funding"] - fund_data["funding"]) >= 0.0005:
            nxt_txt = f" | تقديري: {fund_data['next_funding']:+.4f}%"
        deriv_lines.append(f"• Funding: <b>{fund_data['funding']:+.4f}%</b>{nxt_txt}{suffix}")
    if rvol_data:
        deriv_lines.append(
            f"• RVOL (15د): <b>{rvol_data['rvol']:.2f}x</b> | "
            f"التغير: {format_chg(rvol_data['change'])} | "
            f"الحجم: {format_money(rvol_data['vol_usd'])}"
        )

    header = ""
    if triggers:
        labels = [TRIGGER_LABELS.get(t, t) for t in triggers]
        header = f"🚨 <b>تنبيه:</b> {' • '.join(labels)}\n"

    channel_line = f"<b>{CHANNEL_NAME}</b>\n" if CHANNEL_NAME else ""

    msg = (
        f"{channel_line}"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{header}"
        f"⛓️ <b>{BOT_NAME}</b>\n"
        f"🪙 <b>BTC/USD:</b> <code>${price_usd:,.0f}</code>\n"
        f"🕒 <b>الوقت:</b> {now_str}\n"
    )

    if onchain_lines:
        msg += "\n📊 <b>On-Chain</b>\n" + "\n".join(onchain_lines) + "\n"
    if deriv_lines:
        msg += "\n📈 <b>Derivatives</b>\n" + "\n".join(deriv_lines) + "\n"
    if combined:
        msg += "\n🧭 <b>القراءة المركبة:</b>\n" + combined

    # 7) الإرسال
    if should_send:
        if send_telegram(msg):
            print(f"🎉 تم إرسال التقرير. Triggers: {triggers}")
            cache["last_report"] = now
        else:
            print("⚠️ فشل الإرسال")
    else:
        print("ℹ️ لا توجد تغييرات جوهرية — سيُرسل دورياً كل 4 ساعات.")

    # 8) تحديث الكاش
    cache["last_run"] = now
    if net_btc is not None:
        cache["net_btc"] = net_btc
    if reserve_btc is not None:
        cache["reserve_btc"] = reserve_btc
    if whale_total is not None:
        cache["whale_total"] = whale_total
    if price_usd > 0:
        cache["price"] = price_usd
    if oi_data and oi_data.get("oi_usd") is not None:
        cache["oi_usd"] = oi_data["oi_usd"]
    if fund_data:
        cache["funding"] = fund_data["funding"]
    if rvol_data:
        cache["rvol_15m"] = rvol_data["rvol"]

    for t in triggers:
        mark_alert(t.lower(), cache, now)

    save_cache(cache)


def main():
    mode_label = "دورة واحدة" if RUN_ONCE else f"مستمر (كل {LOOP_INTERVAL_SEC}ث)"
    print(f"⛓️ بدء بوت {BOT_NAME} v8.3 — الوضع: {mode_label}")

    if RUN_ONCE:
        run_once()
        return

    while True:
        try:
            run_once()
        except Exception as e:
            print(f"❌ خطأ غير متوقع في الدورة: {e}")
        time.sleep(max(10, LOOP_INTERVAL_SEC))


if __name__ == "__main__":
    main()
