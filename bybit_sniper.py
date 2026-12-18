import os
import time
import json
import requests
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlencode, quote

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]
CACHE_FILE = "bybit_sniper_cache.json"

# ===== إعدادات المصادر =====
WORKER_BASE = os.getenv("BYBIT_WORKER_URL", "").strip().rstrip("/")
PROXY_URL = os.getenv("PROXY_URL", "").strip()

DIRECT_BASES = [
    "https://api.bytick.com",
    "https://api.bybit.com",
    "https://api.bybit.nl",
    "https://api.bybit.ae",
]

# وسائط عامة احتياطية (تُستخدم فقط إذا فشل Worker والنطاقات المباشرة)
PUBLIC_PROXY_TEMPLATES = [
    "https://api.allorigins.win/raw?url={encoded}",
    "https://api.codetabs.com/v1/proxy?quest={encoded}",
]

# ===== شروط التأكيد النهائي (15 دقيقة) =====
MIN_TURNOVER_24H = 5_000_000
MIN_VOL_15M = 100_000
MIN_CHANGE_15M = 2.5
MIN_RVOL = 1.2

# ===== شروط الإنذار المبكر (5 دقائق) =====
EARLY_VOL_5M = 30_000
EARLY_CHANGE_5M = 1.0
EARLY_RVOL_5M = 1.5

STABLE_COINS = {
    "USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDE", "USDP", "USDD", "EUR",
    "USD1", "BFUSD", "RWUSD", "PYUSD", "AEUR", "XUSD", "USDJ", "VAI", "FRAX", "RLUSD"
}

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
})
if PROXY_URL:
    session.proxies.update({"http": PROXY_URL, "https": PROXY_URL})

LAST_ERRORS = []
ACTIVE_SOURCE = None


def _build_sources():
    sources = []
    if WORKER_BASE:
        sources.append(("worker", WORKER_BASE))
    for b in DIRECT_BASES:
        sources.append(("direct", b))
    for p in PUBLIC_PROXY_TEMPLATES:
        sources.append(("proxy", p))
    if ACTIVE_SOURCE in sources:
        sources.remove(ACTIVE_SOURCE)
        sources.insert(0, ACTIVE_SOURCE)
    return sources


def _request_source(src, path, params, timeout):
    kind, value = src
    if kind in ("direct", "worker"):
        url = f"{value}{path}"
        res = session.get(url, params=params, timeout=timeout)
    else:
        full = f"https://api.bybit.com{path}"
        if params:
            full += "?" + urlencode(params)
        url = value.format(encoded=quote(full, safe=""))
        res = session.get(url, timeout=timeout)

    if res.status_code != 200:
        raise RuntimeError(f"HTTP {res.status_code}")

    try:
        data = res.json()
    except Exception:
        raise RuntimeError("non-JSON response")

    if not isinstance(data, dict):
        raise RuntimeError("unexpected JSON type")

    ret = data.get("retCode")
    if ret != 0:
        raise RuntimeError(f"retCode={ret} {str(data.get('retMsg', ''))[:80]}")

    return data


def safe_get(path, params=None, timeout=10, verbose=False):
    global ACTIVE_SOURCE
    errors = []
    for src in _build_sources():
        try:
            t = timeout
            if src[0] in ("proxy", "worker"):
                t = max(timeout, 15)
            data = _request_source(src, path, params, t)
            ACTIVE_SOURCE = src
            return data
        except Exception as e:
            label = src[1].split("?")[0] if src[0] == "proxy" else src[1]
            errors.append(f"{label}: {type(e).__name__}: {str(e)[:90]}")

    LAST_ERRORS[:] = errors
    if verbose:
        print("⚠️ تفاصيل فشل الاتصال بـ Bybit:")
        for e in errors:
            print("   -", e)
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


