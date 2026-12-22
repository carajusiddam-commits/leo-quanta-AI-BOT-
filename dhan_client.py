from datetime import datetime, timedelta
import pandas as pd
import streamlit as st
from dhanhq import DhanContext, dhanhq


@st.cache_resource(show_spinner=False)
def get_dhan_client(client_id: str, access_token: str) -> dhanhq:
    """Single shared DhanHQ client reused across all calls and threads."""
    return dhanhq(DhanContext(client_id.strip(), access_token.strip()))


@st.cache_data(ttl=3600, show_spinner=False)
def load_dhan_scrip_master() -> pd.DataFrame:
    return pd.read_csv("https://images.dhan.co/api-data/api-scrip-master.csv", low_memory=False)


def get_option_chain_instruments(scrip_df: pd.DataFrame, index_choice: str, scan_date):
    exch_id = "NSE" if index_choice == "NIFTY" else "BSE"
    exch_seg = "NSE_FNO" if index_choice == "NIFTY" else "BSE_FNO"
    sub = scrip_df[
        (scrip_df["SEM_EXM_EXCH_ID"] == exch_id)
        & (scrip_df["SEM_INSTRUMENT_NAME"] == "OPTIDX")
        & (scrip_df["SEM_TRADING_SYMBOL"].str.startswith(f"{index_choice}-"))
    ].copy()
    sub["EXPIRY_DT"] = pd.to_datetime(sub["SEM_EXPIRY_DATE"], errors="coerce").dt.date
    sub = sub[sub["EXPIRY_DT"] >= scan_date]
    nearest_expiry = sub["EXPIRY_DT"].min()
    sub = sub[sub["EXPIRY_DT"] == nearest_expiry].copy()
    sub["STRIKE"] = pd.to_numeric(sub["SEM_STRIKE_PRICE"], errors="coerce")
    return sub, nearest_expiry, exch_seg


@st.cache_data(ttl=3600, show_spinner=False)
def cached_prev_day_ohlc(client_id: str, access_token: str, security_id: str, exch_seg: str, scan_date_str: str):
    dhan = get_dhan_client(client_id, access_token)
    sd = datetime.strptime(scan_date_str, "%Y-%m-%d").date()
    res = dhan.historical_daily_data(
        security_id=str(security_id),
        exchange_segment=exch_seg,
        instrument_type="OPTIDX",
        from_date=(sd - timedelta(days=7)).strftime("%Y-%m-%d"),
        to_date=(sd - timedelta(days=1)).strftime("%Y-%m-%d"),
    )
    if not res or res.get("status") != "success" or not res.get("data", {}).get("close"):
        return None
    data = res["data"]
    return float(data["high"][-1]), float(data["low"][-1]), float(data["close"][-1])


def fetch_fund_limits(dhan: dhanhq) -> tuple[float, float, float]:
    try:
        funds = dhan.get_fund_limits()
        f_data = funds.get("data", funds) if isinstance(funds, dict) else {}
        return (
            float(f_data.get("availabelBalance", 0.0) or 0.0),
            float(f_data.get("utilizedAmount", 0.0) or 0.0),
            float(f_data.get("sodLimit", 0.0) or 0.0),
        )
    except Exception:
        return 0.0, 0.0, 0.0


def resolve_atm_strike(dhan: dhanhq, index_choice: str, atm_mode: str, scan_date, strike_step: int, manual_atm: int) -> int:
    spot_id = "13" if index_choice == "NIFTY" else "51"
    date_str = scan_date.strftime("%Y-%m-%d")
    next_day = (scan_date + timedelta(days=1)).strftime("%Y-%m-%d")

    if atm_mode == "Auto (Previous Day Closing)":
        prev_res = dhan.historical_daily_data(
            security_id=spot_id,
            exchange_segment="IDX_I",
            instrument_type="INDEX",
            from_date=(scan_date - timedelta(days=10)).strftime("%Y-%m-%d"),
            to_date=(scan_date - timedelta(days=1)).strftime("%Y-%m-%d"),
        )
        if prev_res and prev_res.get("status") == "success" and prev_res.get("data", {}).get("close"):
            return int(round(float(prev_res["data"]["close"][-1]) / strike_step) * strike_step)
    elif atm_mode == "Auto (9:15 AM Spot Open)":
        s_res = dhan.intraday_minute_data(
            security_id=spot_id,
            exchange_segment="IDX_I",
            instrument_type="INDEX",
            from_date=date_str,
            to_date=next_day,
        )
        if s_res and s_res.get("status") == "success" and s_res.get("data", {}).get("open"):
            return int(round(float(s_res["data"]["open"][0]) / strike_step) * strike_step)
    return int(manual_atm)


