import hashlib
import json

def build_change_signature(cache: dict) -> str:
    alerts = cache.get("alerts", {})
    snapshot = {
        "net_btc": round(float(cache.get("net_btc", 0.0)), 1),
        "reserve_btc": round(float(cache.get("reserve_btc", 0.0)), 1),
        "whale_total": round(float(cache.get("whale_total", 0.0)), 1),
        "price": round(float(cache.get("price", 0.0)), 0),          # يتغير مع أي حركة سعر واضحة
        "oi": round(float(cache.get("oi", 0.0)), 0),
        "funding": round(float(cache.get("funding", 0.0)), 5),
        "alerts": sorted(list(alerts.keys())),
    }
    raw = json.dumps(snapshot, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

def has_any_change(cache: dict) -> tuple[bool, str]:
    new_sig = build_change_signature(cache)
    old_sig = cache.get("last_report_sig", "")
    if new_sig != old_sig:
        return True, new_sig
    return False, old_sig