def get_oi_info(symbol):
    result = {"oi": "غير متوفر", "funding": "غير متوفر"}
    try:
        oi_res = safe_get("/v5/market/open-interest", {
            "category": "linear", "symbol": symbol,
            "intervalTime": "5min", "limit": 2
        })
        if oi_res and oi_res.get("result", {}).get("list"):
            data = oi_res["result"]["list"]
            if len(data) >= 2:
                new_oi = float(data[0]["openInterest"])
                old_oi = float(data[1]["openInterest"])
                if old_oi > 0:
                    chg = ((new_oi - old_oi) / old_oi) * 100
                    result["oi"] = f"{new_oi:,.0f} ({chg:+.2f}%)"
    except:
        pass

    try:
        fr_res = safe_get("/v5/market/funding/history", {
            "category": "linear", "symbol": symbol, "limit": 1
        })
        if fr_res and fr_res.get("result", {}).get("list"):
            fr = float(fr_res["result"]["list"][0]["fundingRate"]) * 100
            result["funding"] = f"{fr:+.4f}%"
    except:
        pass

    return result


def scan_symbol(symbol, turnover_24h, cache, now):
    alerts = []
    try:
        k5_res = safe_get("/v5/market/kline", {
            "category": "linear", "symbol": symbol, "interval": "5", "limit": 20
        })
        k15_res = safe_get("/v5/market/kline", {
            "category": "linear", "symbol": symbol, "interval": "15", "limit": 20
        })

        if not (k5_res and k15_res):
            return alerts

        k5_list = k5_res.get("result", {}).get("list", [])
        k15_list = k15_res.get("result", {}).get("list", [])

        if len(k5_list) < 2 or len(k15_list) < 2:
            return alerts

        # ===== المستوى 1: 5 دقائق =====
        c5 = k5_list[1]
        o5 = float(c5[1])
        cl5 = float(c5[4])
        v5 = float(c5[6])
        chg5 = ((cl5 - o5) / o5) * 100 if o5 > 0 else 0

        prev5 = k5_list[2:]
        avg_v5 = sum(float(x[6]) for x in prev5) / len(prev5) if prev5 else 0
        rvol5 = v5 / avg_v5 if avg_v5 > 0 else 0

        if v5 >= EARLY_VOL_5M and abs(chg5) >= EARLY_CHANGE_5M and rvol5 >= EARLY_RVOL_5M:
            fp_key = f"5m_{symbol}_{c5[0]}"
            if fp_key not in cache:
                alert_type = "BUY" if chg5 > 0 else "SELL"
                alerts.append({
                    "level": "5m", "sym": symbol, "type": alert_type,
                    "price": cl5, "vol": v5, "change": chg5,
                    "rvol": rvol5, "trd": int(c5[5]), "fp": fp_key
                })

        # ===== المستوى 2: 15 دقيقة =====
        c15 = k15_list[1]
        o15 = float(c15[1])
        cl15 = float(c15[4])
        v15 = float(c15[6])
        chg15 = ((cl15 - o15) / o15) * 100 if o15 > 0 else 0

        prev15 = k15_list[2:]
        avg_v15 = sum(float(x[6]) for x in prev15) / len(prev15) if prev15 else 0
        rvol15 = v15 / avg_v15 if avg_v15 > 0 else 0

        if v15 >= MIN_VOL_15M and abs(chg15) >= MIN_CHANGE_15M and rvol15 >= MIN_RVOL and turnover_24h >= MIN_TURNOVER_24H:
            fp_key = f"15m_{symbol}_{c15[0]}"
            if fp_key not in cache:
                alert_type = "BUY" if chg15 > 0 else "SELL"
                alerts.append({
                    "level": "15m", "sym": symbol, "type": alert_type,
                    "price": cl15, "vol": v15, "change": chg15,
                    "rvol": rvol15, "trd": int(c15[5]),
                    "turnover_24h": turnover_24h, "fp": fp_key
                })

    except:
        pass
    return alerts


