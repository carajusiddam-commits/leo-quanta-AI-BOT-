"""LEO QUANTA strategy rules (synced with Pine Script v6 BUSINESSMAN — Smart Levels).

A candle is (time "HH:MM", open, high, low, close). The same engine reads closed
candles (past day) and the still-forming candle (live market, many times a minute).
"""
from dataclasses import dataclass

EPS = 1e-9


@dataclass(frozen=True)
class Settings:
    lot_size: int = 65
    risk_per_trade: float = 2500.0
    target_amount: float = 10000.0
    sl_pct_below_entry: float = 10.0
    use_sl_pct_below_entry: bool = True
    big_915_min_range_pct: float = 5.0
    max_sl_pts_100_to_200: float = 15.0
    max_sl_pts_200_to_400: float = 20.0
    skip_entry_above_400: bool = True
    max_wait_candles: int = 12
    require_green: bool = True
    use_fifty_pct_rule: bool = True
    wick_mult: float = 0.3
    up_wick_max: float = 0.35
    max_body_rat: float = 0.9
    cooldown_candles: int = 5
    sl_cooldown_pct: float = 5.0
    weak_move_pct: float = 1.0
    auto_hide_weak_entry: bool = True
    price_min: float = 110.0
    price_max: float = 210.0
    mintick: float = 0.05

    # Lower-level, next-candle, session cutoff, and trailing settings
    require_lower_level: bool = True
    next_candle_only: bool = True
    entry_at_lower_high: bool = False
    allow_gap_above_lower_high: bool = False
    use_entry_cutoff: bool = False
    entry_cutoff_time: str = "10:30"
    trailing_enabled: bool = False
    trail_trigger_pnl: float = 7500.0
    trail_lock_pnl: float = 1500.0


def is_valid_hammer(o: float, h: float, l: float, c: float, cfg: Settings) -> bool:
    rng = h - l
    if rng <= 0.0:
        return False
    body = abs(c - o)
    body_adj = max(body, cfg.mintick)
    low_wick = (o - l) if c > o else (c - l)
    up_wick = (h - c) if c > o else (h - o)
    has_low_wick = (low_wick > cfg.mintick) and (low_wick >= cfg.wick_mult * body_adj - EPS)
    zero_tip = (up_wick <= cfg.mintick * 0.1 + EPS) or (up_wick <= cfg.up_wick_max * body_adj + EPS)
    return has_low_wick and zero_tip and (body <= cfg.max_body_rat * rng + EPS)


def is_entry_allowed_by_price_tier(entry_price: float, sl_price: float, cfg: Settings) -> bool:
    sl_pts = entry_price - sl_price
    if sl_pts <= 0.0:
        return False
    if entry_price > 400.0:
        return not cfg.skip_entry_above_400
    if 200.0 < entry_price <= 400.0:
        return sl_pts <= cfg.max_sl_pts_200_to_400 + EPS
    if 100.0 <= entry_price <= 200.0:
        return sl_pts <= cfg.max_sl_pts_100_to_200 + EPS
    return True


