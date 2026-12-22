import pandas as pd


def compute_pivots(ph: float, pl: float, pc: float) -> list[float]:
    p = (ph + pl + pc) / 3.0
    return [p, 2 * p - pl, p + (ph - pl), 2 * p - ph, p - (ph - pl), pl - 2 * (ph - p), pc, pc / 2.0]


def find_swept_pivot_above_low(low_val: float, pivots: list[float], max_sweep_depth: float):
    found, best_dist = None, max_sweep_depth + 1.0
    for lvl in pivots:
        if lvl is not None and low_val < lvl:
            dist = lvl - low_val
            if dist <= max_sweep_depth and dist < best_dist:
                best_dist, found = dist, lvl
    return found


def has_clean_clearance_above_pivot(low_val: float, pivots: list[float], min_buffer: float) -> bool:
    nearest_below = None
    for lvl in pivots:
        if lvl is not None and lvl <= low_val:
            nearest_below = lvl if nearest_below is None else max(nearest_below, lvl)
    return nearest_below is None or (low_val - nearest_below) >= min_buffer


def init_strike_state(prev_high: float, prev_low: float, prev_close: float) -> dict:
    return {
        "last_ts": "",
        "bar_index": -1,
        "pivots": compute_pivots(prev_high, prev_low, prev_close),
        "day_low": None,
        "low_bar_high": None,
        "low_bar": None,
        "swept_pivot": None,
        "confirmed": False,
        "trade_active": False,
        "entry_count": 0,
        "cooldown_counter": 0,
        "sl_cooldown_level": None,
        "entry_level": None,
        "effective_sl": None,
        "target_price": None,
        "calc_lots": 0,
        "calc_qty": 0,
        "exact_risk": 0.0,
        "potential_profit": 0.0,
        "max_active_high": None,
        "entry_time": None,
        "entry_mode": "",
        "closed_trades": [],
    }