def main():
    print("🎯 بدء صائد Bybit (مستويان: 5m + 15m)...")
    if WORKER_BASE:
        print(f"🔗 استخدام Worker: {WORKER_BASE}")
    elif PROXY_URL:
        print("🔗 استخدام بروكسي خارجي.")
    else:
        print("ℹ️ لا يوجد Worker/بروكسي — سيتم محاولة النطاقات المباشرة ثم الوسائط العامة.")

    cache = load_cache()
    now = time.time()

    tickers_res = safe_get("/v5/market/tickers", {"category": "linear"}, verbose=True)
    if not tickers_res or not tickers_res.get("result", {}).get("list"):
        print("❌ فشل جلب قائمة الرموز من جميع المصادر.")
        print("💡 الحل: انشر Cloudflare Worker وأضف رابطه في Secret باسم BYBIT_WORKER_URL، أو أضف PROXY_URL.")
        return

    tickers = tickers_res["result"]["list"]

    valid = []
    for t in tickers:
        sym = t.get("symbol", "")
        if not sym.endswith("USDT"):
            continue
        base = sym.replace("USDT", "")
        if base in STABLE_COINS:
            continue
        turnover = float(t.get("turnover24h", 0) or 0)
        if turnover < MIN_TURNOVER_24H:
            continue
        valid.append({"symbol": sym, "turnover": turnover})

    valid.sort(key=lambda x: x["turnover"], reverse=True)
    print(f"🔍 جاري فحص {len(valid)} عملة على Bybit...")

    max_workers = 8
    if ACTIVE_SOURCE and ACTIVE_SOURCE[0] == "proxy":
        max_workers = 4
        print("ℹ️ استخدام وسيط عام — تم تقليل الخيوط إلى 4 لتجنب الحظر المؤقت.")

    all_alerts = []
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {ex.submit(scan_symbol, v["symbol"], v["turnover"], cache, now): v["symbol"] for v in valid}
        for fut in as_completed(futures):
            res = fut.result()
            if res:
                all_alerts.extend(res)

    level_order = {"5m": 0, "15m": 1}
    all_alerts.sort(key=lambda x: level_order.get(x["level"], 2))

    alerts_sent = 0
    for r in all_alerts:
        if r["fp"] in cache:
            continue

        if r["level"] == "5m":
            icon = "⚠️"
            title = f"تحذير مبكر ({r['type']})"
            msg = (
                f"{icon} <b>{title} • {r['sym']}</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"⚡ <b>Bybit Perp — فريم 5د</b>\n"
                f"💵 <b>السعر:</b> <code>{r['price']}</code>\n"
                f"📊 <b>التغير:</b> <b>{r['change']:+.2f}%</b>\n"
                f"🔥 <b>RVOL:</b> {r['rvol']:.2f}x\n"
                f"💰 <b>السيولة:</b> {format_money(r['vol'])}\n"
                f"🔢 <b>الصفقات:</b> {r['trd']:,}\n"
                f"💡 <i>انتظر تأكيد 15 دقيقة</i>"
            )
        else:
            icon = "🚀" if r["type"] == "BUY" else "🩸"
            title = "انفجار صعود (Pump)" if r["type"] == "BUY" else "انهيار هبوط (Dump)"
            deriv = get_oi_info(r["sym"])
            msg = (
                f"{icon} <b>{title} • {r['sym']}</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"⚡ <b>Bybit Perp — فريم 15د</b>\n"
                f"💵 <b>السعر:</b> <code>{r['price']}</code>\n"
                f"📊 <b>التغير:</b> <b>{r['change']:+.2f}%</b>\n"
                f"🔥 <b>RVOL:</b> {r['rvol']:.2f}x\n"
                f"💰 <b>السيولة (15د):</b> {format_money(r['vol'])}\n"
                f"📈 <b>سيولة 24س:</b> {format_money(r['turnover_24h'])}\n"
                f"🔢 <b>الصفقات:</b> {r['trd']:,}\n"
                f"🏦 <b>OI:</b> {deriv['oi']}\n"
                f"💸 <b>Funding:</b> {deriv['funding']}"
            )

        send_telegram(msg)
        cache[r["fp"]] = now
        alerts_sent += 1
        time.sleep(2)

    save_cache(cache)

    if alerts_sent == 0:
        print("ℹ️ لا توجد عملات تطابق الشروط الحالية.")
        if os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch":
            send_telegram("✅ <b>صائد Bybit يعمل!</b>\nتم الفحص، ولا توجد فرص حالياً.")

    print(f"✅ انتهى التشغيل. تم إرسال {alerts_sent} إشارات.")


if __name__ == "__main__":
    main()
