"""
TRIPLE BULLET -- 5 tickers, 3 slots, per-ticker exits.
Updated 2026-09-08. TWO defensive changes from the version that ran
09-02 to 09-08. Neither alters the trading logic.

  1. an unguarded KeyError in the entry path is now guarded
  2. allocations carry EXPLICIT ZEROS, never an empty dict -- Surmount
     engineering's own recommendation, 2026-09-08

    SOXL   35% take profit,  8% trailing stop
    AGQ    30%              12%
    GDXU   25%              12%
    TECL   10%               4%
    UCO     3%               8%

    entry   price > its own 12-bar VWAP
            AND price > its own 200-bar mean
            AND bar volume >= 1.8x its own 20-bar average
            highest relative volume wins ties
            one new position per bar, THREE positions max, 33.33% each

--------------------------------------------------------------------------
CHANGE 2 -- EXPLICIT ZEROS INSTEAD OF AN EMPTY DICT

Surmount engineering, 2026-09-08, unprompted:

    "We have noticed a small discrepancy in investigating this between
     live and backtested data that we are going to be fixing. In order
     to avoid this discrepancy and make the backtester and live strategy
     behave the same, you can have it return explicit zeros instead of
     an empty dict i.e TargetAllocation({t: 0 for t in self.assets})"

The previous version built `alloc = {}` and filled it from open
positions, so going flat submitted `TargetAllocation({})`. **That
happened 18 times in the 12-month log.** Now every ticker is always
named, zeros included.

--------------------------------------------------------------------------
WHAT ELSE THEIR ANSWER CHANGED -- READ BEFORE TOUCHING THE WEIGHTS

`data["holdings"]` IS NOT POSITIONS. It is "the strategy's own last
non-None return value, zero-filled for every asset in assets... target
weights, not positions. Nothing from the broker feeds back."

**So `_observed_weight()` reads back the number this file last SUBMITTED,
not the weight the position has drifted to.** Live, it returns 0.3333
because that is what was sent last time, so the drifted-weight logic
below is a NO-OP and every submission resets all three positions to a
flat 33.33%. That is the trimming the user spotted on 09-01 (a 4.01% UCO
gain producing a 2.60% sell) and the mechanism is now confirmed.

**IT ONLY LOOKS FIXED IN BACKTEST.** The local harness computes holdings
from real share counts, so the strategy submits genuine drifted weights
and the rebalance is harmless. Surmount confirm this exact live/backtest
gap. The "274 of 388 ALLOC lines carry non-33% weights" evidence is a
backtest artifact.

**THE FIX IS NOT IN THIS FILE ON PURPOSE.** Deriving real weights from
prices (a virtual book of shares and cash) would work, but the cost of
the trimming has never been measured against live behaviour. Measure
first: `backtest_surmount.py --holdings-mode echo` now reproduces what
Surmount actually does. Three fixes have already been built in this
project against an unverified model of this platform and all three were
worse than doing nothing.

**AND AMNESIA RECOVERY IS NOW PERMANENTLY IMPOSSIBLE.** `holdings` is
this engine's own memory handed back, so it can never reveal a position
the engine has forgotten. Worse, the snapshot is restored from a database
on restart while `active_positions` is not -- so after a restart it would
fire on every ticker and re-adopt at the wrong basis. It stays out.

--------------------------------------------------------------------------
CHANGE 1 -- AN UNGUARDED KeyError IN THE ENTRY PATH

`hist` is built as [b[t] for b in d if t in b], skipping bars the ticker
is missing from, so a ticker can score off its LAST AVAILABLE bar while
being absent from the CURRENT one. The old code then did:

    "entry_price": d[-1][best]["close"]      # KeyError

Reproduced against the previous file: KeyError: 'SOXL', unhandled. A
ticker is omitted from a bar when it had no trades in that 5-minute
window, which the thin names (AGQ, UCO, GDXU) do far more often than
SOXL or TECL. The exit loop has always guarded for exactly this; the
entry path did not.

The fix walks candidates by descending RVOL and takes the best one
actually present, so a missing ticker costs the next-best name rather
than crashing the run.

Surmount confirm a throw is survivable -- "Repeated when the cycle
throws" -- so this costs a bar, not the engine. Worth guarding anyway.

--------------------------------------------------------------------------
POSITION SIZE: 33.33% TESTED AGAINST 31% AND KEPT. DO NOT REDO THIS.

Three slots at 33.33% is 99.99% of the account, and on 2026-09-08 the
engine opened AGQ and SOXL that both filled at exactly $939.86 -- about
half size -- because the UCO proceeds sold that morning had not settled.
That prompted a full test of a smaller size.

LOCAL HARNESS said cut it. 12 months to 2026-09-01, $5,600, 1 bp:

    size      final $     CAGR    maxDD   Sharpe   orders/yr
    0.3333    $16,698    199.3%   -44.0%   1.95      487
    0.32      $17,014    205.0%   -42.7%   2.01      442
    0.31      $16,987    204.5%   -41.6%   2.04      437
    0.30      $16,926    203.4%   -40.4%   2.07      439
    0.28      $16,770    200.6%   -37.9%   2.14      439

Every row beat the control on all three axes, monotone in drawdown and
Sharpe. It looked decisive.

SURMOUNT SAID THE OPPOSITE, and Surmount is the platform that trades:

                    33.33%      31%
    total return    372.23%   349.69%    -22.5 points
    max drawdown     37.69%    35.86%    -1.83 (better)
    Sharpe             2.59      2.62    +0.03
    Calmar             9.88      9.80    -0.08
    entries             237       237    IDENTICAL

The same 237 entries both times -- only the sizes differed -- so the gap
is purely reduced exposure. On $5,600 that is about $1,263 of forgone
gain to save roughly $475 at the worst drawdown. A bad trade.

WHY THE TWO DISAGREE: the local harness clips a buy to available cash
(`spend = min(delta, cash)`), so at 99.99% invested it starves itself.
Surmount's backtest does not appear to. The cash-starvation effect is a
HARNESS ARTIFACT, and on the platform that matters, less exposure simply
means less money -- this project's most-confirmed law.

AND IT WOULD NOT HAVE HELPED ANYWAY. The 09-08 short fill needed $3,810
of settled cash against $1,887 available. A 7% buffer does not fix a T+1
settlement gap. Reverted to 33.33%.

--------------------------------------------------------------------------
KNOWN, UNMEASURED: 39 SAME-BAR EXIT -> RE-ENTRY EVENTS

The entry loop skips tickers in `active_positions` but NOT tickers in
`exited_tickers`. So a take-profit can fire and the same ticker be
rebought two lines later in the SAME bar, at the same price, with a fresh
entry price and a fresh peak. The 12-month log shows this 39 times --
16% of all entries, mostly UCO and GDXU.

This is structurally the same mechanism as the amnesia-recovery block
that was removed after measuring 372% -> 283%. It is NOT new and it is
present in every backtest this engine has ever produced, so it is not a
regression. But nobody has measured it. Left alone deliberately pending
a controlled A/B.

--------------------------------------------------------------------------
HOW THE EXITS WERE FOUND

Each ticker was tested ALONE -- one ticker, one slot, full size -- so the
only thing varying is its own exit pair against its own price action.
Every earlier attempt changed one ticker's stop while the others competed
for slots and then measured the PORTFOLIO, which measured the reshuffle
rather than the ticker.

Selection is by COMPOUNDED growth across three INDEPENDENT years
(Y1 23/24 x Y2 24/25 x Y3 25/26). NOT ONE TICKER WANTED THE FLAT 25%/12%
default, which had never itself been tested -- it ranked 12th of 30 for
SOXL and 19th of 30 for TECL.

The exits PASSED walk-forward: fitted on Y1+Y2 and traded blind through
Y3 they returned 267.8% against the in-sample 202.5% and a flat default's
51.6%. The ROSTER did not get that test and cannot -- GDXU is in the book
because it did well 2023-26.

GDXU runs 25%/12%, changed 2026-09-01. Every 12% variant beat the old
20/20 on compounded growth and turned both losing years positive. The
deciding evidence was reaction time: in the June 2026 metals crash 20/20
lost 20% in TWO DAYS, 25/12 in six.

CONCENTRATION, the main risk: TECL and SOXL correlate 0.91 and are close
to one instrument; GDXU and AGQ are both metals.

NO REGIME AWARENESS. The longest lookback is 200 five-minute bars, about
2.6 trading days. The off-switch is manual and deliberate.
"""

