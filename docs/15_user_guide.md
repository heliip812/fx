# User Guide

For the trader running the book. `docs/14_how_it_works.md` explains *why* the tool does what it
does; this explains *how to use it*.

There are three ways in, and they are the same engine underneath:

| | Use it for | Needs |
|---|---|---|
| **Live dashboard** (browser) | Greeks, delta cap, tonight's ladder, from any machine | nothing |
| **`scripts/tonight.py`** (CLI) | the London-close ritual in one command | the repo |
| **`python run.py`** (8-page app) | the full tool: surfaces, zones, P&L, backtests | the repo |

---

## 1. First run

```bash
git clone <repo> && cd fx
python3 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py                                          # -> http://127.0.0.1:8050
```

Zero configuration and no network. It starts on a deterministic synthetic market with a demo book,
so every screen has something in it. `python run.py --no-demo` starts empty.

Confirm the install with `pytest` (5,557 tests, offline, about 2.3 minutes).

**It is local on purpose.** Your book is your P&L; it lives in a SQLite file on your machine and
nothing is sent anywhere. There is no hosted version and no account.

---

## 2. The day

**Pre-London (3 minutes).** Open `/data` and paste your vol run into the marks grid — the one
input that most changes the numbers. Then `/` for richness: realised versus implied, RR/BF
z-scores, which pair is cheap. Then `/risk` for the overnight delta you came in with.

**Intraday.** `/risk` is the working screen: the Greek cards, the spot ladder with the
sticky-strike / sticky-delta toggle, the gamma zones, the hedge band. `/gamma-map` for where the
listed market's gamma sits by strike.

**Leaving the desk (6 minutes).** `python scripts/tonight.py`, or the live dashboard. Read the
verdict, check the delta you would wake up holding, place the orders.

**Next morning (3 minutes).** `/pnl`. The number to look at is the **unexplained residual**: under
1% on an ordinary night. If it is larger, the page names the positions responsible. A residual
that grows is the tool telling you something is wrong before it costs you.

---

## 3. Entering your book

**By hand** — `/book`. Per option: side, call/put, strike, expiry, notional (base ccy), premium.
The strike box takes a grammar as well as a number:

| You type | You get |
|---|---|
| `1.1650` | that strike |
| `ATMF` | at-the-money forward |
| `25dc` / `25dp` | 25-delta call / put, in the pair's own delta convention |
| `+50p` / `-50p` | 50 pips above / below spot |
| `101%` | 101% of spot |

On USDJPY, USDCHF, USDCAD and the Scandies, delta-based entry can legitimately return
**"unattainable at this tenor/vol"**: premium-adjusted call delta is bounded, and at 5Y/40 vol the
largest attainable is 0.276, so a "30-delta call" does not exist. That is correct, not a bug.

**By CSV** — `/book` → import. 20 columns, previewed before anything is committed; the spec and two
worked examples are in `docs/02_requirements.md` §3. Exports round-trip.

Deleting a trade is a **soft delete**: last week's P&L does not move retroactively.

---

## 4. Marking the book without OTC access

Everything downstream of a vol mark is only as good as the mark, so the tool badges every number:
`live`, `cached`, `synthetic`, or `user_override`. Synthetic data is never silently substituted for
live, and an unbadged number renders `UNKNOWN`.

Resolution order is **your marks → live → cache → synthetic**. A mark you type is never overwritten
by a data pull.

**Unaffected by having no broker curve** — every Greek, the spot ladder, gamma zones, hedge bands,
pin risk, P&L attribution, the delta cap *at the money*. You typed the trades.

**Affected** — the vol *level*, and anything priced off it. Best free substitutes, in order:

1. **CME FX option settlements** — options on FX futures, publicly settled daily. Real FX vol, not
   a proxy. Your best free mark.
2. **Listed currency-ETF chains** (FXE, FXB, FXY, FXA, FXC, FXF) — a live smile *shape*, but
   American options on an ETF with fee and borrow basis. Good for skew and richness, poor as a level.
3. **CBOE vol indices via FRED** — history for cones and z-scores. ATM only, few pairs.

Or type your own view: badged `user_override`, which is honest, and better than being silently
marked off an ETF.

