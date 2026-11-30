import os
import json
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html import unescape
import re
import requests

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CryptoNewsBot/2.0"
})

TG_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"
CACHE_FILE = "news_cache.json"

RSS_SOURCES = [
    ("Cointelegraph", "https://cointelegraph.com/rss"),
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("Bitcoin.com", "https://news.bitcoin.com/feed/"),
]
PRIMARY_API = "https://cryptocurrency.cv/api/news"


def load_cache() -> dict:
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


def save_cache(cache: dict) -> None:
    if len(cache) > 250:
        cache = dict(list(cache.items())[-250:])
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def clean_text(text: str) -> str:
    text = unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def escape_html(text: str) -> str:
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def send_telegram(message: str) -> bool:
    if not BOT_TOKEN or not CHAT_IDS:
        print("⚠️ تحذير: BOT_TOKEN أو CHAT_ID غير مضبوط.")
        return False

    url = f"{TG_BASE}/sendMessage"
    ok_any = False

    for chat_id in CHAT_IDS:
        try:
            payload = {
                "chat_id": chat_id,
                "text": message,
                "parse_mode": "HTML",
                "disable_web_page_preview": False,
            }
            res = session.post(url, json=payload, timeout=15)
            res_json = res.json()

            if res_json.get("ok"):
                print(f"✅ تم الإرسال بنجاح إلى: {chat_id}")
                ok_any = True
            else:
                print(f"❌ فشل الإرسال إلى {chat_id}: {res_json.get('description')}")

            if res.status_code == 429:
                retry = int(res_json.get("parameters", {}).get("retry_after", 5) or 5)
                time.sleep(retry)
                res2 = session.post(url, json=payload, timeout=15)
                if res2.ok and res2.json().get("ok"):
                    ok_any = True
        except Exception as e:
            print(f"❌ خطأ في الإرسال إلى {chat_id}: {e}")
        time.sleep(1.5)

    return ok_any


def fetch_from_primary_api() -> list[dict]:
    res = session.get(PRIMARY_API, timeout=(8, 25))
    res.raise_for_status()
    raw = res.json()

    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict):
        items = raw.get("data") or raw.get("articles") or raw.get("news") or []
    else:
        items = []

    articles = []
    for a in items:
        if not isinstance(a, dict):
            continue
        title = clean_text(str(a.get("title", "")))
        link = str(a.get("url") or a.get("link") or "").strip()
        source = clean_text(str(a.get("source") or a.get("domain") or "Crypto News"))
        if title and link:
            articles.append({"title": title, "url": link, "source": source})
    return articles


def fetch_from_rss_sources() -> list[dict]:
    articles = []
    for src_name, rss_url in RSS_SOURCES:
        try:
            res = session.get(rss_url, timeout=(6, 12))
            if res.status_code != 200 or not res.text:
                continue
            root = ET.fromstring(res.content)
            for item in root.findall(".//item")[:8]:
                title = clean_text(item.findtext("title", default=""))
                link = (item.findtext("link", default="") or "").strip()
                if title and link:
                    articles.append({"title": title, "url": link, "source": src_name})
            if articles:
                break
        except Exception as e:
            print(f"⚠️ تعذر جلب المصدر {src_name}: {e}")
            continue
    return articles


def main():
    print("📰 بدء بوت أخبار الكريبتو...")
    cache = load_cache()
    articles = []

    try:
        articles = fetch_from_primary_api()
    except Exception as e:
        print(f"⚠️ المصدر الأساسي بطيء أو غير متاح ({e})، جارٍ التبديل للمصادر البديلة...")
        articles = fetch_from_rss_sources()

    if not articles:
        print("❌ لم تتوفر أخبار من أي مصدر حالياً.")
        save_cache(cache)
        return

    new_sent = 0
    for art in articles[:5]:
        url = art["url"]
        if url in cache:
            continue

        title_safe = escape_html(art["title"])
        source_safe = escape_html(art["source"])
        url_safe = escape_html(url)

        msg = (
            f"📰 <b>آخر أخبار الكريبتو</b>\n\n"
            f"<b>{title_safe}</b>\n\n"
            f"📌 المصدر: <b>{source_safe}</b>\n"
            f"🔗 <a href='{url_safe}'>اقرأ الخبر كاملاً</a>"
        )
        if send_telegram(msg):
            cache[url] = datetime.now(timezone.utc).isoformat()
            new_sent += 1
        time.sleep(2)

    save_cache(cache)
    if new_sent > 0:
        print(f"✅ تم إرسال {new_sent} أخبار جديدة.")
    else:
        print("ℹ️ لا توجد أخبار جديدة حالياً.")


if __name__ == "__main__":
    main()
