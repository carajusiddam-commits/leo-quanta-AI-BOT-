"""dhan_orders.py — Real order placement routed via TrueIP IPv6 proxy."""
from __future__ import annotations

import requests
from dhanhq import DhanContext, dhanhq


def dhan_error(res) -> str:
    remarks = res.get("remarks") if isinstance(res, dict) else res
    if isinstance(remarks, dict):
        remarks = " ".join(str(v) for v in remarks.values() if v)
    return str(remarks or "Dhan gave no reason")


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
) -> dict:
    """Sends a real BUY order to DhanHQ via the whitelisted TrueIP IPv6 proxy."""
    if not proxy_url:
        raise RuntimeError("TrueIP Proxy URL is empty. Enter it in the sidebar first.")

    headers = {
        "Content-Type": "application/json",
        "access-token": token,
    }
    proxies = {"http": proxy_url, "https": proxy_url}

    if use_super_order:
        url = "https://api.dhan.co/v2/super/orders"
        payload = {
            "dhanClientId": str(client_id),
            "transactionType": "BUY",
            "exchangeSegment": segment,  # "NSE_FNO" for NIFTY, "BSE_FNO" for SENSEX
            "productType": "INTRADAY",
            "orderType": "LIMIT",        # Change to "MARKET" with price=0.0 if preferred
            "securityId": str(security_id),
            "quantity": int(qty),
            "price": round(float(entry_price), 2),
            "targetPrice": round(float(target_price), 2),
            "stopLossPrice": round(float(sl_price), 2),
            "trailingJump": 0.0,
        }
    else:
        url = "https://api.dhan.co/v2/orders"
        payload = {
            "dhanClientId": str(client_id),
            "transactionType": "BUY",
            "exchangeSegment": segment,
            "productType": "INTRADAY",
            "orderType": "MARKET",
            "securityId": str(security_id),
            "quantity": int(qty),
            "price": 0.0,
        }

    resp = requests.post(url, json=payload, headers=headers, proxies=proxies, timeout=15)
    return resp.json()


def fetch_order_book(client_id: str, token: str) -> list:
    try:
        res = dhanhq(DhanContext(client_id, token)).get_order_list()
        return res.get("data") or [] if res.get("status") == "success" else []
    except Exception:
        return []