def fetch_single_strike(args):
    """Fetches 1-min candles using shared Dhan client and filters strictly to scan_date."""
    dhan, sec_id, exch_seg, label, s, opt_type, date_str, next_day = args
    res = dhan.intraday_minute_data(
        security_id=str(sec_id),
        exchange_segment=exch_seg,
        instrument_type="OPTIDX",
        from_date=date_str,
        to_date=next_day,
    )
    if not res or res.get("status") != "success" or not res.get("data", {}).get("open"):
        return None
    data = res["data"]
    df = pd.DataFrame({
        "epoch": data["timestamp"],
        "open": data["open"],
        "high": data["high"],
        "low": data["low"],
        "close": data["close"],
    })
    dt_ist = pd.to_datetime(df["epoch"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata")
    df["trade_date"] = dt_ist.dt.strftime("%Y-%m-%d")
    df = df[df["trade_date"] == date_str].copy()
    if df.empty:
        return None
    df["timestamp"] = dt_ist.loc[df.index].dt.strftime("%H:%M")
    return sec_id, label, s, opt_type, df[["timestamp", "open", "high", "low", "close"]]


def execute_entries_auto(trades_df: pd.DataFrame, mode: str, dhan: dhanhq, date_str: str, auto_sl_live: bool, market_open: bool):
    if "paper_orders" not in st.session_state:
        st.session_state["paper_orders"] = []
    if "real_orders" not in st.session_state:
        st.session_state["real_orders"] = []
    if "executed_keys" not in st.session_state:
        st.session_state["executed_keys"] = set()

    for _, row in trades_df.iterrows():
        key = f"{mode}|{date_str}|{row['Strike']}|{row['Entry Time']}"
        if key in st.session_state["executed_keys"]:
            continue
        now_t = datetime.now().strftime("%H:%M:%S")
        if mode == "PAPER":
            st.session_state["paper_orders"].append({
                "Order ID": f"PPR-{len(st.session_state['paper_orders']) + 1:03d}",
                "Order Time": now_t,
                "Strike": row["Strike"],
                "Type": row["Type"],
                "Entry Time": row["Entry Time"],
                "Qty": int(row["Qty"]),
                "Entry": float(row["Entry"]),
                "SL": float(row["SL"]),
                "Target": float(row["Target"]),
                "Status": row["Status"],
                "P&L (₹)": float(row["P&L (₹)"]),
            })
            st.session_state["executed_keys"].add(key)
        elif mode == "REAL" and market_open:
            sec_id = str(row.get("Security ID", ""))
            exch_seg = str(row.get("Exchange Segment", "NSE_FNO"))
            qty = int(row["Qty"])
            corr_id = f"lq_{date_str.replace('-', '')}_{sec_id}_{row['Entry Time'].replace(':', '')}"[-30:]
            try:
                buy_resp = dhan.place_order(
                    security_id=sec_id,
                    exchange_segment=exch_seg,
                    transaction_type="BUY",
                    quantity=qty,
                    order_type="MARKET",
                    product_type="INTRADAY",
                    validity="DAY",
                    correlation_id=corr_id,
                )
                ok = isinstance(buy_resp, dict) and buy_resp.get("status") == "success"
                oid = (buy_resp.get("data") or {}).get("orderId", "-") if isinstance(buy_resp, dict) else "-"
                sl_oid = "-"
                if ok and auto_sl_live and oid != "-":
                    sl_trig = round(float(row["SL"]), 1)
                    sl_lim = round(max(0.05, sl_trig - 1.0), 1)
                    sl_resp = dhan.place_order(
                        security_id=sec_id,
                        exchange_segment=exch_seg,
                        transaction_type="SELL",
                        quantity=qty,
                        order_type="STOP_LOSS",
                        product_type="INTRADAY",
                        validity="DAY",
                        price=sl_lim,
                        trigger_price=sl_trig,
                        correlation_id=f"{corr_id[:26]}_sl",
                    )
                    if isinstance(sl_resp, dict) and sl_resp.get("status") == "success":
                        sl_oid = (sl_resp.get("data") or {}).get("orderId", "-")
                st.session_state["real_orders"].append({
                    "Order ID": oid,
                    "SL Order ID": sl_oid,
                    "Order Time": now_t,
                    "Strike": row["Strike"],
                    "Type": row["Type"],
                    "Qty": qty,
                    "Entry": float(row["Entry"]),
                    "SL": float(row["SL"]),
                    "Target": float(row["Target"]),
                    "Broker Status": "PLACED" if ok else f"REJECTED ({buy_resp})",
                    "Signal Status": row["Status"],
                    "P&L (₹)": float(row["P&L (₹)"]),
                })
                if ok:
                    st.session_state["executed_keys"].add(key)
            except Exception as e:
                st.session_state["real_orders"].append({
                    "Order ID": "-",
                    "SL Order ID": "-",
                    "Order Time": now_t,
                    "Strike": row["Strike"],
                    "Type": row["Type"],
                    "Qty": qty,
                    "Entry": float(row["Entry"]),
                    "SL": float(row["SL"]),
                    "Target": float(row["Target"]),
                    "Broker Status": f"ERROR ({e})",
                    "Signal Status": row["Status"],
                    "P&L (₹)": float(row["P&L (₹)"]),
                })
