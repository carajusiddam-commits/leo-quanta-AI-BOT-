"""Dhan data: one full load per day, then a light refresh every second in live market."""
import time
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

from strategy import StrikeEngine, step

IST = timezone(timedelta(hours=5, minutes=30))
SCRIP_URL = "https://images.dhan.co/api-data/api-scrip-master.csv"


def now_ist() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


def minutes_of(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:])


def hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


@st.cache_data(ttl=3600, show_spinner=False)
def load_scrip_master() -> pd.DataFrame:
    return pd.read_csv(SCRIP_URL, low_memory=False)


def option_instruments(scrip, index, day):
    exch = "NSE" if index == "NIFTY" else "BSE"
    sub = scrip[(scrip["SEM_EXM_EXCH_ID"] == exch) & (scrip["SEM_INSTRUMENT_NAME"] == "OPTIDX")
                & scrip["SEM_TRADING_SYMBOL"].str.startswith(f"{index}-", na=False)].copy()
    sub["EXPIRY_DT"] = pd.to_datetime(sub["SEM_EXPIRY_DATE"], errors="coerce").dt.date
    sub = sub[sub["EXPIRY_DT"] >= day]
    expiry = sub["EXPIRY_DT"].min()
    sub = sub[sub["EXPIRY_DT"] == expiry].copy()
    sub["STRIKE"] = pd.to_numeric(sub["SEM_STRIKE_PRICE"], errors="coerce")
    return sub, expiry


def _call(fn, **kwargs):
    """Dhan data APIs allow 5 requests a second; stay just under and retry once."""
    for attempt in (1, 2):
        time.sleep(0.22)
        res = fn(**kwargs)
        if isinstance(res, dict) and res.get("status") == "success":
            return res.get("data") or {}
        time.sleep(1.0)
    remarks = res.get("remarks") if isinstance(res, dict) else res
    raise RuntimeError(f"Dhan: {remarks}")


def minute_bars(dhan, security_id, segment, instrument, day) -> dict:
    """{"HH:MM": [open, high, low, close]} for one day."""
    data = _call(dhan.intraday_minute_data, security_id=str(security_id), exchange_segment=segment,
                 instrument_type=instrument, from_date=str(day), to_date=str(day + timedelta(days=1)))
    bars = {}
    for ts, o, h, l, c in zip(data.get("timestamp", []), data.get("open", []), data.get("high", []),
                              data.get("low", []), data.get("close", [])):
        dt = datetime.fromtimestamp(ts, IST)
        if dt.date() == day and "09:15" <= dt.strftime("%H:%M") <= "15:29":
            bars[dt.strftime("%H:%M")] = [float(o), float(h), float(l), float(c)]
    return bars


def previous_day_ohlc(dhan, security_id, segment, day):
    # Dhan's to_date is NOT included, so to_date = scan day gives the real previous day.
    try:
        data = _call(dhan.historical_daily_data, security_id=str(security_id), exchange_segment=segment,
                     instrument_type="OPTIDX", from_date=str(day - timedelta(days=10)), to_date=str(day))
        return float(data["high"][-1]), float(data["low"][-1]), float(data["close"][-1])
    except (RuntimeError, KeyError, IndexError):
        return None


