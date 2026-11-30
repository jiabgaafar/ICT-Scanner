import os
import json
import time
from datetime import datetime
import requests

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 CryptoNewsBot/1.0"})

TG_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"
NEWS_API = "https://cryptocurrency.cv/api/news"
CACHE_FILE = "news_cache.json"

def load_cache():
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r") as f: return json.load(f)
        except: return {}
    return {}

def save_cache(cache):
    with open(CACHE_FILE, "w") as f: json.dump(cache, f)

def send_telegram(message):
    if not BOT_TOKEN or not CHAT_IDS: return False
    url = f"{TG_BASE}/sendMessage"
    for chat_id in CHAT_IDS:
        try:
            res = session.post(url, json={"chat_id": chat_id, "text": message, "parse_mode": "HTML", "disable_web_page_preview": False}, timeout=15)
            if res.status_code == 429:
                retry = res.json().get("parameters", {}).get("retry_after", 5)
                time.sleep(retry)
                session.post(url, json={"chat_id": chat_id, "text": message, "parse_mode": "HTML"}, timeout=15)
        except Exception as e:
            print(f"خطأ في الإرسال: {e}")
        time.sleep(1.5)

def main():
    print("📰 بدء بوت أخبار الكريبتو...")
    try:
        res = session.get(NEWS_API, timeout=15)
        if res.status_code != 200:
            print(f"❌ فشل جلب الأخبار. كود الحالة: {res.status_code}")
            return
        
        news_data = res.json()
        if not isinstance(news_data, list):
            print("❌ صيغة البيانات غير متوقعة.")
            return

        cache = load_cache()
        new_articles_sent = 0

        # نأخذ آخر 5 أخبار فقط لعدم الإغراق
        for article in news_data[:5]:
            title = article.get("title", "")
            url = article.get("url", "")
            source = article.get("source", "Unknown")
            
            if not url or not title:
                continue

            if url not in cache:
                msg = (
                    f"📰 <b>آخر أخبار الكريبتو</b>\n\n"
                    f"<b>{title}</b>\n\n"
                    f"📌 المصدر: {source}\n"
                    f"🔗 <a href='{url}'>اقرأ الخبر كاملاً</a>"
                )
                send_telegram(msg)
                cache[url] = datetime.utcnow().isoformat()
                new_articles_sent += 1
                time.sleep(2)

        if new_articles_sent > 0:
            save_cache(cache)
            print(f"✅ تم إرسال {new_articles_sent} أخبار جديدة.")
        else:
            print("ℹ️ لا توجد أخبار جديدة حالياً.")

    except Exception as e:
        print(f"❌ خطأ عام: {e}")

if __name__ == "__main__":
    main()
