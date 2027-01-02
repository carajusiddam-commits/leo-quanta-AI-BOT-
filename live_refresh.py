"""live_refresh.py — Silent 1-second background refresh & real-order runner."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from datetime import time as dtime
import threading
import time
from typing import Callable

from dhan_orders import dhan_error, place_real_buy

IST = timezone(timedelta(hours=5, minutes=30))
MARKET_OPEN, MARKET_CLOSE = dtime(9, 15), dtime(15, 30)


def now_ist() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


class LiveRefreshWorker:
    """Runs silently in a daemon thread; UI never flashes during refreshes."""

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
        self.snapshot: dict = {
            "trades": [],
            "view": {},
            "prices": {},
            "updated_at": None,
            "error": "",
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
            now = now_ist()
            minute = now.replace(second=0, microsecond=0)
            live_now = self._is_market_live()

            try:
                cfg = self.get_runtime_cfg()

                # 1. Refresh official 1-min candles at the start of every new minute
                if live_now and minute != done_minute and now.second >= 5:
                    with self.feed._lock:
                        ids_snapshot = list(self.feed.ids.keys())
                    queue = sorted(ids_snapshot, key=self.feed._distance)
                    done_minute = minute

                # 2. Refresh live LTP every ~1 second
                if live_now and time.monotonic() >= next_quote:
                    next_quote = time.monotonic() + 1.05
                    self.feed._update_prices()

                # 3. Pull 1 strike's official closed candles per cycle
                if queue:
                    self.feed._update_candles(queue.pop(0))

                # 4. Evaluate finalized LEO QUANTA rules silently
                view = self.feed.day_view(cfg["timeframe"])
                rules = cfg["rules"]
                trades = self.scan_fn(view, rules)

                # 5. Fire real orders via TrueIP proxy if REAL mode is ON
                if cfg.get("real_trade_on") and live_now:
                    self._dispatch_real_orders(
                        trades,
                        (cfg.get("proxy_url") or "").strip(),
                        bool(cfg.get("use_super_order", True)),
                    )

                with self._lock:
                    self.snapshot["trades"] = trades
                    self.snapshot["view"] = view
                    self.snapshot["prices"] = dict(self.feed.price)
                    self.snapshot["updated_at"] = now
                    self.snapshot["error"] = ""

            except Exception as e:
                with self._lock:
                    self.snapshot["error"] = str(e)

            self._stop.wait(1.0)

    def _dispatch_real_orders(self, trades: list, proxy_url: str, use_super_order: bool):
        for t in trades:
            order_key = (self.scan_date.isoformat(), t.strike, f"{t.entry_time:%H:%M}")
            if t.status != "OPEN":
                continue
            with self._lock:
                already_handled = order_key in self.placed_real_keys
            if already_handled:
                continue

            sec_id = self.feed.ids.get(t.strike)
            if not sec_id:
                with self._lock:
                    self.order_events.append(
                        f"{now_ist():%H:%M:%S} SKIPPED: {t.strike} — missing security_id"
                    )
                continue

            if not proxy_url:
                with self._lock:
                    self.order_events.append(
                        f"{now_ist():%H:%M:%S} BLOCKED: {t.strike} — TrueIP proxy URL is empty"
                    )
                continue

            try:
                corr_id = f"LQ_{t.strike.replace(' ', '')}_{t.entry_time:%H%M}"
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
                    msg = f"{now_ist():%H:%M:%S} SENT: {t.strike} x {t.qty} @ ₹{t.entry:.2f} | ID: {oid}"
                else:
                    with self._lock:
                        self.placed_real_keys.add(order_key)
                    msg = f"{now_ist():%H:%M:%S} REJECTED: {t.strike} — {dhan_error(res)}"
            except Exception as e:
                # Do not add order_key on transient/proxy exceptions so it can retry
                msg = f"{now_ist():%H:%M:%S} ERROR (retry): {t.strike} — {e}"

            with self._lock:
                self.order_events.append(msg)
