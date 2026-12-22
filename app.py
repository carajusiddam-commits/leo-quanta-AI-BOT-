"""LEO Quanta rules, run in this order on every candle.

The "Rule N" comments match the numbered rules (1-11). No Streamlit or Dhan code
here: give it each option's candles and its previous day's High, Low and Close.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, time
from typing import NamedTuple

EPS = 1e-9  # so that "exactly 15 points" is not lost to decimal rounding


class Candle(NamedTuple):
    time: datetime  # start time of the candle
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class Rules:
    lot_size: int = 65                 # NIFTY 65, SENSEX 20
    risk_per_trade: float = 2500
    target_amount: float = 10000
    price_min: float = 110
    price_max: float = 210
    first_candle_max: float = 30       # a bigger 9:15 candle is not used for the day low
    max_sweep_depth: float = 15        # Mode A: level this close above the day low
    min_buffer: float = 5              # Mode B: day low this far above the level below
    mode_a_candles: int = 8
    mode_b_candles: int = 4
    max_sl_pct: float = 10
    target_cooling_candles: int = 5    # next 4 blocked, 5th allowed
    good_move_pct: float = 1
    release_below_sl_pct: float = 5
    money_max_body_pct: float = 90
    # Not given in the written rules, so these two tags stay off until set.
    money_max_upper_wick_pct: float | None = None
    near_r1_points: float | None = None


@dataclass
class Trade:
    strike: str
    side: str
    mode: str                          # "A" Pivot Sweep, "B" Direct Breakout
    entry_time: datetime
    entry: float
    stop: float
    target: float
    lots: int
    qty: int
    tags: str = ""
    status: str = "OPEN"
    exit_time: datetime | None = None
    pnl: float = 0.0
    hidden: bool = False               # stopped before a 1% move: not shown, not counted

    def row(self) -> dict:
        """The columns that the app's trade log shows."""
        return {
            "Strike": self.strike, "Type": self.side,
            "Mode": "A Pivot Sweep" if self.mode == "A" else "B Breakout",
            "Entry Time": f"{self.entry_time:%H:%M}",
            "Exit Time": f"{self.exit_time:%H:%M}" if self.exit_time else "-",
            "Entry": round(self.entry, 2), "SL": round(self.stop, 2), "Target": round(self.target, 2),
            "Lots": self.lots, "Qty": self.qty, "Status": self.status,
            "P&L (₹)": round(self.pnl, 2), "Tags": self.tags,
        }


def levels(prev_high: float, prev_low: float, prev_close: float) -> dict[str, float]:
    """Rule 2: eight levels from the option's own previous day (standard floor pivots)."""
    p = (prev_high + prev_low + prev_close) / 3
    day_range = prev_high - prev_low
    return {
        "P": p,
        "R1": 2 * p - prev_low,
        "R2": p + day_range,
        "S1": 2 * p - prev_high,
        "S2": p - day_range,
        "S3": prev_low - 2 * (prev_high - p),
        "PDC": prev_close,
        "PDC/2": prev_close / 2,
    }


def choose_mode(day_low: float, lv: dict, rules: Rules) -> tuple[str | None, float | None]:
    """Rule 4: ("A", level to close above), ("B", None), or (None, None) for no setup."""
    above = [v for v in lv.values() if day_low < v <= day_low + rules.max_sweep_depth + EPS]
    if above:
        return "A", min(above)  # the nearest level above the day low
    below = [v for v in lv.values() if v <= day_low]
    if not below or day_low - max(below) >= rules.min_buffer - EPS:
        return "B", None
    return None, None


def position(entry: float, day_low: float, rules: Rules) -> tuple[float, int, int, float]:
    """Rules 6 and 7: stop loss, lots, quantity, target."""
    stop = max(day_low, entry * (1 - rules.max_sl_pct / 100))
    raw_lots = rules.risk_per_trade / (entry - stop) / rules.lot_size
    lots = max(1, math.floor(raw_lots + 0.5))  # nearest lot; .5 goes up, as in Pine
    qty = lots * rules.lot_size
    return stop, lots, qty, entry + rules.target_amount / qty


