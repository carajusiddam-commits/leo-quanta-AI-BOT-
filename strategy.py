"""LEO QUANTA strategy rules. No Streamlit or Dhan code here.

A candle is (time "HH:MM", open, high, low, close). The same engine reads closed
candles (past day) and the still-forming candle (live market, many times a minute).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    lot_size: int = 65
    risk_per_trade: float = 2500.0
    target_amount: float = 10000.0
    first_candle_max: float = 30.0   # 9:15 candle bigger than this is skipped
    wait_candles: int = 1            # 1 = only the very next candle after the day-low candle may enter
    max_sl_pct: float = 10.0         # Entry to SL 10% rule
    max_sweep_depth: float = 15.0
    min_buffer: float = 5.0
    cooldown_candles: int = 5
    sl_cooldown_pct: float = 5.0
    weak_move_pct: float = 1.0
    require_green: bool = True
    price_min: float = 110.0         # option price must be in this range at entry, any time of day
    price_max: float = 210.0


def compute_pivots(ph, pl, pc):
    p = (ph + pl + pc) / 3.0
    return [p, 2 * p - pl, p + (ph - pl), 2 * p - ph, p - (ph - pl), pl - 2 * (ph - p), pc, pc / 2.0]


def find_swept_pivot_above_low(low, pivots, max_depth):
    above = [lvl for lvl in pivots if low < lvl <= low + max_depth]
    return min(above) if above else None


def has_clean_clearance(low, pivots, min_buffer):
    below = [lvl for lvl in pivots if lvl <= low]
    return not below or low - max(below) >= min_buffer


class StrikeEngine:
    def __init__(self, label, side, prev_ohlc, settings: Settings):
        self.label, self.side, self.cfg = label, side, settings
        self.pivots = compute_pivots(*prev_ohlc) if prev_ohlc else []
        self.time = None
        self.bar = None
        self.index = -1
        self.day_low = self.low_high = self.low_index = self.swept = None
        self.confirmed = False
        self.trade = None
        self.closed = []
        self.entry_count = self.cooldown = 0
        self.sl_cooldown_level = None
        self.just_entered = False
        self.first_skipped = False

        # Rule 1 (9:15 ref -> 9:16 low candidate -> 9:17 50% high-low -> 9:18 low-only fallback)
        self.ref_915 = None
        self.c916 = None
        self.c916_is_below_915 = False
        self.c917_passed_50 = False
        self.use_918_from_low = False
        self.forced_entry_price = None

    def set_previous_day(self, ohlc):
        """Pivots can arrive later, when a far strike first comes near the price range."""
        if not ohlc:
            return
        self.pivots = compute_pivots(*ohlc)
        if self.day_low is not None:
            self.swept = find_swept_pivot_above_low(self.day_low, self.pivots, self.cfg.max_sweep_depth)

    def _c917_50pct_ok(self, bar) -> bool:
        """9:17 Close >= 9:16 Low + 0.5 * (9:16 High - 9:16 Low)."""
        if not self.c916_is_below_915 or self.c916 is None:
            return False
        _, _, h16, l16, _ = self.c916
        _, _, _, _, c17 = bar
        req_level = l16 + 0.5 * (h16 - l16)
        return c17 >= req_level

    # ---- one candle update -------------------------------------------------
    def update(self, bar, live=False):
        t, o, h, l, c = bar
        self.just_entered = False
        if t != self.time:
            self._close_previous_candle()
            self.time = t
            self.index += 1
            if self.entry_count > 0 and self.cooldown > 0:
                self.cooldown -= 1
            elif self.entry_count == 0:
                self.cooldown, self.sl_cooldown_level = 0, None
        self.bar = bar

        # Step 1: 9:15 Reference Candle
        if t == "09:15":
            self.ref_915 = bar
            if not live:
                self._first_candle(bar)
            return

        # Step 2: 9:16 Candidate Candle (compare against 9:15)
        if t == "09:16":
            self.c916 = bar
            if self.ref_915 is not None:
                # 9:16 BELOW 9:15 -> LOW Candidate; ABOVE 9:15 -> silent/no Leo Quanta activation
                self.c916_is_below_915 = (l < self.ref_915[3]) and (c < self.ref_915[4])
                if not self.c916_is_below_915:
                    self.confirmed = True
                    return

        # Step 3: 9:17 Verify 50% of 9:16 (High - Low)
        if t == "09:17":
            if not self.c916_is_below_915:
                return
            if self._c917_50pct_ok(bar):
                self.c917_passed_50 = True
                self.use_918_from_low = False
                # Entry stays fixed; SL adjusts upward/to 10% rule from entry
                if self.forced_entry_price is None:
                    self.forced_entry_price = max(h, o)
                if self.trade:
                    self.trade["SL"] = self.trade["Entry"] * (1.0 - self.cfg.max_sl_pct / 100.0)
            else:
                self.c917_passed_50 = False
                self.use_918_from_low = True
                # If not above 50% on 9:17, calculate from 9:18 low
                if not live:
                    self._set_low(l, h)
                return

        # Step 3b: 9:18 fallback calculated from low only if 9:17 did not pass 50%
        if t == "09:18" and self.use_918_from_low and not self.trade:
            self._set_low(l, h)

        cfg = self.cfg
        if self.trade:
            self._check_exit(bar, live)
        if self.entry_count > 0 and self.sl_cooldown_level is not None and l <= self.sl_cooldown_level:
            self.sl_cooldown_level = None
        if not self.trade:
            if t == "09:18" and self.use_918_from_low:
                self._set_low(l, h)
            elif self.day_low is None or l < self.day_low:
                self._set_low(l, h)
            elif self.low_index == self.index:
                self.low_high = h  # the day-low candle is still forming
        self._check_entry(t, o, h, l, c)

    def _first_candle(self, bar):
        _, _, h, l, _ = bar
        if h - l > self.cfg.first_candle_max:
            self.first_skipped = True
        else:
            self._set_low(l, h)

    def _close_previous_candle(self):
        if self.time is None:
            return
        if self.time == "09:15" and self.day_low is None and not self.first_skipped:
            self._first_candle(self.bar)
        if self.time == "09:16" and self.c916 is None:
            self.c916 = self.bar
        if self.time == "09:17" and self.c916_is_below_915:
            self.c917_passed_50 = self._c917_50pct_ok(self.bar)
            self.use_918_from_low = not self.c917_passed_50
            if self.use_918_from_low:
                self.confirmed = False
        if (not self.trade and not self.confirmed and self.low_index is not None
                and self.index - self.low_index >= self.cfg.wait_candles):
            self.confirmed, self.low_high = True, None  # waited long enough: need a new day low
            if self.entry_count == 0:
                self.cooldown, self.sl_cooldown_level = 0, None

    def _set_low(self, low, high):
        self.day_low, self.low_high, self.low_index, self.confirmed = low, high, self.index, False
        self.swept = find_swept_pivot_above_low(low, self.pivots, self.cfg.max_sweep_depth)

    def _check_entry(self, t, o, h, l, c):
        cfg = self.cfg
        if self.trade or self.confirmed or self.low_high is None or l < self.day_low:
            return
        if not 1 <= self.index - self.low_index <= cfg.wait_candles:
            return
        if self.entry_count and (self.cooldown or self.sl_cooldown_level is not None):
            return
        if cfg.require_green and not c > o:
            return
        level = self.low_high
        if self.swept is not None:
            level = max(level, self.swept)
            if not (h > level and c > self.swept):
                return
            mode = "Pivot Sweep (A)"
        else:
            if not (h > level and has_clean_clearance(self.day_low, self.pivots, cfg.min_buffer)):
                return
            mode = "Low Candle Break (B)"

        # Entry stays unchanged once set; SL is 10% from entry (adjusts if 9:17 passed 50%)
        if self.forced_entry_price is not None:
            entry = self.forced_entry_price
        else:
            entry = max(level, o)
            self.forced_entry_price = entry

        if not cfg.price_min <= entry <= cfg.price_max:
            return

        sl_10pct = entry * (1.0 - cfg.max_sl_pct / 100.0)
        sl = sl_10pct if self.c917_passed_50 else max(self.day_low, sl_10pct)
        risk = entry - sl
        if risk <= 0:
            return
        lots = max(1, int(round(cfg.risk_per_trade / risk / cfg.lot_size)))
        qty = lots * cfg.lot_size
        self.trade = {
            "Strike": self.label, "Type": self.side, "Mode": mode, "Entry Time": t,
            "Entry": entry, "SL": sl, "Target": entry + cfg.target_amount / qty,
            "Lots": lots, "Qty": qty, "max_high": entry,
        }
        self.confirmed = True
        self.entry_count += 1
        self.just_entered = True

    def _check_exit(self, bar, live):
        t, _, h, l, c = bar
        trade = self.trade
        if t == trade["Entry Time"]:
            if not live:
                return
            h = l = c
        trade["max_high"] = max(trade["max_high"], h)
        if h >= trade["Target"]:
            self._close(t, "TARGET HIT", trade["Target"])
            self.cooldown = self.cfg.cooldown_candles
        elif l < trade["SL"]:
            move = (trade["max_high"] - trade["Entry"]) / trade["Entry"] * 100
            self._close(t, "SL HIT", trade["SL"])
            self.cooldown = 0
            if move < self.cfg.weak_move_pct:
                self.entry_count = max(0, self.entry_count - 1)
                self.sl_cooldown_level = None
            else:
                self.sl_cooldown_level = trade["SL"] * (1 - self.cfg.sl_cooldown_pct / 100)
            if l < self.day_low:
                self._set_low(l, bar[2])
            else:
                self.confirmed, self.low_high = True, None

    def _close(self, t, status, price):
        trade = self.trade
        self.closed.append({**trade, "Exit Time": t, "Status": status,
                            "P&L (₹)": round((price - trade["Entry"]) * trade["Qty"])})
        self.trade = None

    def reject(self):
        self.trade, self.just_entered = None, False
        self.entry_count -= 1

    def trades(self, live, price=None):
        rows = list(self.closed)
        if self.trade:
            running = round((price - self.trade["Entry"]) * self.trade["Qty"]) if live and price else 0
            rows.append({**self.trade, "Exit Time": "-" if live else "EOD Open",
                         "Status": "OPEN" if live else "OPEN AT EOD", "P&L (₹)": running})
        return [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items() if k != "max_high"} for r in rows]


def step(engines, bars, taken, live=False):
    """Feed one candle time to every strike, then keep only one new CE and one new PE entry.

    bars: {label: candle}; taken: set of (side, entry time) already used.
    """
    for engine in engines:
        engine.just_entered = False
        if engine.label in bars:
            engine.update(bars[engine.label], live)
    new = sorted((e for e in engines if e.just_entered), key=lambda e: e.trade["Entry"] - e.trade["SL"])
    for engine in new:
        key = (engine.side, engine.trade["Entry Time"])
        if key in taken:
            engine.reject()
        else:
            taken.add(key)
