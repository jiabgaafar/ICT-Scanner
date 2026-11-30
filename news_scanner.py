import os
import json
import time
from datetime import datetime, timezone
import requests

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 CryptoNewsBot/1.0"})

TG_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"
NEWS_API = "https://cryptocurrency.cv/api/news"
CACHE_FILE = "news_cache.json"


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
    # الاحتفاظ بآخر 200 خبر فقط حتى لا يكبر حجم الملف بمرور الوقت
    if len(cache) > 200:
        items = list(cache.items())[-200:]
        cache = dict(items)
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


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
                retry = res_json.get("parameters", {}).get("retry_after", 5)
                time.sleep(retry)
                res2 = session.post(url, json=payload, timeout=15)
                if res2.ok and res2.json().get("ok"):
                    ok_any = True
        except Exception as e:
            print(f"❌ خطأ في الإرسال إلى {chat_id}: {e}")
        time.sleep(1.5)

    return ok_any


def main():
    print("📰 بدء بوت أخبار الكريبتو...")
    cache = load_cache()

    try:
        res = session.get(NEWS_API, timeout=15)
        if res.status_code != 200:
            print(f"❌ فشل جلب الأخبار. كود الحالة: {res.status_code}")
            save_cache(cache)
            return

        raw_json = res.json()
        if isinstance(raw_json, list):
            news_data = raw_json
        elif isinstance(raw_json, dict):
            news_data = raw_json.get("data") or raw_json.get("articles") or raw_json.get("news") or []
        else:
            news_data = []

        if not isinstance(news_data, list):
            print("❌ صيغة البيانات غير متوقعة.")
            save_cache(cache)
            return

        new_articles_sent = 0

        for article in news_data[:5]:
            if not isinstance(article, dict):
                continue

            title = str(article.get("title", "")).strip()
            url = str(article.get("url") or article.get("link") or "").strip()
            source = str(article.get("source") or article.get("domain") or "Crypto News").strip()

            if not url or not title:
                continue

            if url not in cache:
                msg = (
                    f"📰 <b>آخر أخبار الكريبتو</b>\n\n"
                    f"<b>{title}</b>\n\n"
                    f"📌 المصدر: <b>{source}</b>\n"
                    f"🔗 <a href='{url}'>اقرأ الخبر كاملاً</a>"
                )
                if send_telegram(msg):
                    cache[url] = datetime.now(timezone.utc).isoformat()
                    new_articles_sent += 1
                time.sleep(2)

        # حفظ الملف دائماً لضمان وجود news_cache.json في خطوة Commit
        save_cache(cache)

        if new_articles_sent > 0:
            print(f"✅ تم إرسال {new_articles_sent} أخبار جديدة.")
        else:
            print("ℹ️ لا توجد أخبار جديدة حالياً.")

    except Exception as e:
        print(f"❌ خطأ عام: {e}")
        save_cache(cache)


if __name__ == "__main__":
    main()
