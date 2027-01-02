"""live_refresh.py — Silent 1-second background refresh, Dhan P&L sync & ₹20,000 auto-exit runner."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from datetime import time as dtime
import threading
import time
from typing import Callable

from dhan_orders import (
    dhan_error,
    fetch_dhan_realtime_pnl,
    place_real_buy,
    square_off_all_real_positions,
)

IST = timezone(timedelta(hours=5, minutes=30))
MARKET_OPEN, MARKET_CLOSE = dtime(9, 15), dtime(15, 30)
DAILY_PROFIT_TARGET = 20000.0
MAX_TRADES_PER_DAY = 10


def now_ist() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


class LiveRefreshWorker:
    """Runs silently in a daemon thread every 1.0s; UI never flashes during refreshes."""

    def __init__(
        self,
        feed,
        scan_fn: Callable,
        get_runtime_cfg: Callable[[], dict],
        client_id: str,
        access_token: str,
        scan_date: date,
    ):
        self.feed = feed
        self.scan_fn = scan_fn
        self.get_runtime_cfg = get_runtime_cfg
        self.client_id = client_id
        self.access_token = access_token
        self.scan_date = scan_date

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

        self.placed_real_keys: set[tuple[str, str, str]] = set()
        self.order_events: list[str] = []
        self.daily_cap_hit: bool = False
        self.dhan_live_pnl: float | None = None
        self.snapshot: dict = {
            "trades": [],
            "view": {},
            "prices": {},
            "updated_at": None,
            "error": "",
            "dhan_pnl": None,
            "daily_cap_hit": False,
        }

    def start(self):
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._stop.clear()
                self._thread = threading.Thread(target=self._run, daemon=True)
                self._thread.start()

    def is_alive(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def stop(self):
        self._stop.set()

    def get_snapshot(self) -> dict:
        with self._lock:
            return {
                "trades": list(self.snapshot["trades"]),
                "view": dict(self.snapshot["view"]),
                "prices": dict(self.snapshot["prices"]),
                "updated_at": self.snapshot["updated_at"],
                "error": self.snapshot["error"],
                "order_events": list(self.order_events[-30:]),
                "dhan_pnl": self.snapshot["dhan_pnl"],
                "daily_cap_hit": self.snapshot["daily_cap_hit"],
            }

    def _is_market_live(self) -> bool:
        now = now_ist()
        return (
            self.scan_date == now.date()
            and now.weekday() < 5
            and MARKET_OPEN <= now.time() <= MARKET_CLOSE
        )

    def _run(self):
        queue: list[str] = []
        done_minute = None
        next_quote = 0.0

        while not self._stop.is_set():
            cycle_start = time.monotonic()
            now = now_ist()
            minute = now.replace(second=0, microsecond=0)
            live_now = self._is_market_live()

            try:
                cfg = self.get_runtime_cfg()
                real_active = bool(cfg.get("real_trade_on", False)) and not self.daily_cap_hit
                proxy_url = (cfg.get("proxy_url") or "").strip()

                # 1. Refresh official 1-min candles at the start of every new minute
                if live_now and minute != done_minute and now.second >= 2:
                    with self.feed._lock:
                        ids_snapshot = list(self.feed.ids.keys())
                    queue = sorted(ids_snapshot, key=self.feed._distance)
                    done_minute = minute

                # 2. Refresh live LTP every 1.0 second
                if live_now and time.monotonic() >= next_quote:
                    next_quote = time.monotonic() + 1.0
                    self.feed._update_prices()

                # 3. Pull 1 strike's official closed candles per cycle
                if queue:
                    self.feed._update_candles(queue.pop(0))

                # 4. Evaluate LEO QUANTA rules
                view = self.feed.day_view(cfg["timeframe"])
                rules = cfg["rules"]
                trades = self.scan_fn(view, rules)

                # 5. Real-time Dhan account P&L sync every 1.0s
                synced_pnl = fetch_dhan_realtime_pnl(self.client_id, self.access_token) if live_now else None
                if synced_pnl is not None:
                    self.dhan_live_pnl = synced_pnl

                app_pnl = sum(float(getattr(t, "pnl", 0.0)) for t in trades)
                effective_pnl = synced_pnl if synced_pnl is not None else app_pnl

                # 6. ₹20,000 daily profit target: exit all open real orders & close Real Trade for the day
                if live_now and not self.daily_cap_hit and effective_pnl >= DAILY_PROFIT_TARGET:
                    self.daily_cap_hit = True
                    exit_logs = square_off_all_real_positions(self.client_id, self.access_token, proxy_url)
                    with self._lock:
                        self.order_events.append(
                            f"{now_ist():%H:%M:%S} DAILY CAP ₹{int(DAILY_PROFIT_TARGET)} REACHED (P&L ₹{effective_pnl:,.2f}) — REAL TRADE CLOSED FOR TODAY"
                        )
                        self.order_events.extend(exit_logs)

                # 7. Fire real orders via TrueIP proxy if REAL mode is ON and daily cap not hit
                if real_active and live_now and not self.daily_cap_hit:
                    self._dispatch_real_orders(
                        trades,
                        proxy_url,
                        bool(cfg.get("use_super_order", True)),
                        int(getattr(rules, "max_trades_per_day", MAX_TRADES_PER_DAY)),
                    )

                with self._lock:
                    self.snapshot["trades"] = trades
                    self.snapshot["view"] = view
                    self.snapshot["prices"] = dict(self.feed.price)
                    self.snapshot["updated_at"] = now
                    self.snapshot["error"] = ""
                    self.snapshot["dhan_pnl"] = synced_pnl
                    self.snapshot["daily_cap_hit"] = self.daily_cap_hit

            except Exception as e:
                with self._lock:
                    self.snapshot["error"] = str(e)

            elapsed = time.monotonic() - cycle_start
            self._stop.wait(max(0.05, 1.0 - elapsed))

    def _dispatch_real_orders(self, trades: list, proxy_url: str, use_super_order: bool, max_daily: int = MAX_TRADES_PER_DAY):
        day_str = self.scan_date.isoformat()
        for t in trades:
            order_key = (day_str, t.strike, f"{t.entry_time:%H:%M:%S}")
            if t.status != "OPEN":
                continue
            with self._lock:
                already_handled = order_key in self.placed_real_keys
                day_placed_count = sum(1 for k in self.placed_real_keys if k[0] == day_str)
            if already_handled or day_placed_count >= max_daily:
                continue

            sec_id = self.feed.ids.get(t.strike)
            if not sec_id:
                with self._lock:
                    self.order_events.append(f"{now_ist():%H:%M:%S} SKIPPED: {t.strike} — missing security_id")
                continue

            if not proxy_url:
                with self._lock:
                    self.order_events.append(f"{now_ist():%H:%M:%S} BLOCKED: {t.strike} — TrueIP proxy URL is empty")
                continue

            try:
                placed_at = now_ist()
                corr_id = f"LQ_{t.strike.replace(' ', '')}_{placed_at:%H%M%S}"
                res = place_real_buy(
                    client_id=self.client_id,
                    token=self.access_token,
                    security_id=sec_id,
                    segment=self.feed.segment,
                    qty=t.qty,
                    entry_price=t.entry,
                    sl_price=t.stop,
                    target_price=t.target,
                    proxy_url=proxy_url,
                    use_super_order=use_super_order,
                    correlation_id=corr_id,
                )
                if isinstance(res, dict) and (res.get("orderId") or res.get("status") == "success"):
                    with self._lock:
                        self.placed_real_keys.add(order_key)
                    oid = res.get("orderId", "OK")
                    msg = f"{placed_at:%H:%M:%S} SENT: {t.strike} x {t.qty} @ ₹{t.entry:.2f} (Entry {t.entry_time:%H:%M:%S}) | ID: {oid}"
                else:
                    with self._lock:
                        self.placed_real_keys.add(order_key)
                    msg = f"{placed_at:%H:%M:%S} REJECTED: {t.strike} — {dhan_error(res)}"
            except Exception as e:
                msg = f"{now_ist():%H:%M:%S} ERROR (retry): {t.strike} — {e}"

            with self._lock:
                self.order_events.append(msg)
