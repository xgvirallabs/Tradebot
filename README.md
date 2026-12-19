# tradebot — $100 day-trading bot on Alpaca (paper)

A small, readable day-trading bot: 5-minute breakout strategy, VWAP + EMA
trend filter, ATR stops/targets, 1%-of-equity risk sizing, daily loss cap,
forced flat before the close. Bracket orders keep exits at the broker.

## Files

| File | What it does |
| --- | --- |
| `tradebot/config.py` | settings, all overridable from env |
| `tradebot/indicators.py` | VWAP, EMA, ATR, RSI (causal, no look-ahead) |
| `tradebot/strategy.py` | feature prep + long/short breakout signal, session clock |
| `tradebot/risk.py` | fractional-share sizing, daily loss guard |
| `tradebot/broker.py` | Alpaca wrapper: bars, bracket orders, flatten-all |
| `tradebot/backtest.py` | bar-by-bar simulation, no look-ahead, pessimistic fills |
| `tradebot/evaluate.py` | backtest on real Alpaca history |
| `tradebot/run.py` | the live paper-trading loop |
| `tradebot/selfcheck.py` | offline sanity check, no keys needed |
| `tradebot/news.py` | optional news blackout filter via AnyAPI, fail-open |

Deployment on a Contabo server: see [DEPLOY.md](DEPLOY.md). Every push to
`main` runs the self-check and, once the repo secrets are set, deploys to the
server through GitHub Actions.

## Setup

```bash
cd tradebot
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # paste free paper keys from app.alpaca.markets
set -a && source .env && set +a
```

## Run

```bash
python -m tradebot.selfcheck              # 1. does the code work? (no keys)
python -m tradebot.evaluate --days 60     # 2. what did it do on real history?
python -m tradebot.run                    # 3. paper trade, market hours only
```

Run it on a machine that stays awake during US market hours (a laptop, a
Raspberry Pi, or a GitHub Actions schedule). It does not need to run for exits
to work: stop and target are attached to the entry order as a bracket, and
every order is a DAY order so nothing survives the close.

## Strategy in one paragraph

On each closed 5-minute bar, go long if price is above session VWAP, EMA(9) is
above EMA(21), the bar closes above the highest high of the previous 12 bars,
and volume is more than 1.5x the 12-bar average. Short is the mirror image.
Stop is 1.5 ATR away, target 2.5 ATR (a 1.67R setup). Size so a stop-out costs
1% of equity, capped at 50% of equity per position. Entries only between 09:45
and 15:30 New York; everything flat at 15:52; no new entries after a -3% day.

## About "$100 into $599 per week"

$100 → $599 is +499%. Over five trading days that is **~39% per day,
compounded** — about 8x a year. Over 30 days (~4.3 weeks) it is ~18% per day.

No day-trading strategy reliably does that. What the code above is tuned for is
a good, honest process: ~1.5R targets, ~1% risk, a hard daily stop. On paper
with a 1.67R setup and a 40% win rate, expectancy is +0.07R per trade — a few
dollars a week on a $100 account, not $500. The realistic path to the goal is
either many more trades (which needs a bigger account to clear fees and
minimums) or more leverage, and more leverage is mostly how small accounts get
wiped out.

Two things that make $100 worse than they sound:

- **The 5-minute bars are IEX-only on the free plan** (a few percent of real
  volume). Volume thresholds are computed relative to the same feed, so they
  stay comparable, but the tape is thin.
- **PDT rule**: with a margin account under $25,000 you get 3 day trades per 5
  rolling days. A cash account has no PDT limit but settles T+1 — use a cash
  account, or the bot will get rejected on trade 4. With fractional shares and
  a cash account, keep `MAX_POSITIONS` low.

## What it deliberately does not do

- No leverage, no options, no crypto, no shorting hard-to-borrow names.
- No machine learning, no "AI predicts the market" — there is nothing to
  predict; it reacts to a breakout with a fixed stop.
- No martingale, no averaging down, no revenge trading. Losing days are capped
  and the bot stops.

## Test it before trusting it

`selfcheck` proves the plumbing runs on synthetic bars. `evaluate` runs the
same logic on real history with slippage. Change nothing in `run.py` until
`evaluate` shows a positive expectancy over at least 3–6 months and several
dozen trades — and even then, paper trade it first for a couple of weeks.