def tags_for(low_candle: Candle, entry: float, stop: float, lv: dict, rules: Rules) -> str:
    """Rule 11: labels only. They never change an entry or exit."""
    tags = []
    size = low_candle.high - low_candle.low
    if rules.money_max_upper_wick_pct is not None and size > 0:
        upper_wick = low_candle.high - max(low_candle.open, low_candle.close)
        body = abs(low_candle.close - low_candle.open)
        if (upper_wick <= size * rules.money_max_upper_wick_pct / 100 + EPS
                and body <= size * rules.money_max_body_pct / 100 + EPS):
            tags.append("MONEY CANDLE")
            if entry > lv["P"] and stop == low_candle.low:
                tags.append("PERFECT ENTRY")
    if rules.near_r1_points is not None and abs(entry - lv["R1"]) <= rules.near_r1_points:
        tags.append("NEAR R1")
    return ", ".join(tags)


def run_strike(candles: list[Candle], prev_day: tuple[float, float, float], rules: Rules,
               strike: str = "", side: str = "", forming_from: datetime | None = None) -> list[Trade]:
    """Every trade on one option for ONE day (rule 1: each call starts from zero).

    prev_day is (high, low, close). Candles that start at or after forming_from are
    still being built: they can hit a target or SL, but they cannot give an entry.
    """
    lv = levels(*prev_day)
    trades: list[Trade] = []
    trade = None            # the open trade
    peak = 0.0              # highest price since entry
    day_low = None
    low_candle = None       # the day-low candle
    low_index = -1
    mode = level = None     # mode None = no live setup
    blocked_to = -1         # last candle blocked after a target
    release_price = None    # set after an SL hit; price must fall to it

    for i, c in enumerate(candles):
        # Rule 8: exits. Target is checked first; SL needs the low to go BELOW it.
        if trade:
            peak = max(peak, c.high)
            if c.high >= trade.target:
                trade.status, exit_price = "TARGET HIT", trade.target
                blocked_to = i + rules.target_cooling_candles - 1
            elif c.low < trade.stop:
                trade.status, exit_price = "SL HIT", trade.stop
                if peak >= trade.entry * (1 + rules.good_move_pct / 100) - EPS:
                    release_price = trade.stop * (1 - rules.release_below_sl_pct / 100)
                else:
                    trade.hidden = True
            if trade.status != "OPEN":
                trade.exit_time = c.time
                trade.pnl = (exit_price - trade.entry) * trade.qty
                trade = None

        # Rule 9: cooling after an SL hit ends when price has fallen far enough.
        if release_price is not None and c.low <= release_price + EPS:
            release_price = None

        # Rule 3: day-low candle. Not updated while a trade is open.
        if trade is None:
            big_open = i == 0 and c.time.time() == time(9, 15) and c.high - c.low > rules.first_candle_max
            if not big_open and (day_low is None or c.low < day_low):
                day_low, low_candle, low_index = c.low, c, i
                mode, level = choose_mode(day_low, lv, rules)

        if trade or mode is None or i == low_index:
            continue

        # Rule 10: time over. Wait for a new day low.
        if i - low_index > (rules.mode_a_candles if mode == "A" else rules.mode_b_candles):
            mode = None
            continue

        # Rule 5: entry.
        if forming_from is not None and c.time >= forming_from:
            continue
        cooling = i <= blocked_to or release_price is not None
        breakout = c.close > level if mode == "A" else c.high > low_candle.high
        if cooling or not (c.close > c.open and c.low >= day_low and breakout):
            continue
        entry = c.high
        stop, lots, qty, target = position(entry, day_low, rules)
        trade = Trade(strike, side, mode, c.time, entry, stop, target, lots, qty,
                      tags=tags_for(low_candle, entry, stop, lv, rules))
        trades.append(trade)
        peak = entry
        mode = None  # one entry per day-low candle; the next needs a new day low

    if trade and candles:
        trade.pnl = (candles[-1].close - trade.entry) * trade.qty
    return trades


def scan_day(strikes: dict, rules: Rules, forming_from: datetime | None = None) -> tuple[list, list]:
    """All strikes for one day. strikes = {label: (side, (high, low, close), candles)}.

    Returns (shown, hidden) trades after two more rules: entry price inside
    price_min..price_max, and one strike per side when several trigger on the same
    candle (the one with the smallest stop distance in percent is kept).
    """
    found = []
    for label, (side, prev_day, candles) in strikes.items():
        found += [t for t in run_strike(candles, prev_day, rules, label, side, forming_from)
                  if rules.price_min <= t.entry <= rules.price_max]
    best: dict = {}
    for t in sorted(found, key=lambda t: (t.entry - t.stop) / t.entry):
        best.setdefault((t.side, t.entry_time), t)
    picked = sorted(best.values(), key=lambda t: (t.entry_time, t.side))
    return [t for t in picked if not t.hidden], [t for t in picked if t.hidden]