class StrikeEngine:
    def __init__(self, label, side, prev_ohlc, settings: Settings):
        self.label, self.side, self.cfg = label, side, settings
        self.time = None
        self.bar = None
        self.index = -1
        self.bar_counter = -1

        # 9:15 base candle (never used directly as lower candle)
        self.base_high = None
        self.base_low = None
        self.base_lower_bound = None
        self.base_is_big = False

        # Lower candle reference
        self.day_low = None
        self.low_high = None
        self.low_index = None
        self.low_hammer = False
        self.confirmed = False

        self.trade = None
        self.closed = []
        self.entry_count = 0
        self.cooldown = 0
        self.sl_cooldown_level = None
        self.just_entered = False

    def set_previous_day(self, ohlc):
        """Kept for API compatibility."""
        return

    def _set_lower_candle(self, o: float, h: float, l: float, c: float):
        self.day_low = l
        self.low_high = h
        self.low_index = self.index
        self.low_hammer = is_valid_hammer(o, h, l, c, self.cfg)
        self.confirmed = False

    def update(self, bar, live=False):
        t, o, h, l, c = bar
        self.just_entered = False
        cfg = self.cfg

        if t != self.time:
            self._close_previous_candle()
            self.time = t
            self.index += 1
            self.bar_counter += 1

            if self.bar_counter == 0:
                self.base_high = h
                self.base_low = l
                b_rng = max(cfg.mintick, h - l)
                b_rng_pct = (b_rng / h * 100.0) if h > 0 else 0.0
                self.base_lower_bound = l + b_rng / 3.0
                self.base_is_big = b_rng_pct >= cfg.big_915_min_range_pct - EPS

            if self.entry_count > 0 and self.cooldown > 0:
                self.cooldown -= 1
            elif self.entry_count == 0:
                self.cooldown = 0
                self.sl_cooldown_level = None

        self.bar = bar

        if self.trade:
            self._check_exit(bar, live)

        if self.entry_count > 0 and self.sl_cooldown_level is not None and l <= self.sl_cooldown_level + EPS:
            self.sl_cooldown_level = None

        # Rule 0: 9:15 is base candle; from bar_counter >= 1 track lower candle
        if not self.trade and self.bar_counter >= 1:
            second_big_915_lower = (
                self.bar_counter == 1
                and self.base_is_big
                and self.day_low is None
                and self.base_lower_bound is not None
                and l <= self.base_lower_bound + EPS
            )
            lower_below_base = (
                self.base_low is not None
                and l < self.base_low - EPS
                and (self.day_low is None or l < self.day_low - EPS)
            )
            if second_big_915_lower or lower_below_base:
                self._set_lower_candle(o, h, l, c)

        self._check_entry(t, o, h, l, c)

    def _close_previous_candle(self):
        if self.time is None:
            return
        cfg = self.cfg
        max_bars = 1 if cfg.next_candle_only else cfg.max_wait_candles
        if (
            not self.trade
            and not self.confirmed
            and self.low_index is not None
            and self.index - self.low_index >= max_bars
        ):
            self.confirmed = True
            self.low_high = None
            if self.entry_count == 0:
                self.cooldown = 0
                self.sl_cooldown_level = None

    def _is_lower_level_valid(self, opens_above_lower_high: bool) -> bool:
        cfg = self.cfg
        if not cfg.require_lower_level:
            return True
        if self.day_low is None or self.low_high is None or self.base_low is None:
            return False
        if self.day_low > self.base_low + EPS:
            return False
        if opens_above_lower_high and not cfg.allow_gap_above_lower_high:
            return False
        return True

    def _check_entry(self, t, o, h, l, c):
        cfg = self.cfg
        if cfg.use_entry_cutoff and t > cfg.entry_cutoff_time:
            return
        if (
            self.trade
            or self.confirmed
            or self.day_low is None
            or self.low_high is None
            or self.low_index is None
        ):
            return

        bars_since_low = self.index - self.low_index
        if cfg.next_candle_only:
            if bars_since_low != 1:
                return
        else:
            if not (1 <= bars_since_low <= cfg.max_wait_candles):
                return

        # Rule 4: Strict cooling period skip ONLY on valid lower-wick hammer + immediate next candle above lower candle
        hammer_next_above = (
            self.low_hammer
            and bars_since_low == 1
            and l > self.low_high + EPS
        )
        no_cooldown = (
            self.entry_count == 0
            or (self.cooldown == 0 and self.sl_cooldown_level is None)
            or hammer_next_above
        )
        if not no_cooldown:
            return

        if cfg.require_green and not (c > o):
            return

        opens_above_lower_high = o > self.low_high + EPS
        if not self._is_lower_level_valid(opens_above_lower_high):
            return

        # Rule 3: 50% extension rule above lower candle high
        lc_range = max(0.0, self.low_high - self.day_low)
        half_ext_level = self.low_high + 0.5 * lc_range
        passes_50_pct = (
            not cfg.use_fifty_pct_rule
            or (opens_above_lower_high and cfg.allow_gap_above_lower_high)
            or (h >= half_ext_level - EPS)
        )

        entry_cond = (h > self.low_high + EPS) and passes_50_pct
        if not entry_cond:
            return

        cand_entry = (self.low_high + cfg.mintick) if cfg.entry_at_lower_high else h
        if not (cfg.price_min <= cand_entry <= cfg.price_max):
            return

        # Rule 1: SL strictly below Entry; Rule 2: Price-tier SL point cap
        # Entry and SL are fixed on the trade and never mutated by trailing
        pct_sl = cand_entry * (1.0 - cfg.sl_pct_below_entry / 100.0)
        cand_sl = min(
            cand_entry - cfg.mintick,
            max(self.day_low, pct_sl) if cfg.use_sl_pct_below_entry else self.day_low,
        )
        if not is_entry_allowed_by_price_tier(cand_entry, cand_sl, cfg):
            return

        risk = cand_entry - cand_sl
        if risk <= 0:
            return

        lots = max(1, int(round(cfg.risk_per_trade / risk / cfg.lot_size)))
        qty = lots * cfg.lot_size
        target = cand_entry + cfg.target_amount / qty

        tags = ["MONEY CANDLE"] if self.low_hammer else []
        self.trade = {
            "Strike": self.label,
            "Type": self.side,
            "Mode": "Next Candle Break" if cfg.next_candle_only else "50% Ext / Break",
            "Entry Time": t,
            "Entry": cand_entry,          # Fixed entry price (never changed)
            "SL": cand_sl,                # Fixed SL price (never changed even when trailing)
            "Trail SL": None,             # Separate trailing stop level when trailing is enabled
            "Target": target,
            "Lots": lots,
            "Qty": qty,
            "Tags": ", ".join(tags),
            "max_high": cand_entry,
        }
        self.confirmed = True
        self.entry_count += 1
        self.just_entered = True

    def _close(self, exit_time: str, status: str, exit_price: float):
        trade = self.trade
        if not trade:
            return
        self.closed.append({
            **trade,
            "Exit Time": exit_time,
            "Status": status,
            "P&L (₹)": round((exit_price - trade["Entry"]) * trade["Qty"]),
        })
        self.trade = None

    def _check_exit(self, bar, live):
        t, _, h, l, c = bar
        trade = self.trade
        cfg = self.cfg
        if t == trade["Entry Time"]:
            if not live:
                return
            h = l = c
        trade["max_high"] = max(trade["max_high"], h)

        # Update separate Trail SL if enabled without ever altering fixed Entry or SL
        if cfg.trailing_enabled and trade["Qty"] > 0:
            unrealized_max = (trade["max_high"] - trade["Entry"]) * trade["Qty"]
            if unrealized_max >= cfg.trail_trigger_pnl - EPS:
                locked_sl = trade["Entry"] + (cfg.trail_lock_pnl / trade["Qty"])
                prev_trail = trade["Trail SL"]
                trade["Trail SL"] = locked_sl if prev_trail is None else max(prev_trail, locked_sl)

        if h >= trade["Target"] - EPS:
            self._close(t, "TARGET HIT", trade["Target"])
            self.cooldown = cfg.cooldown_candles
        elif trade["Trail SL"] is not None and l <= trade["Trail SL"] + EPS:
            self._close(t, "TRAIL HIT", trade["Trail SL"])
            self.cooldown = cfg.cooldown_candles
        elif l <= trade["SL"] + EPS:
            move_pct = (trade["max_high"] - trade["Entry"]) / trade["Entry"] * 100.0
            weak_hidden = cfg.auto_hide_weak_entry and (move_pct < cfg.weak_move_pct - EPS)
            self.trade = None
            self.cooldown = 0
            if move_pct >= cfg.weak_move_pct - EPS:
                self.sl_cooldown_level = trade["SL"] * (1.0 - cfg.sl_cooldown_pct / 100.0)
            else:
                self.sl_cooldown_level = None

            if weak_hidden:
                self.entry_count = max(0, self.entry_count - 1)
            else:
                self.closed.append({
                    **trade,
                    "Exit Time": t,
                    "Status": "SL HIT",
                    "P&L (₹)": round((trade["SL"] - trade["Entry"]) * trade["Qty"]),
                })

            if self.base_low is not None and l < self.base_low - EPS and (self.day_low is None or l < self.day_low - EPS):
                self._set_lower_candle(bar[1], h, l, c)
            else:
                self.confirmed = True
                self.low_high = None

    def reject(self):
        self.trade, self.just_entered = None, False
        self.entry_count = max(0, self.entry_count - 1)

    def trades(self, live, price=None):
        rows = list(self.closed)
        if self.trade:
            running = round((price - self.trade["Entry"]) * self.trade["Qty"]) if live and price else 0
            rows.append({
                **self.trade,
                "Exit Time": "-" if live else "EOD Open",
                "Status": "OPEN" if live else "OPEN AT EOD",
                "P&L (₹)": running,
            })
        return [
            {k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items() if k != "max_high"}
            for r in rows
        ]


def step(engines, bars, taken, live=False):
    """Evaluates all strikes that have bars; allows multiple strikes if each meets
    all lower-level and strategy conditions.
    """
    for engine in engines:
        engine.just_entered = False
        if engine.label in bars:
            engine.update(bars[engine.label], live)

    new = sorted((e for e in engines if e.just_entered), key=lambda e: e.trade["Entry"] - e.trade["SL"])
    for engine in new:
        key = (engine.label, engine.side, engine.trade["Entry Time"])
        if key in taken:
            engine.reject()
        else:
            taken.add(key)