def process_strike_incremental(
    df: pd.DataFrame,
    strike_label: str,
    state: dict,
    lot_size: int = 65,
    risk_per_trade: float = 2500.0,
    target_amount: float = 10000.0,
    max_sl_pct: float = 10.0,
    max_sweep_depth: float = 15.0,
    pivot_reclaim_window: int = 8,
    min_buffer_above_pivot: float = 5.0,
    max_wait_candles: int = 4,
    cooldown_period: int = 5,
    sl_cooldown_pct: float = 5.0,
    enforce_cooldown_move_pct: float = 1.0,
    auto_hide_weak: bool = True,
    require_green: bool = True,
) -> tuple[list[dict], dict]:
    """Processes ONLY candles newer than state['last_ts'] (Issue 1 Fix)."""
    if state["last_ts"]:
        new_df = df[df["timestamp"] > state["last_ts"]]
    else:
        new_df = df

    pivots = state["pivots"]

    for _, row in new_df.iterrows():
        state["bar_index"] += 1
        i = state["bar_index"]
        o, h, l, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
        ts = row["timestamp"]
        state["last_ts"] = ts

        if state["entry_count"] > 0 and state["cooldown_counter"] > 0:
            state["cooldown_counter"] -= 1
        elif state["entry_count"] == 0:
            state["cooldown_counter"] = 0
            state["sl_cooldown_level"] = None

        if state["trade_active"]:
            state["max_active_high"] = max(state["max_active_high"], h)
            if h >= state["target_price"]:
                state["closed_trades"].append({
                    "Strike": strike_label,
                    "Mode": state["entry_mode"],
                    "Entry Time": state["entry_time"],
                    "Exit Time": ts,
                    "Entry": round(state["entry_level"], 2),
                    "SL": round(state["effective_sl"], 2),
                    "Target": round(state["target_price"], 2),
                    "Lots": state["calc_lots"],
                    "Qty": state["calc_qty"],
                    "Status": "TARGET HIT",
                    "P&L (₹)": round(state["potential_profit"], 0),
                })
                state["trade_active"] = False
                state["cooldown_counter"] = cooldown_period
                state["max_active_high"] = None
            elif l < state["effective_sl"]:
                state["trade_active"] = False
                highest_move_pct = ((state["max_active_high"] - state["entry_level"]) / state["entry_level"]) * 100.0
                is_weak_hidden = auto_hide_weak and highest_move_pct < enforce_cooldown_move_pct
                state["sl_cooldown_level"] = (
                    state["effective_sl"] * (1.0 - sl_cooldown_pct / 100.0)
                    if highest_move_pct >= enforce_cooldown_move_pct
                    else None
                )
                state["cooldown_counter"] = 0
                if is_weak_hidden:
                    state["entry_count"] = max(0, state["entry_count"] - 1)
                else:
                    state["closed_trades"].append({
                        "Strike": strike_label,
                        "Mode": state["entry_mode"],
                        "Entry Time": state["entry_time"],
                        "Exit Time": ts,
                        "Entry": round(state["entry_level"], 2),
                        "SL": round(state["effective_sl"], 2),
                        "Target": round(state["target_price"], 2),
                        "Lots": state["calc_lots"],
                        "Qty": state["calc_qty"],
                        "Status": "SL HIT",
                        "P&L (₹)": -round(state["exact_risk"], 0),
                    })
                if state["day_low"] is None or l < state["day_low"]:
                    state["day_low"], state["low_bar_high"], state["low_bar"], state["confirmed"] = l, h, i, False
                    state["swept_pivot"] = find_swept_pivot_above_low(l, pivots, max_sweep_depth)
                else:
                    state["confirmed"], state["low_bar_high"] = True, None
                state["entry_level"] = state["effective_sl"] = state["target_price"] = state["max_active_high"] = None

        if state["entry_count"] > 0 and state["sl_cooldown_level"] is not None and l <= state["sl_cooldown_level"]:
            state["sl_cooldown_level"] = None

        if not state["trade_active"] and (state["day_low"] is None or l < state["day_low"]):
            state["day_low"], state["low_bar_high"], state["low_bar"], state["confirmed"] = l, h, i, False
            state["swept_pivot"] = find_swept_pivot_above_low(l, pivots, max_sweep_depth)

        bars_since_low = (i - state["low_bar"]) if state["low_bar"] is not None else 0
        is_sweep = state["swept_pivot"] is not None
        active_wait_max = pivot_reclaim_window if is_sweep else max_wait_candles
        candle_color_ok = (not require_green) or (c > o)
        no_cooldown = (state["entry_count"] == 0) or (state["cooldown_counter"] == 0 and state["sl_cooldown_level"] is None)

        mode_a = is_sweep and (c > state["swept_pivot"]) and (h > state["swept_pivot"])
        mode_b = (
            (not is_sweep)
            and has_clean_clearance_above_pivot(state["day_low"], pivots, min_buffer_above_pivot)
            and (h > state["low_bar_high"])
            if (state["day_low"] is not None and state["low_bar_high"] is not None)
            else False
        )

        if (
            not state["trade_active"]
            and not state["confirmed"]
            and state["day_low"] is not None
            and state["low_bar_high"] is not None
            and 1 <= bars_since_low <= active_wait_max
            and no_cooldown
            and l >= state["day_low"]
            and (mode_a or mode_b)
            and candle_color_ok
        ):
            state["confirmed"], state["trade_active"] = True, True
            state["entry_count"] += 1
            state["max_active_high"] = state["entry_level"] = h
            state["entry_time"] = ts
            state["entry_mode"] = "Pivot Sweep (A)" if mode_a else "Direct Breakout (B)"
            pot_sl_pct = ((state["entry_level"] - state["day_low"]) / state["entry_level"]) * 100.0
            state["effective_sl"] = (
                state["entry_level"] * (1.0 - max_sl_pct / 100.0) if pot_sl_pct > max_sl_pct else state["day_low"]
            )
            risk_pts = state["entry_level"] - state["effective_sl"]
            if risk_pts > 0:
                state["calc_lots"] = max(1, int(round((risk_per_trade / risk_pts) / lot_size)))
                state["calc_qty"] = state["calc_lots"] * lot_size
                state["exact_risk"] = risk_pts * state["calc_qty"]
                state["target_price"] = state["entry_level"] + (target_amount / state["calc_qty"])
                state["potential_profit"] = (state["target_price"] - state["entry_level"]) * state["calc_qty"]

        if not state["trade_active"] and not state["confirmed"] and state["day_low"] is not None and bars_since_low >= active_wait_max:
            state["confirmed"], state["low_bar_high"] = True, None
            if state["entry_count"] == 0:
                state["cooldown_counter"], state["sl_cooldown_level"] = 0, None

    all_trades = list(state["closed_trades"])
    if state["trade_active"]:
        all_trades.append({
            "Strike": strike_label,
            "Mode": state["entry_mode"],
            "Entry Time": state["entry_time"],
            "Exit Time": "EOD Open",
            "Entry": round(state["entry_level"], 2),
            "SL": round(state["effective_sl"], 2),
            "Target": round(state["target_price"], 2),
            "Lots": state["calc_lots"],
            "Qty": state["calc_qty"],
            "Status": "OPEN AT EOD",
            "P&L (₹)": 0.0,
        })
    return all_trades, state
