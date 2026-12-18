import os
import time
import json
import requests
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]
CACHE_FILE = "okx_sniper_cache.json"

OKX_BASE = "https://www.okx.com/api/v5"

# شروط التأكيد النهائي (15 دقيقة)
MIN_TURNOVER_24H = 5_000_000
MIN_VOL_15M = 100_000
MIN_CHANGE_15M = 2.5
MIN_RVOL = 1.2

# شروط الإنذار المبكر (5 دقائق)
EARLY_VOL_5M = 30_000
EARLY_CHANGE_5M = 1.0
EARLY_RVOL_5M = 1.5

STABLE_COINS = {
    "USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDE", "USDP", "USDD", "EUR",
    "USD1", "BFUSD", "RWUSD", "PYUSD", "AEUR", "XUSD", "USDJ", "VAI", "FRAX", "RLUSD"
}

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 OkxSniper/1.0"})


def safe_get(path, params=None, timeout=10):
    try:
        res = session.get(f"{OKX_BASE}{path}", params=params, timeout=timeout)
        if res.status_code == 200:
            data = res.json()
            if data.get("code") == "0":
                return data.get("data", [])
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


def get_oi_info(inst_id):
    """جلب OI و Funding من OKX"""
    result = {"oi": "غير متوفر", "funding": "غير متوفر"}
    try:
        oi_data = safe_get("/rubik/stat/contracts/open-interest-volume", {
            "ccy": inst_id.split("-")[0], "period": "5m"
        })
        if oi_data and len(oi_data) >= 2:
            new_oi = float(oi_data[0][1])
            old_oi = float(oi_data[1][1])
            if old_oi > 0:
                chg = ((new_oi - old_oi) / old_oi) * 100
                result["oi"] = f"{new_oi:,.0f} ({chg:+.2f}%)"
    except:
        pass

    try:
        fr_data = safe_get("/public/funding-rate", {"instId": inst_id})
        if fr_data and len(fr_data) > 0:
            fr = float(fr_data[0]["fundingRate"]) * 100
            result["funding"] = f"{fr:+.4f}%"
    except:
        pass

    return result


def scan_symbol(inst_id, turnover_24h, cache, now):
    alerts = []
    try:
        k5_data = safe_get("/market/candles", {"instId": inst_id, "bar": "5m", "limit": 20})
        k15_data = safe_get("/market/candles", {"instId": inst_id, "bar": "15m", "limit": 20})

        if not (k5_data and k15_data):
            return alerts

        # OKX يعيد الأحدث أولاً
        # [ts, open, high, low, close, vol, volCcy, volCcyQuote, confirm]
        k5_closed = [c for c in k5_data if c[8] == "1"]
        k15_closed = [c for c in k15_data if c[8] == "1"]

        if len(k5_closed) < 2 or len(k15_closed) < 2:
            return alerts

        # ===== المستوى 1: 5 دقائق =====
        c5 = k5_closed[0]
        o5 = float(c5[1])
        cl5 = float(c5[4])
        v5 = float(c5[7])  # volCcyQuote = بالدولار
        chg5 = ((cl5 - o5) / o5) * 100 if o5 > 0 else 0

        prev5 = k5_closed[1:]
        avg_v5 = sum(float(x[7]) for x in prev5) / len(prev5) if prev5 else 0
        rvol5 = v5 / avg_v5 if avg_v5 > 0 else 0

        if v5 >= EARLY_VOL_5M and abs(chg5) >= EARLY_CHANGE_5M and rvol5 >= EARLY_RVOL_5M:
            fp_key = f"5m_{inst_id}_{c5[0]}"
            if fp_key not in cache:
                alert_type = "BUY" if chg5 > 0 else "SELL"
                alerts.append({
                    "level": "5m", "sym": inst_id, "type": alert_type,
                    "price": cl5, "vol": v5, "change": chg5,
                    "rvol": rvol5, "fp": fp_key
                })

        # ===== المستوى 2: 15 دقيقة =====
        c15 = k15_closed[0]
        o15 = float(c15[1])
        cl15 = float(c15[4])
        v15 = float(c15[7])
        chg15 = ((cl15 - o15) / o15) * 100 if o15 > 0 else 0

        prev15 = k15_closed[1:]
        avg_v15 = sum(float(x[7]) for x in prev15) / len(prev15) if prev15 else 0
        rvol15 = v15 / avg_v15 if avg_v15 > 0 else 0

        if v15 >= MIN_VOL_15M and abs(chg15) >= MIN_CHANGE_15M and rvol15 >= MIN_RVOL and turnover_24h >= MIN_TURNOVER_24H:
            fp_key = f"15m_{inst_id}_{c15[0]}"
            if fp_key not in cache:
                alert_type = "BUY" if chg15 > 0 else "SELL"
                alerts.append({
                    "level": "15m", "sym": inst_id, "type": alert_type,
                    "price": cl15, "vol": v15, "change": chg15,
                    "rvol": rvol15, "turnover_24h": turnover_24h, "fp": fp_key
                })

    except:
        pass
    return alerts


