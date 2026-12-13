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
session.headers.update({"User-Agent": "Mozilla/5.0 OnChainScanner/7.0"})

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
        if isinstance(data, dict): return data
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
        whale_data = get_latest(kc, "whale-accumulation-score") # يحتوي على أرصدة المحافظ
        
        # استخراج القيم
        net_btc = float(netflow_data.get('exNetBtc', 0))
        price_usd = float(netflow_data.get('usd', 0))
        net_usd = net_btc * price_usd
        
        reserve_btc = float(reserve_data.get('reserve', reserve_data.get('exReserveBtc', 0)))
        
        # 🔴 استخراج أرصدة الحيتان الفعلية
        btc_10k_plus = float(whale_data.get('btc10kPlus', 0))     # حيتان عملاقة
        btc_1k_to_10k = float(whale_data.get('btc1kTo10k', 0))    # حيتان كبيرة
        btc_100_to_1k = float(whale_data.get('btc100To1k', 0))    # أسماك القرش
        
        # حساب إجمالي الأموال الذكية
        smart_money_btc = btc_10k_plus + btc_1k_to_10k + btc_100_to_1k
        smart_money_usd = smart_money_btc * price_usd
        
        # منطق التدفق
        if net_btc < 0:
            flow_status, flow_icon = "تجميع (سحب من المنصات)", "🟢"
        elif net_btc > 0:
            flow_status, flow_icon = "توزيع (إيداع في المنصات)", "🔴"
        else:
            flow_status, flow_icon = "محايد", "⚪"
        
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
            f"🐋 <b>المؤشر الثالث: أرصدة الأموال الذكية</b>\n"
            f" • 🐋 <b>حيتان عملاقة (+10k):</b> {btc_10k_plus:,.0f} BTC\n"
            f" • 🐋 <b>حيتان كبيرة (1k-10k):</b> {btc_1k_to_10k:,.0f} BTC\n"
            f" • 🦈 <b>أسماك قرش (100-1k):</b> {btc_100_to_1k:,.0f} BTC\n"
            f" 💰 <b>الإجمالي:</b> {smart_money_btc:,.0f} BTC ({format_money(smart_money_usd)})\n\n"
            f"<i>تراكم الأرصدة في محافظ الحيتان يدل على تجميع قوي وثقة في المستقبل.</i>"
        )
        
        if send_telegram(msg):
            print("🎉 تم إرسال التقرير العربي بنجاح.")
            
    except Exception as e:
        print(f"❌ خطأ عام: {e}")

if __name__ == "__main__":
    main()
