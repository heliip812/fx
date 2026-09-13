#!/usr/bin/env python3
"""What to leave resting tonight.

The London-close ritual in one command, before the Dash screen exists.

    python scripts/tonight.py                          # demo book, synthetic market
    python scripts/tonight.py --db mybook.sqlite       # your own saved book
    python scripts/tonight.py --csv trades.csv         # a book from CSV
    python scripts/tonight.py --pair EURUSD --pair USDJPY
    python scripts/tonight.py --cost-bp 3.0            # your real all-in cost
    python scripts/tonight.py --cap 750000             # override the derived cap

Read the output in this order:
  1. GO / NO-GO  -- the crossover vol. Above it, you are paying more theta over the
     window than the forecast range can earn back, and the ladder is risk control
     rather than monetisation.
  2. The cap     -- derived from your book; you should not have to type it.
  3. The orders  -- limits when long gamma, stops when short. An unfilled limit is
     safe; an unfilled stop IS the loss.
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fxgamma.conventions import G3                                   # noqa: E402
from fxgamma.data import get_provider                                # noqa: E402
from fxgamma.portfolio import overnight as ov                        # noqa: E402
from fxgamma.portfolio.deltacap import format_cap, recommend_cap     # noqa: E402


def _straddle_book(specs, prov, asof):
    """Build an ATM 1M straddle book from `PAIR:MM` strings, for a quick test."""
    from fxgamma.types import Book, OptionPosition
    pairs = [s.split(":")[0].upper() for s in specs]
    mkt = prov.snapshot(pairs, asof)
    expiry = (asof + dt.timedelta(days=30)).date()
    opts = []
    for i, spec in enumerate(specs):
        pair, _, mm = spec.partition(":")
        pair = pair.upper()
        n = float(mm or 10) * 1e6
        k = round(mkt.spot[pair], 4 if "JPY" not in pair else 2)
        opts += [OptionPosition(f"s{i}c", pair, 1, k, expiry, n),
                 OptionPosition(f"s{i}p", pair, -1, k, expiry, n)]
    return Book(options=opts)


def _load_book(args):
    from fxgamma.store import get_store
    if args.csv:
        st = get_store(":memory:")
        st.import_csv(Path(args.csv).read_text())
        return st.load_book()
    if args.db:
        return get_store(args.db).load_book()
    st = get_store(":memory:")
    st.seed_demo_book()
    return st.load_book()


def main() -> int:
    ap = argparse.ArgumentParser(description="Overnight gamma ladder")
    ap.add_argument("--db"); ap.add_argument("--csv")
    ap.add_argument("--pair", action="append", dest="pairs")
    ap.add_argument("--provider", default="synthetic")
    ap.add_argument("--cost-bp", type=float, default=None,
                    help="your real all-in round-trip cost in bp (default: 5bp retail)")
    ap.add_argument("--cap", type=float, default=None,
                    help="override the derived delta cap, in base ccy")
    ap.add_argument("--rungs", type=int, default=4)
    ap.add_argument("--straddle", action="append", default=None, metavar="PAIR:MM",
                    help="quick test book, e.g. --straddle EURUSD:10 for a 10mm ATM "
                         "1M straddle. Repeatable. Ignores --db/--csv.")
    args = ap.parse_args()

    prov0 = get_provider(args.provider)
    now0 = dt.datetime.now(dt.timezone.utc)
    book = (_straddle_book(args.straddle, prov0, now0) if args.straddle
            else _load_book(args))
    pairs = args.pairs or [p for p in G3 if p in book.pairs()] or book.pairs()
    if not pairs:
        print("empty book -- nothing to ladder. Add trades, or run without --db for the demo.")
        return 0

    prov = get_provider(args.provider)
    asof = dt.datetime.now(dt.timezone.utc)
    mkt = prov.snapshot(pairs, asof)
    win = ov.passive_window(asof)

    print(f"\n{'=' * 78}\n  TONIGHT   {win.label}")
    print(f"  book: {len(book.options)} options, {len(book.spots)} spot legs"
          f"   |   market: {args.provider}   |   {asof:%Y-%m-%d %H:%MZ}\n{'=' * 78}")

    for pair in pairs:
        sub = book.filter(pair)
        if not sub.options:
            continue
        print(f"\n----- {pair} " + "-" * 62)
        try:
            xo = ov.crossover_vol(sub, mkt, pair, window=win)
            need = float(xo.get("required_vs_forecast", float("nan")))
            xv, atm = float(xo.get("crossover_vol", float("nan"))), float(xo["atm_now"])
            # `need` is how many times the forecast range tonight must deliver just to
            # pay the window's theta. Below 1.0 the night pays for itself.
            verdict = ("GO     the forecast range covers the theta you pay"
                       if need == need and need <= 1.0 else
                       "NO-GO  you pay more theta than the forecast range earns back")
            head = (f"  crossover vol {xv:.3%}" if xv == xv
                    else "  crossover vol  n/a (no vol makes tonight break even)")
            print(f"{head}  vs marked ATM {atm:.3%}   ->  {verdict}")
            print(f"  tonight must move {need:.2f}x the forecast range to break even"
                  f"   (forecast {xo['sigma_window_pips']:.0f} pips, "
                  f"breakeven {xo['breakeven_move_pips']:.0f} pips)")
        except Exception as exc:                       # never hide why it could not decide
            print(f"  crossover vol: unavailable ({type(exc).__name__}: {exc})")

        cap = recommend_cap(sub, mkt, pair, cost_bp=args.cost_bp)
        print(format_cap(cap))
        rungs = ov.overnight_ladder(sub, mkt, pair, window=win, n_rungs=args.rungs,
                                    cost_bp=args.cost_bp, max_overnight_delta=args.cap)
        if not rungs:
            print("  NO LADDER tonight -- see the reasoning above.")
            continue
        summary = ov.ladder_summary(rungs, sub, mkt, pair, window=win)
        print(ov.format_ladder(rungs, summary))
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
