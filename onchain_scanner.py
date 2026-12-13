import os
import time
import requests
from datetime import datetime
from kotecharts import KoteCharts

# 🔴 قراءة الإعدادات
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RAW_CHAT_IDS = os.getenv("CHAT_ID", "").strip()
CHAT_IDS = [cid.strip() for cid in RAW_CHAT_IDS.split(",") if cid.strip()]
KOTE_API_KEY = os.getenv("KOTE_API_KEY", "").strip()

BOT_NAME = "أون تشين"

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 OnChainScanner/6.0"})

def send_telegram(message):
    if not BOT_TOKEN or not CHAT_IDS: return False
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
        except Exception as e:
            print(f"❌ فشل الإرسال: {e}")
        time.sleep(1.5)
    return success

def format_money(amount):
    if abs(amount) >= 1_000_000_000: return f"{amount/1_000_000_000:.2f} مليار دولار"
    if abs(amount) >= 1_000_000: return f"{amount/1_000_000:.2f} مليون دولار"
    if abs(amount) >= 1_000: return f"{amount/1_000:.1f} ألف دولار"
    return f"{amount:.2f} دولار"

def get_latest(kc, chart_id):
    try:
        data = kc.latest(chart_id)
        if isinstance(data, dict):
            return data
        return {}
    except Exception as e:
        print(f"⚠️ فشل جلب {chart_id}: {e}")
        return {}

def main():
    print(f"⛓️ بدء بوت {BOT_NAME}...")
    if not KOTE_API_KEY:
        print("❌ مفتاح KOTE_API_KEY غير موجود.")
        return

    try:
        kc = KoteCharts(api_key=KOTE_API_KEY)
        
        netflow_data = get_latest(kc, "exchange-netflow")
        reserve_data = get_latest(kc, "exchange-reserve")
        whale_score_data = get_latest(kc, "whale-accumulation-score")
        
        # 🔴 طباعة البيانات الخام لمؤشر الحيتان لكي نرى المفاتيح
        print(f"🔍 بيانات الحيتان الخام: {whale_score_data}")
        
        net_btc = float(netflow_data.get('exNetBtc', 0))
        price_usd = float(netflow_data.get('usd', 0))
        net_usd = net_btc * price_usd
        
        reserve_btc = float(reserve_data.get('reserve', reserve_data.get('exReserveBtc', 0)))
        
        # 🔴 محاولة ذكية لاستخراج النقاط من أي مفتاح موجود
        whale_score = 0.0
        if whale_score_data:
            for key, val in whale_score_data.items():
                if isinstance(val, (int, float)) and "score" not in key and "usd" not in key and "price" not in key:
                    # غالباً القيمة الرقمية هي النقاط
                    whale_score = float(val)
                    print(f"✅ تم العثور على النقاط في المفتاح: {key} = {whale_score}")
                    break
        
        # منطق الحالة
        if net_btc < 0:
            flow_status, flow_icon = "تجميع (سحب من المنصات)", "🟢"
        elif net_btc > 0:
            flow_status, flow_icon = "توزيع (إيداع في المنصات)", "🔴"
        else:
            flow_status, flow_icon = "محايد", "⚪"
        
        if whale_score >= 70:
            whale_status, whale_icon = "تجميع قوي جداً", "🐋🟢"
        elif whale_score >= 50:
            whale_status, whale_icon = "تجميع متوسط", "🐋🟡"
        elif whale_score > 0:
            whale_status, whale_icon = "توزيع / حياد", "🐋🔴"
        else:
            whale_status, whale_icon = "بيانات غير متوفرة", "🐋⚪"
        
        now = datetime.utcnow().strftime("%Y-%m-%d %H:%M بتوقيت جرينتش")
        
        msg = (
            f"🤖 <b>بوت {BOT_NAME}</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"🪙 <b>العملة:</b> البيتكوين (BTC)\n"
            f"💵 <b>السعر الحالي:</b> {format_money(price_usd)}\n"
            f"🕒 <b>الوقت:</b> {now}\n\n"
            f"📊 <b>المؤشر الأول: تدفق المنصات</b>\n"
            f" • الحالة: {flow_icon} <b>{flow_status}</b>\n"
            f" • صافي التدفق: <b>{net_btc:,.2f} بيتكوين</b>\n"
            f" • القيمة: <b>{format_money(net_usd)}</b>\n\n"
            f"🏦 <b>المؤشر الثاني: احتياطي المنصات</b>\n"
            f" • الكمية المحتجزة: <b>{reserve_btc:,.2f} بيتكوين</b>\n"
            f" • القيمة: <b>{format_money(reserve_btc * price_usd)}</b>\n\n"
            f"🐋 <b>المؤشر الثالث: تجميع الحيتان</b>\n"
            f" • الحالة: {whale_icon} <b>{whale_status}</b>\n"
            f" • درجة التجميع: <b>{whale_score:.1f} من 100</b>\n\n"
            f"<i>ملاحظة: التدفق السلبي والاحتياطي المنخفض يشيران إلى تجميع قوي من قبل الحيتان.</i>"
        )
        
        if send_telegram(msg):
            print("🎉 تم إرسال التقرير العربي بنجاح.")
            
    except Exception as e:
        print(f"❌ خطأ عام: {e}")

if __name__ == "__main__":
    main()