def resample(minute: dict, tf: int) -> dict:
    """Join 1-minute candles into tf-minute candles, counted from 9:15."""
    out = {}
    for t in sorted(minute):
        o, h, l, c = minute[t]
        start = minutes_of("09:15")
        key = hhmm(start + (minutes_of(t) - start) // tf * tf)
        if key not in out:
            out[key] = (key, o, h, l, c)
        else:
            _, o0, h0, l0, _ = out[key]
            out[key] = (key, o0, max(h0, h), min(l0, l), c)
    return out


class DayScan:
    """Keeps the day's candles and strategy state, so each refresh only handles the last candle.

    Every strike around the index is followed all day. The price range is checked at
    entry time (strategy.py), so a strike that moves into the range later is not missed.
    """

    def __init__(self, dhan, scrip, index, day, settings, tf, each_side):
        self.tf, self.day, self.settings = tf, day, settings
        self.segment = "NSE_FNO" if index == "NIFTY" else "BSE_FNO"
        strike_step = 50 if index == "NIFTY" else 100
        options, self.expiry = option_instruments(scrip, index, day)
        spot = minute_bars(dhan, "13" if index == "NIFTY" else "51", "IDX_I", "INDEX", day)
        if not spot:
            raise RuntimeError("No index candles for this date (holiday, or market data not ready yet).")
        centre = int(round(spot[min(spot)][0] / strike_step) * strike_step)

        self.minute, self.engines, self.info, self.price = {}, [], {}, {}
        self.failed, self.checked, self.has_pivots = [], {"CE": 0, "PE": 0}, set()
        for strike in range(centre - each_side * strike_step, centre + (each_side + 1) * strike_step, strike_step):
            for side in ("CE", "PE"):
                match = options[(options["STRIKE"] == float(strike)) & (options["SEM_OPTION_TYPE"] == side)]
                if match.empty:
                    continue
                sec_id, label = str(match.iloc[0]["SEM_SMST_SECURITY_ID"]), f"{index} {strike} {side}"
                try:
                    bars = minute_bars(dhan, sec_id, self.segment, "OPTIDX", day)
                except RuntimeError as e:
                    self.failed.append(f"{label}: {e}")
                    continue
                self.checked[side] += 1
                self.minute[label] = bars
                self.info[label] = {"id": sec_id, "side": side,
                                    "open": bars[min(bars)][0] if bars else 0.0}
                self.price[label] = bars[max(bars)][3] if bars else 0.0
                engine = StrikeEngine(label, side, None, settings)
                self.engines.append(engine)
                if any(self.near(b[2], b[1]) for b in bars.values()):
                    self._load_pivots(dhan, engine)
        self.taken, self.done, self.backlog = set(), "", []
        self.fetched_candle = self.candle_of(now_ist())
        self.updated_at, self.error, self.last_poll = now_ist(), "", 0.0

    def candle_of(self, now):
        """Start time of the candle that is running at `now`."""
        start = minutes_of("09:15")
        return hhmm(start + (now.hour * 60 + now.minute - start) // self.tf * self.tf)

    def near(self, low, high):
        """Is a low-high price span close to the wanted price range?"""
        return low <= self.settings.price_max * 1.15 and high >= self.settings.price_min * 0.8

    def _load_pivots(self, dhan, engine):
        ohlc = previous_day_ohlc(dhan, self.info[engine.label]["id"], self.segment, self.day)
        engine.set_previous_day(ohlc)
        self.has_pivots.add(engine.label)

    def _official_candles(self, dhan, label, minute):
        try:
            fresh = minute_bars(dhan, self.info[label]["id"], self.segment, "OPTIDX", self.day)
        except RuntimeError as e:
            self.error = f"{label}: {e}"
            return
        for t, bar in fresh.items():
            old = self.minute[label].get(t)
            if t == minute and old:  # running candle: keep the widest high and low seen
                bar = [bar[0], max(bar[1], old[1]), min(bar[2], old[2]), old[3]]
            self.minute[label][t] = bar

    def advance(self, live, now=None):
        """Finalise closed candles once; re-read only the forming candle."""
        candles = {label: resample(bars, self.tf) for label, bars in self.minute.items()}
        current = ""
        if live:
            current = self.candle_of(now or now_ist())
        times = sorted({t for c in candles.values() for t in c if t > self.done})
        for t in times:
            forming = live and t >= current
            step(self.engines, {label: c[t] for label, c in candles.items() if t in c}, self.taken, live=forming)
            if not forming:
                self.done = t

    def refresh_live(self, dhan, now=None):
        """Called every second. One price request for all strikes, plus candle corrections."""
        now = now or now_ist()
        minute = now.strftime("%H:%M")
        candle = self.candle_of(now)
        if now.second < 2 and candle != self.fetched_candle:
            return  # give Dhan two seconds to publish the closed candle
        self.error = ""
        if candle != self.fetched_candle:
            # a candle just closed: official data for strikes in or next to the range first, the rest a few at a time
            low, high = self.settings.price_min * 0.9, self.settings.price_max * 1.05
            watched = [e.label for e in self.engines if e.trade or low <= self.price.get(e.label, 0) <= high]
            for label in watched:
                self._official_candles(dhan, label, minute)
            self.backlog = [label for label in self.info if label not in watched]
            self.fetched_candle = candle
        else:
            for label in self.backlog[:2]:
                self._official_candles(dhan, label, minute)
            self.backlog = self.backlog[2:]

        if self.info and time.monotonic() - self.last_poll >= 0.9:  # Dhan allows 1 price request a second
            self.last_poll = time.monotonic()
            res = dhan.ticker_data({self.segment: [int(i["id"]) for i in self.info.values()]})
            if not (isinstance(res, dict) and res.get("status") == "success"):
                self.error = f"Live price: {res.get('remarks') if isinstance(res, dict) else res}"
            else:
                data = res.get("data") or {}
                quotes = data.get("data", data).get(self.segment, {})
                for engine in self.engines:
                    label = engine.label
                    ltp = float((quotes.get(self.info[label]["id"]) or {}).get("last_price") or 0)
                    if ltp <= 0 or not "09:15" <= minute <= "15:29":
                        continue
                    self.price[label] = ltp
                    bar = self.minute[label].get(minute)
                    self.minute[label][minute] = ([bar[0], max(bar[1], ltp), min(bar[2], ltp), ltp]
                                                  if bar else [ltp, ltp, ltp, ltp])
                    if label not in self.has_pivots and self.near(ltp, ltp):
                        self._load_pivots(dhan, engine)
                self.updated_at = now
        self.advance(True, now)

    def trades(self, live):
        rows = [r for e in self.engines for r in e.trades(live, self.price.get(e.label))]
        return sorted(rows, key=lambda r: (r["Entry Time"], r["Strike"]))
