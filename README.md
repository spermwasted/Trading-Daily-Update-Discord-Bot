# Trading Daily Update Discord Bot

All-in-one Discord bot (`bot.py`, prefix `,`) whose core is the **Market Desk**: live quotes, charts,
technicals, backtests, a signal screener, price/RSI alerts, $100k paper trading with pending orders, and a
scheduled **daily market brief + closing recap** for your server.

## Run

```bash
pip install -r requirements.txt
export MOGGED_BOT_TOKEN="your-discord-bot-token"     # or put it alone in token.txt next to bot.py
export TWELVEDATA_API_KEY="..."                      # optional backup market-data feed (free key at twelvedata.com)
python bot.py
```

| Env var | Purpose |
|---|---|
| `MOGGED_BOT_TOKEN` | Discord bot token (or `token.txt`) |
| `TWELVEDATA_API_KEY` | Backup data feed, used automatically when Yahoo is blocked / rate-limited |
| `MARKET_PROVIDER=twelvedata` | Make Twelve Data the primary feed instead of the backup |
| `ANTHROPIC_API_KEY` | Enables `,ai` chat |

## Market Desk — what's new in v6.3.0 "Market Desk Pro"

| Command | What it does |
|---|---|
| `,backtest <sym> [sma\|ema\|rsi\|macd\|bb\|breakout] [p1 p2] [range]` | Strategy vs buy & hold — equity chart, CAGR, Sharpe, max drawdown, win rate, profit factor. Fills at the next bar's open (no look-ahead), 0.1% fee per fill |
| `,screener [watchlist\|server\|megacaps\|crypto\|etfs\|syms…] [filter]` | Signal scan: oversold/overbought RSI, golden/death cross, MACD crosses, 20-day breakouts, 52-week highs/lows, volume spikes. Filters: `oversold overbought breakout breakdown cross bullish bearish volume high low` |
| `,sectors [1d\|1w\|1m]` | S&P sector heat map (SPDR ETFs) with relative strength vs the S&P 500 |
| `,correlation <syms…> [range]` | Correlation matrix card + most-linked pair and best diversifier |
| `,plimit buy\|sell <sym> <amt> <price>` | Paper limit order |
| `,pstop <sym> <price> [amt]` / `,ptarget <sym> <price> [amt]` | Paper stop-loss / take-profit. When a position closes, its other exit orders are cancelled (OCO) |
| `,porders` · `,pcancel <id\|all>` | List / cancel pending orders (checked every ~2 min, fills DM'd, expire after 30 days) |
| `,pstats [@user]` | Win rate, profit factor, avg win/loss, best/worst trade |
| `,palert <sym> rsi below 30` | RSI alerts (daily RSI14) next to the existing price / % move alerts |
| `,marketdaily recap on 16:15` | End-of-day recap in the brief's channel/timezone; becomes a **Weekly Wrap** on Fridays. `recap now` / `recap weekly` to preview |

The daily brief now also shows sector leaders/laggards and a signal tag per watchlist symbol, and `,stock`
shows which data feed answered.

Existing commands: `,market` `,stock` `,chart` `,technicals` `,compare` `,pivots` `,movers` `,feargreed`
`,marketclock` `,watchlist` `,palert` `,pbuy` `,psell` `,portfolio` `,ptrades` `,pleaderboard`
`,positionsize` `,riskreward` `,pnl` `,compound` `,marketdaily` — see `,help` → Markets & Trading.

## Tests

```bash
mkdir -p /tmp/mdtest && cd /tmp/mdtest && python /path/to/repo/tests/test_market_desk.py
```
Offline (synthetic data, no Discord login). Covers the Twelve Data parser + fallback/circuit breaker,
backtest engine (incl. exact fill/fee math), signals, correlation, RSI alerts, paper fills/orders/OCO,
and the new commands end-to-end with a fake context.

*Not financial advice. Market data may be delayed.*
