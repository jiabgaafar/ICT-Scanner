import os
import time
import requests
from datetime import datetime
from kotecharts import KoteCharts

# 🔴 قراءة الإعدادات من GitHub Secrets
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]

# 🔴 مفتاح KoteCharts
KOTE_API_KEY = os.getenv("KOTE_API_KEY", "").strip()

# 🔴 اسم البوت
BOT_NAME = "On Chain"

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 OnChainScanner/1.1"})

def send_telegram(message):
    if not BOT_TOKEN or not CHAT_IDS: 
        print("⚠️ تنبيه: BOT_TOKEN أو CHAT_ID غير موجود.")
        return False
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    success = False
    for chat_id in CHAT_IDS:
        try:
            payload = {"chat_id": chat_id, "text": message, "parse_mode": "HTML", "disable_web_page_preview": True}
            res = session.post(url, json=payload, timeout=15)
            if res.status_code == 429:
                time.sleep(res.json().get("parameters", {}).get("retry_after", 5))
                session.post(url, json=payload, timeout=15)
            success = True
            print(f"✅ تم الإرسال إلى: {chat_id}")
        except Exception as e:
            print(f"❌ فشل الإرسال إلى {chat_id}: {e}")
        time.sleep(1.5)
    return success

def format_money(amount):
    if abs(amount) >= 1_000_000_000: return f"${amount/1_000_000_000:.2f}B"
    if abs(amount) >= 1_000_000: return f"${amount/1_000_000:.2f}M"
    if abs(amount) >= 1_000: return f"${amount/1_000:.1f}K"
    return f"${amount:.0f}"

def main():
    print(f"⛓️ بدء {BOT_NAME}...")
    
    if not KOTE_API_KEY:
        print("❌ خطأ: مفتاح KOTE_API_KEY غير موجود.")
        return

    try:
        kc = KoteCharts(api_key=KOTE_API_KEY)
        
        print("🔄 جاري جلب بيانات Exchange Netflow للبيتكوين...")
        netflow_data = kc.latest("exchange-netflow")
        
        # 🔴 استخراج القيمة بأمان (تجاهل الأخطاء إن كانت البيانات قاموس)
        netflow_value = 0.0
        try:
            if isinstance(netflow_data, dict):
                netflow_value = float(netflow_data.get('value', netflow_data.get('netflow', 0)))
            elif isinstance(netflow_data, list) and len(netflow_data) > 0:
                item = netflow_data[0]
                if isinstance(item, dict):
                    netflow_value = float(item.get('value', item.get('netflow', 0)))
                else:
                    netflow_value = float(item)
            elif hasattr(netflow_data, 'value'):
                netflow_value = float(netflow_data.value)
            else:
                netflow_value = float(netflow_data)
        except Exception as e:
            print(f"⚠️ تحذير: لم يتم استخراج الرقم بشكل مباشر، سيتم تعيينه صفر. ({e})")
            netflow_value = 0.0
        
        # تحديد الحالة
        status = "تجميع (Accumulation)" if netflow_value < 0 else "توزيع (Distribution)"
        icon = "🟢" if netflow_value < 0 else "🔴"
        
        now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
        
        # 🔴 بناء الرسالة
        msg = (
            f"🤖 <b>{BOT_NAME}</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"🪙 <b>العملة:</b> BTC (البيتكوين)\n"
            f"🕒 <b>الوقت:</b> {now}\n\n"
            f"{icon} <b>الحالة:</b> {status}\n"
            f"💵 <b>تدفق المنصات (Netflow):</b> {format_money(netflow_value)}\n\n"
            f"<i>التيار السلبي يعني خروج العملات من المنصات (تجميع). التيار الموجب يعني دخولها (بيع).</i>"
        )
        
        if send_telegram(msg):
            print("🎉 تم إرسال تقرير البلوكتشين بنجاح.")
            
    except Exception as e:
        print(f"❌ خطأ أثناء جلب البيانات: {e}")

if __name__ == "__main__":
    main()