from surmount.base_class import Strategy, TargetAllocation
from surmount.logging import log
import pandas as pd
import numpy as np


class TradingStrategy(Strategy):

    def __init__(self):
        self.tickers = ["TECL", "SOXL", "AGQ", "UCO", "GDXU"]

        # 33.33%. A smaller size was tested end to end on 2026-09-08 and
        # REJECTED -- it cost 22.5 points of return on Surmount to save
        # 1.8 points of drawdown. See the docstring before changing it.
        self.allocation_size = 0.3333
        self.max_positions = 3
        self.vwap_len = 12            # bars, = 1 hour
        self.rvol_threshold = 1.8

        # --- EXITS, PER TICKER -------------------------------------
        #   ticker   TP / stop   3yr growth   worst yr   worst DD
        #   SOXL      35% /  8%     11.47x      +64.7%     -54.9%
        #   AGQ       30% / 12%      4.22x      +28.1%     -61.3%
        #   GDXU      25% / 12%   (changed 2026-09-01, see docstring)
        #   TECL      10% /  4%      3.87x      +48.4%     -41.0%   (edge)
        #   UCO        3% /  8%      1.83x       +6.5%     -37.5%   (edge)
        #
        # TECL and UCO winners sit on a grid EDGE, so those two are floors
        # rather than peaks and may improve further outside the range.
        self.take_profits = {
            "TECL": 0.10,
            "SOXL": 0.35,
            "AGQ":  0.30,
            "UCO":  0.03,
            "GDXU": 0.25,
        }
        self.trailing_stops = {
            "TECL": 0.04,
            "SOXL": 0.08,
            "AGQ":  0.12,
            "UCO":  0.08,
            "GDXU": 0.12,
        }
        # fallback for any ticker missing from the dicts above
        self.take_profit_pct = 0.25
        self.trailing_stop_pct = 0.12

        # {"TICKER": {"entry_price": X, "peak_price": Y, "weight": W}}
        self.active_positions = {}
        self.exited_tickers = []

    @property
    def interval(self):
        return "5min"

    @property
    def assets(self):
        return self.tickers

    def take_profit_for(self, ticker):
        return self.take_profits.get(ticker, self.take_profit_pct)

    def trailing_stop_for(self, ticker):
        return self.trailing_stops.get(ticker, self.trailing_stop_pct)

    def get_conviction_score(self, history):
        if len(history) < 200:
            return 0
        df = pd.DataFrame(history)

        recent_df = df.tail(self.vwap_len)
        vwap = (recent_df["close"] * recent_df["volume"]).sum() / recent_df["volume"].sum()
        current_price = df["close"].iloc[-1]

        avg_vol = df["volume"].tail(20).mean()
        rvol = df["volume"].iloc[-1] / avg_vol if avg_vol > 0 else 0

        sma_macro = df["close"].tail(200).mean()

        if current_price > vwap and current_price > sma_macro and rvol >= self.rvol_threshold:
            return rvol
        return 0

    def _observed_weight(self, ticker, holdings):
        """The weight the platform reports for this ticker, or None.

        NOTE 2026-09-08: on Surmount LIVE this returns the weight this
        strategy last SUBMITTED, not the weight the position has drifted
        to. See the docstring. Kept because it is correct in backtest and
        harmless live, but it is not doing the job it was written for.
        """
        if not holdings:
            return None
        raw = holdings.get(ticker, None)
        if raw is None:
            return None
        try:
            w = float(raw)
        except (TypeError, ValueError):
            return None
        return w if 0.0 < w <= 1.0 else None

    def run(self, data):
        d = data.get("ohlcv")
        if not d:
            return None

        # --- DATA SCRUBBER -----------------------------------------
        # If the platform ever returns lowercase keys, holdings.get("TECL")
        # returns None and _observed_weight silently fails. One line of
        # insurance; it fails QUIETLY otherwise.
        raw_holdings = data.get("holdings", {}) or {}
        holdings = {str(k).upper(): v for k, v in raw_holdings.items()}
        self.exited_tickers = []
        state_changed = False
        newly_entered = set()

        # --- bookkeeping only: record real weights, place no trades ---
        for t in self.active_positions:
            observed = self._observed_weight(t, holdings)
            if observed is not None:
                self.active_positions[t]["weight"] = observed

        # --- 1. manage what is held --------------------------------
        for t, m in list(self.active_positions.items()):
            bar = d[-1].get(t)
            if not bar:
                continue
            cp = bar["close"]

            if cp > m["peak_price"]:
                self.active_positions[t]["peak_price"] = cp

            tp = self.take_profit_for(t)
            if cp >= m["entry_price"] * (1 + tp):
                log(f"TAKE PROFIT ({tp:.0%}): {t} exit at {cp}.")
                self.exited_tickers.append(t)
                del self.active_positions[t]
                state_changed = True
                continue

            st = self.trailing_stop_for(t)
            if cp <= m["peak_price"] * (1 - st):
                log(f"SWING STOP ({st:.0%}): {t} exit at {cp}.")
                self.exited_tickers.append(t)
                del self.active_positions[t]
                state_changed = True
                continue

        # --- 2. pick at most one new position ----------------------
        if len(self.active_positions) < self.max_positions:
            scores = {}
            for t in self.tickers:
                if t in self.active_positions:
                    continue
                hist = [b[t] for b in d if t in b]
                if hist:
                    sc = self.get_conviction_score(hist)
                    if sc > 0:
                        scores[t] = sc

            # CHANGE 1. `hist` skips bars a ticker is missing from, so a
            # ticker can score off its last available bar while being
            # ABSENT from the current one. The old code reached straight
            # into d[-1][best] and raised KeyError. Take the best
            # candidate actually present instead.
            best = None
            for cand in sorted(scores, key=scores.get, reverse=True):
                cbar = d[-1].get(cand)
                if cbar and cbar.get("close"):
                    best = cand
                    break

            if best is not None:
                cp = d[-1][best]["close"]
                self.active_positions[best] = {
                    "entry_price": cp,
                    "peak_price": cp,
                    "weight": self.allocation_size,
                }
                newly_entered.add(best)
                state_changed = True
                log(f"SWING ENTRY ({self.allocation_size:.0%}): {best} | RVOL: {scores[best]:.2f}")

        # --- 3. submit the book ------------------------------------
        if state_changed:
            # CHANGE 2. EXPLICIT ZEROS, never an empty dict. Surmount
            # engineering 2026-09-08: returning explicit zeros instead of
            # an empty dict avoids a live/backtest discrepancy they have
            # found and are fixing. The previous version submitted
            # TargetAllocation({}) every time the book went flat -- 18
            # times in the 12-month log.
            alloc = {t: 0.0 for t in self.tickers}
            for t, m in self.active_positions.items():
                alloc[t] = (self.allocation_size if t in newly_entered
                            else m.get("weight", self.allocation_size))
            total = sum(alloc.values())
            if total > 1.0:
                alloc = {t: w / total for t, w in alloc.items()}
            held = ", ".join(f"{t} {w:.1%}" for t, w in alloc.items() if w > 0)
            log("ALLOC: " + (held if held else "FLAT (all zero)"))
            return TargetAllocation(alloc)

        return None