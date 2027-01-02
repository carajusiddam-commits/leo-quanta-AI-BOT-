"""dhan_orders.py — Real order placement, P&L sync, and ₹20,000 auto square-off via TrueIP IPv6 proxy."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import requests
from dhanhq import DhanContext, dhanhq

IST = timezone(timedelta(hours=5, minutes=30))


def now_ist() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


def dhan_error(res) -> str:
    remarks = res.get("remarks") if isinstance(res, dict) else res
    if isinstance(remarks, dict):
        remarks = " ".join(str(v) for v in remarks.values() if v)
    return str(remarks or "Dhan gave no reason")


def _post_dhan_order(url: str, payload: dict, token: str, proxy_url: str) -> dict:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "access-token": token,
    }
    proxies = {"http": proxy_url, "https": proxy_url}
    resp = requests.post(url, json=payload, headers=headers, proxies=proxies, timeout=12)
    try:
        data = resp.json()
    except Exception:
        data = {"status": "error", "http_status": resp.status_code, "remarks": resp.text}
    if isinstance(data, dict) and resp.status_code >= 400 and "remarks" not in data:
        data["remarks"] = f"HTTP {resp.status_code}: {resp.text}"
    return data


def place_real_buy(
    client_id: str,
    token: str,
    security_id: int,
    segment: str,
    qty: int,
    entry_price: float,
    sl_price: float,
    target_price: float,
    proxy_url: str,
    use_super_order: bool = True,
    correlation_id: str = "",
) -> dict:
    """Sends a real BUY order to DhanHQ via the whitelisted TrueIP IPv6 proxy."""
    if not proxy_url:
        raise RuntimeError("TrueIP Proxy URL is empty. Enter it in the sidebar first.")

    cid = correlation_id[:30] if correlation_id else f"LQ{int(now_ist().timestamp() * 1000)}"

    if use_super_order:
        url = "https://api.dhan.co/v2/super/orders"
        payload = {
            "dhanClientId": str(client_id),
            "correlationId": cid,
            "transactionType": "BUY",
            "exchangeSegment": segment,
            "productType": "INTRADAY",
            "orderType": "MARKET",
            "validity": "DAY",
            "securityId": str(security_id),
            "quantity": int(qty),
            "price": 0.0,
            "targetPrice": round(float(target_price), 2),
            "stopLossPrice": round(float(sl_price), 2),
            "trailingJump": 0.0,
        }
        res = _post_dhan_order(url, payload, token, proxy_url)
        if isinstance(res, dict) and (res.get("orderId") or res.get("status") == "success"):
            return res

    std_url = "https://api.dhan.co/v2/orders"
    std_payload = {
        "dhanClientId": str(client_id),
        "correlationId": cid,
        "transactionType": "BUY",
        "exchangeSegment": segment,
        "productType": "INTRADAY",
        "orderType": "MARKET",
        "validity": "DAY",
        "securityId": str(security_id),
        "quantity": int(qty),
        "price": 0.0,
    }
    return _post_dhan_order(std_url, std_payload, token, proxy_url)


def fetch_dhan_realtime_pnl(client_id: str, token: str) -> float | None:
    """Real-time total P&L (realized + unrealized) synced directly from Dhan positions."""
    try:
        res = dhanhq(DhanContext(client_id, token)).get_positions()
        if not isinstance(res, dict) or res.get("status") != "success":
            return None
        rows = res.get("data") or []
        if not rows:
            return None
        total = 0.0
        for row in rows:
            realized = float(row.get("realizedProfit") or 0.0)
            unrealized = float(row.get("unrealizedProfit") or 0.0)
            if realized != 0.0 or unrealized != 0.0:
                total += realized + unrealized
            else:
                net_qty = float(row.get("netQty") or 0.0)
                ltp = float(row.get("ltp") or row.get("lastPrice") or 0.0)
                buy_avg = float(row.get("buyAvg") or 0.0)
                sell_avg = float(row.get("sellAvg") or 0.0)
                buy_qty = float(row.get("dayBuyQty") or 0.0)
                sell_qty = float(row.get("daySellQty") or 0.0)
                booked = (sell_avg - buy_avg) * min(buy_qty, sell_qty) if (buy_avg > 0 and sell_avg > 0) else 0.0
                open_pnl = (
                    ((ltp - buy_avg) * net_qty)
                    if (net_qty > 0 and ltp > 0 and buy_avg > 0)
                    else (((sell_avg - ltp) * abs(net_qty)) if (net_qty < 0 and ltp > 0 and sell_avg > 0) else 0.0)
                )
                total += booked + open_pnl
        return round(total, 2)
    except Exception:
        return None


def square_off_all_real_positions(client_id: str, token: str, proxy_url: str) -> list[str]:
    """Exits all open Dhan positions immediately when ₹20,000 daily profit cap is reached."""
    logs: list[str] = []
    try:
        api = dhanhq(DhanContext(client_id, token))
        pos_res = api.get_positions()
        positions = (pos_res.get("data") or []) if isinstance(pos_res, dict) else []
        for p in positions:
            net_qty = int(p.get("netQty") or 0)
            if net_qty == 0:
                continue
            txn = "SELL" if net_qty > 0 else "BUY"
            payload = {
                "dhanClientId": str(client_id),
                "correlationId": f"LQEXIT{int(now_ist().timestamp() * 1000)}"[:30],
                "transactionType": txn,
                "exchangeSegment": str(p.get("exchangeSegment") or "NSE_FNO"),
                "productType": str(p.get("productType") or "INTRADAY"),
                "orderType": "MARKET",
                "validity": "DAY",
                "securityId": str(p.get("securityId") or ""),
                "quantity": abs(net_qty),
                "price": 0.0,
            }
            r = _post_dhan_order("https://api.dhan.co/v2/orders", payload, token, proxy_url)
            ok = isinstance(r, dict) and (r.get("orderId") or r.get("status") == "success")
            logs.append(f"{now_ist():%H:%M:%S} EXIT ALL ({txn} {abs(net_qty)}): {'SQUARED OFF' if ok else dhan_error(r)}")
    except Exception as e:
        logs.append(f"{now_ist():%H:%M:%S} EXIT ALL ERROR: {e}")
    return logs


def fetch_order_book(client_id: str, token: str) -> list:
    try:
        res = dhanhq(DhanContext(client_id, token)).get_order_list()
        return res.get("data") or [] if res.get("status") == "success" else []
    except Exception:
        return []