def main():
    print("🎯 بدء صائد OKX (مستويان: 5m + 15m)...")
    cache = load_cache()
    now = time.time()

    tickers = safe_get("/market/tickers", {"instType": "SWAP"})
    if not tickers:
        print("❌ فشل جلب قائمة الرموز من OKX.")
        return

    valid = []
    for t in tickers:
        inst_id = t.get("instId", "")
        if not inst_id.endswith("-USDT-SWAP"):
            continue
        base = inst_id.split("-")[0]
        if base in STABLE_COINS:
            continue
        turnover = float(t.get("volCcy24h", 0) or 0) * float(t.get("last", 0) or 0)
        if turnover < MIN_TURNOVER_24H:
            continue
        valid.append({"inst_id": inst_id, "turnover": turnover})

    valid.sort(key=lambda x: x["turnover"], reverse=True)
    print(f"🔍 جاري فحص {len(valid)} عملة على OKX...")

    all_alerts = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        futures = {ex.submit(scan_symbol, v["inst_id"], v["turnover"], cache, now): v["inst_id"] for v in valid}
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

        clean_sym = r["sym"].replace("-USDT-SWAP", "USDT")

        if r["level"] == "5m":
            icon = "⚠️"
            title = f"تحذير مبكر ({r['type']})"
            msg = (
                f"{icon} <b>{title} • {clean_sym}</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"⚡ <b>OKX Perp — فريم 5د</b>\n"
                f"💵 <b>السعر:</b> <code>{r['price']}</code>\n"
                f"📊 <b>التغير:</b> <b>{r['change']:+.2f}%</b>\n"
                f"🔥 <b>RVOL:</b> {r['rvol']:.2f}x\n"
                f"💰 <b>السيولة:</b> {format_money(r['vol'])}\n"
                f"💡 <i>انتظر تأكيد 15 دقيقة</i>"
            )
        else:
            icon = "🚀" if r["type"] == "BUY" else "🩸"
            title = "انفجار صعود (Pump)" if r["type"] == "BUY" else "انهيار هبوط (Dump)"
            deriv = get_oi_info(r["sym"])
            msg = (
                f"{icon} <b>{title} • {clean_sym}</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"⚡ <b>OKX Perp — فريم 15د</b>\n"
                f"💵 <b>السعر:</b> <code>{r['price']}</code>\n"
                f"📊 <b>التغير:</b> <b>{r['change']:+.2f}%</b>\n"
                f"🔥 <b>RVOL:</b> {r['rvol']:.2f}x\n"
                f"💰 <b>السيولة (15د):</b> {format_money(r['vol'])}\n"
                f"📈 <b>سيولة 24س:</b> {format_money(r['turnover_24h'])}\n"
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
            send_telegram("✅ <b>صائد OKX يعمل!</b>\nتم الفحص، ولا توجد فرص حالياً.")

    print(f"✅ انتهى التشغيل. تم إرسال {alerts_sent} إشارات.")


if __name__ == "__main__":
    main()