One caveat that matters for you specifically: the delta cap is vol-mark invariant **only at the
money**. A 6%→12% mark error moves it 1.01× at the money but **3.20× at 4% out**. With wide strikes
the cap is mark-dependent, and the panel says so.

---

## 5. The overnight ladder

```bash
python scripts/tonight.py                        # your saved book
python scripts/tonight.py --straddle EURUSD:10   # a 10mm ATM test book
python scripts/tonight.py --db mybook.sqlite --cost-bp 3.0
python scripts/tonight.py --straddle USDJPY:10 --cap 750000   # override the derived cap
```

Read the output top to bottom:

**The verdict.** The crossover vol is the ATM at which tonight exactly breaks even. Marked vol
below it means the forecast range covers the theta. Above it, you pay more theta than the range
earns back — and the ladder is then **risk control, not monetisation**. It still gives you the
orders, with that stated.

**The cap.** You never type it. It is half the delta you accumulate over one overnight sigma,
derived from your book, and it sets the spacing. Pass `--cap` to override and see what changes.

**The orders.** Long gamma → **limits** (unfilled is safe). Short gamma → **stops** (unfilled *is*
the loss), and there are seven conditions under which the tool refuses an unattended short-gamma
ladder outright, including any top-tier event in the window and any weekend.

**When it refuses.** Below roughly 1mm a leg it reports **no ladder**: the smallest clip you can
deal is a large fraction of the book's whole gamma, so the economics do not work. That is the
honest answer, not a failure.

---

## 6. Numbers only you can set

| Input | Default | Why it matters |
|---|---|---|
| `--cost-bp` | 5bp (retail) | **Owns the answer.** At 1bp the cap buys tail at 0.31 USD of mean per USD of tail; at 5bp it is 2.03. |
| Vol marks | synthetic / ETF | Everything priced sits on this. |
| Mark time and timezone | 17:00 London | Sets the P&L day boundary and the passive window. |
| Session variance profile | modelled default | Every distance, probability and fill count scales with it. Fit it to your own hourly data. |

And one command only you can run:

```bash
python scripts/verify_live_sources.py
```

No live source has ever been verified, because every market-data host was blocked from the build
environment. This gives a pass/fail table per source, distinguishing proxy-blocked from 404 from a
missing series from schema drift.

---

## 7. Things that are deliberately off

Four components were built, measured against controls, and switched off. If you turn one on, know
what the evidence says.

| Component | Why it is off |
|---|---|
| Snapping orders to technical levels | 4 of 80 cells significant after correction, 2 of 80 under the alternative control, zero replication, effects 0.2–0.4 pips |
| Trend-conditional ratchet | the mechanism is real but one night's persistence is unforecastable — regime calls 55% accurate; it is a bet on persistence, not a hedging improvement |
| Forecasting path roughness from daily bars | loses to the Brownian null on 5 of 5 pairs; daily sampling sees 46–63% of true crossings |
| Directional forecasting | never built — a gamma book needs to know how far, not which way |

`docs/10_forecast_evaluation.md` says exactly what to run on your own data and what result would
justify turning snapping on.

---

## 8. If something looks wrong

| Symptom | Likely cause |
|---|---|
| A number reads `UNKNOWN` | it has no provenance — do not trade off it |
| `n/a` on a book-level card | `delta_pct` and `dual_delta` are per-unit and per-strike; they are not additive across a book, so aggregating them is refused rather than faked |
| Unexplained P&L above 1% | the budget holds for \|Δvol\| ≤ 0.5 vol pt, \|ΔS/S\| ≤ 1%, Δt ≤ 3 days; outside that, higher-order terms are real |
| A delta-based strike says "unattainable" | premium-adjusted call delta is bounded — see §3 |
| "No ladder tonight" | the clip floor binds; see §5 |
| A z-score looks too confident | ETF chains have no back-history. It accumulates from your first run, and the UI states how many days exist |

Every ruling, with its evidence, is in `docs/01_architecture.md` (amendments v1.1–v1.9) and
`docs/08_overnight_gamma.md`. Where a figure is a hypothesis rather than a measurement — the
USDJPY overnight carry sign is one — it says so in the sentence that states it.
