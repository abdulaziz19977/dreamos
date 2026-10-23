"""ShopNow BD (WooCommerce) sales report — read-only REST API keys."""
import datetime as dt
import httpx
from .. import db

BD = dt.timezone(dt.timedelta(hours=6))


def _orders(ws_id, after, before):
    base = db.get_setting_ws(ws_id, "woo_url").rstrip("/")
    auth = (db.get_setting_ws(ws_id, "woo_key"), db.get_setting_ws(ws_id, "woo_secret"))
    out, page = [], 1
    while page <= 10:
        r = httpx.get(f"{base}/wp-json/wc/v3/orders", auth=auth, timeout=30, params={
            "after": after.isoformat(), "before": before.isoformat(), "per_page": 100, "page": page})
        r.raise_for_status()
        rows = r.json()
        out += rows
        if len(rows) < 100:
            break
        page += 1
    return out


def summarize(rows):
    by = {}
    tot = 0.0
    prods = {}
    for o in rows:
        by[o["status"]] = by.get(o["status"], 0) + 1
        if o["status"] not in ("cancelled", "failed", "refunded", "trash"):
            tot += float(o["total"])
        for li in o.get("line_items", []):
            prods[li["name"]] = prods.get(li["name"], 0) + li["quantity"]
    top = sorted(prods.items(), key=lambda x: -x[1])[:5]
    return {"orders": len(rows), "sales": round(tot, 2), "by_status": by, "top_products": top}


def report(ctx):
    if not db.get_setting_ws(ctx.ws_id, "woo_url") or not db.get_setting_ws(ctx.ws_id, "woo_key"):
        return "ShopNow BD er WooCommerce API key dewa nai. Settings > Integrations e URL + Consumer key/secret (READ-ONLY) dao."
    if not ctx.need("api.call", "woocommerce", "ShopNow BD er order data poRte (read-only)"):
        return "DENIED"
    now = dt.datetime.now(BD)
    t0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    y0 = t0 - dt.timedelta(days=1)
    today = summarize(_orders(ctx.ws_id, t0, now))
    yest = summarize(_orders(ctx.ws_id, y0, t0))
    d = today["sales"] - yest["sales"]
    s = (f"📊 ShopNow BD — ajker obostha ({now:%d %b, %H:%M})\n"
         f"• Order: {today['orders']} (kal: {yest['orders']})\n• Sell: ৳{today['sales']:,.0f} (kal: ৳{yest['sales']:,.0f}, {'+' if d>=0 else ''}{d:,.0f})\n"
         f"• Status: " + ", ".join(f"{k} {v}" for k, v in today['by_status'].items()) + "\n")
    if today["top_products"]:
        s += "• Top product: " + "; ".join(f"{n} ×{q}" for n, q in today["top_products"])
    return s
