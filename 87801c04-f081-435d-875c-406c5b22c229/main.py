"""DATA PROBE -- BACKTEST ONLY, NEVER DEPLOY. Prints the bars Surmount itself has for one morning,
so they can be compared with Alpaca SIP. It holds a token 1% of TECL only so the backtest has a trade.

Lines look like:  P 09:45 SOXL 43.47 v8692981 r3.0 Q1
  close, volume, volume / its 20-bar average, Q1 = meets all three entry rules.
"""

from surmount.base_class import Strategy, TargetAllocation
from surmount.logging import log

DAY = "2026-12-01"
TIMES = ["09:30", "09:35", "09:40", "09:45", "09:50", "09:55", "10:00", "12:40", "12:45"]


class TradingStrategy(Strategy):

    def __init__(self):
        self.tickers = ["TECL", "SOXL", "AGQ", "UCO", "GDXU"]
        self.started = False

    @property
    def interval(self):
        return "5min"

    @property
    def assets(self):
        return self.tickers

    def run(self, data):
        d = data.get("ohlcv")
        if not d:
            return None
        for t in self.tickers:
            bar = d[-1].get(t)
            if not bar:
                continue
            stamp = str(bar.get("date", ""))
            if not stamp.startswith(DAY) or stamp[11:16] not in TIMES:
                continue
            hist = [b[t] for b in d if t in b]
            if len(hist) < 200:
                log(f"P {stamp[11:16]} {t} only {len(hist)} bars")
                continue
            c = [float(x["close"]) for x in hist[-200:]]
            v = [float(x["volume"]) for x in hist[-200:]]
            vwap = sum(a * b for a, b in zip(c[-12:], v[-12:])) / max(sum(v[-12:]), 1.0)
            avg = sum(v[-20:]) / 20.0
            r = v[-1] / avg if avg > 0 else 0.0
            q = int(c[-1] > vwap and c[-1] > sum(c) / 200.0 and r >= 1.8)
            log(f"P {stamp[11:16]} {t} {c[-1]:.2f} v{v[-1]:.0f} r{r:.1f} Q{q}")
        if not self.started:
            self.started = True
            return TargetAllocation({"TECL": 0.01})
        return None