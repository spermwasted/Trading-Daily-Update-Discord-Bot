"""Offline tests for Market Desk v6.3.0 — imports bot.py without logging in; all market data is synthetic.

Run from an empty scratch directory (the bot creates its JSON stores in the working directory):
    mkdir -p /tmp/mdtest && cd /tmp/mdtest && python /path/to/repo/tests/test_market_desk.py
Preview PNGs (backtest, correlation, recap) are written to a temp folder that is printed at the end.
"""
import asyncio, importlib.util, math, os, random, sys, tempfile, time, types, contextlib

BOT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bot.py")
spec = importlib.util.spec_from_file_location("botmod", BOT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
ok = 0


def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1


# ── registration
for name in ["backtest", "screener", "sectors", "correlation", "plimit", "pstop", "ptarget", "porders", "pcancel",
             "pstats", "stock", "chart", "palert", "pbuy", "psell", "marketdaily"]:
    c = m.bot.get_command(name)
    check(c is not None, f"command {name} missing")
    check(c.callback.__module__ == "botmod", name)
check(m.bot.get_command("marketdaily recap") is not None, "recap sub missing")
check("backtest" not in m._MD_SKIPPED and "screener" not in m._MD_SKIPPED, f"skipped: {m._MD_SKIPPED}")
check(m.bot.get_command("bt").name == "blacktea", "bt alias must stay with blacktea")
check(m.BOT_CHANGELOG[0]["version"] == m.BOT_VERSION == "6.3.0", "version")


# ── synthetic series
def series(sym="TEST", n=300, start=100.0, drift=0.0008, vol=0.02, seed=1, step=86400, kind="EQUITY"):
    rnd = random.Random(seed)
    t0 = int(time.time()) - n * step
    ts, o, h, l, c, v = [], [], [], [], [], []
    p = start
    for i in range(n):
        op = p
        p = max(0.5, p * math.exp(drift + vol * rnd.gauss(0, 1)))
        ts.append(t0 + i * step); o.append(op); c.append(p)
        h.append(max(op, p) * (1 + abs(rnd.gauss(0, 0.004)))); l.append(min(op, p) * (1 - abs(rnd.gauss(0, 0.004))))
        v.append(1e6 * (1 + rnd.random()))
    return m.MDSeries(symbol=sym, name=sym, currency="USD", exchange="TEST", kind=kind, tz="America/New_York",
                      price=c[-1], prev_close=c[-2], ts=ts, o=o, h=h, l=l, c=c, v=v)


# ── Twelve Data mapping + parsing
check(m.md_td_symbol("BTC-USD") == ("BTC/USD", None), "td btc")
check(m.md_td_symbol("EURUSD=X") == ("EUR/USD", None), "td fx")
check(m.md_td_symbol("^GSPC") == ("SPX", None), "td spx")
check(m.md_td_symbol("GC=F") == ("XAU/USD", None), "td gold")
check(m.md_td_symbol("RELIANCE.NS") == ("RELIANCE", "NSE"), "td nse")
check(m.md_td_symbol("^TNX") is None and m.md_td_symbol("DX-Y.NYB") is None, "td unsupported")
check(m.md_td_symbol("AAPL") == ("AAPL", None), "td plain")
td = {"meta": {"symbol": "AAPL", "interval": "1day", "currency": "USD", "exchange_timezone": "America/New_York",
               "exchange": "NASDAQ", "type": "Common Stock"},
      "values": [{"datetime": "2026-11-13", "open": "10", "high": "12", "low": "9", "close": "11", "volume": "100"},
                 {"datetime": "2026-11-12", "open": "9", "high": "10", "low": "8", "close": "10", "volume": "90"},
                 {"datetime": "bad", "open": "x"}], "status": "ok"}
s = m.md_td_parse(td, "AAPL", "6mo")
check(s.c == [10.0, 11.0] and s.price == 11 and s.prev_close == 10 and s.kind == "EQUITY" and s.source == "Twelve Data", "td parse")
check(abs(s.pct - 10) < 1e-9, "td pct")
cr = {"meta": {"symbol": "BTC/USD", "currency_base": "Bitcoin", "currency_quote": "US Dollar", "type": "Digital Currency",
               "exchange_timezone": "UTC"}, "values": [{"datetime": "2026-11-15 10:00:00", "open": "1", "high": "1", "low": "1", "close": "1"}]}
check(m.md_td_parse(cr, "BTC-USD", "1d").kind == "CRYPTOCURRENCY", "td crypto")
for code, frag in ((429, "rate-limited"), (401, "API key"), (400, "Nothing found")):
    try:
        m.md_td_parse({"code": code, "message": "x", "status": "error"}, "ZZZ", "1d")
        check(False, "td error should raise")
    except m.MarketError as e:
        check(frag in str(e), f"td err {code}: {e}")


# ── md_series fallback: Yahoo fails → Twelve Data used; circuit breaker skips Yahoo afterwards
async def t_fallback():
    calls = {"yahoo": 0, "td": 0}

    async def fake_json(url, params=None, ttl=60):
        calls["yahoo"] += 1
        raise m.MarketError("That service refused the request (private, disabled, or blocked).")

    async def fake_lk(url, *, params=None, headers=None, ttl=300, text=False):
        calls["td"] += 1
        assert headers["Authorization"].startswith("apikey ") and "apikey" not in (params or {})
        return td

    m._md_json, m._lk_get = fake_json, fake_lk
    m._TD_KEY = "test-key"
    m._MD_YH_DOWN["until"] = 0
    m._MD_RESOLVED.clear()
    s1 = await m.md_series("aapl", "6mo")
    check(s1.source == "Twelve Data" and s1.symbol == "AAPL", "fallback used")
    check(calls["yahoo"] == 2 and m._MD_YH_DOWN["until"] > time.time(), f"breaker armed {calls}")
    await m.md_series("msft", "6mo")
    check(calls["yahoo"] == 2, "breaker skips yahoo")
    # no key → old behaviour (error surfaces)
    m._TD_KEY = ""
    m._MD_RESOLVED.clear()
    try:
        await m.md_series("nvda", "6mo")
        check(False, "should fail without key")
    except m.MarketError as e:
        check("refused" in str(e), str(e))

asyncio.run(t_fallback())

# ── indicators / signals
up = series("UP", drift=0.004, vol=0.01, seed=2)
dn = series("DN", drift=-0.004, vol=0.01, seed=3)
check(m.md_analyze(up)["score"] > 0 > m.md_analyze(dn)["score"], "score direction")
tags = m.mx_signal_tags(up)
check(all(len(t) == 3 for t in tags), "tag shape")
# engineered breakout + volume spike
bo = series("BO", n=120, drift=0, vol=0.005, seed=4)
bo.c[-1] = max(bo.h[-21:-1]) * 1.05; bo.h[-1] = bo.c[-1]; bo.v[-1] = 10e6
txt = " ".join(t[1] for t in m.mx_signal_tags(bo))
check("breakout" in txt and "volume" in txt, txt)
# golden cross detection
fast = [None, 1, 1, 1, 3]; slow = [None, 2, 2, 2, 2]
check(m._mx_crossed(fast, slow, 3) == 1 and m._mx_crossed(slow, fast, 3) == -1, "cross")

# ── backtest engine
for strat in m.MX_STRATEGIES:
    st, desc = m.mx_strategy_states(strat, up)
    bt = m.mx_backtest(up, st)
    check(len(bt["equity"]) == len(up.c) and bt["equity"][0] == 1.0, strat)
    check(0 <= bt["exposure"] <= 100 and bt["mdd"] <= 0, strat)
# always-long strategy ≈ buy & hold from bar 1 open, minus one fee
always = [True] * len(up.c)
bt = m.mx_backtest(up, always, fee_pct=0)
check(bt["n_trades"] == 0 and bt["open"] is not None, "always long open trade")
check(abs(bt["equity"][-1] - up.c[-1] / up.o[1]) < 1e-9, "fill at next open")
# never → flat
bt = m.mx_backtest(up, [False] * len(up.c))
check(bt["total"] == 0 and bt["n_trades"] == 0, "flat")
# one round trip: trade return includes 2 fees
sts = [None] * len(up.c); sts[10] = True; sts[20] = False
bt = m.mx_backtest(up, sts, fee_pct=0.1)
exp = (up.o[21] / up.o[11]) * 0.999 * 0.999 - 1
check(bt["n_trades"] == 1 and abs(bt["trades"][0]["ret"] / 100 - exp) < 1e-9, "round trip")
for bad in (("sma", 50, 20), ("rsi", 80, 20), ("nope", None, None)):
    try:
        m.mx_strategy_states(bad[0], up, bad[1], bad[2])
        check(False, f"bad {bad}")
    except m.MarketError:
        ok += 1

# ── correlation
a = series("A", seed=5); b = series("B", seed=5); cser = series("C", seed=9)
mat, n_obs = m.mx_corr_matrix([a, b, cser])
check(abs(mat[0][1] - 1) < 1e-9 and abs(mat[0][2]) < 0.3 and n_obs == len(a.c) - 1, f"corr {mat[0]}")
check(m.mx_pearson([1, 1, 1], [1, 2, 3]) is None, "zero variance")

# ── alerts
check(m.md_parse_alert(["BTC", "rsi", "below", "30"]) == ("BTC", "rsi_below", 30.0), "rsi parse")
check(m.md_parse_alert(["AAPL", "above", "200"]) == ("AAPL", "above", 200.0), "price parse unchanged")
check(m.md_alert_hit({"op": "rsi_below", "target": 30}, 1, 25) and not m.md_alert_hit({"op": "rsi_below", "target": 30}, 1, None), "rsi hit")
check(m.md_alert_hit({"op": "above", "target": 10}, 11), "price hit unchanged")
for bad in (["BTC", "rsi", "sideways", "30"], ["BTC", "rsi", "below", "120"], ["BTC", "rsi", "below"]):
    try:
        m.md_parse_alert(bad)
        check(False, f"bad alert {bad}")
    except m.MarketError:
        ok += 1

# ── paper fills + stats
pf = {"cash": 1000.0, "start": 1000.0, "pos": {}, "realized": 0.0, "trades": [], "created": time.time()}
m.md_exec_buy(pf, "X", m.md_buy_qty("pct", 50, 10, pf["cash"]), 10)
check(pf["pos"]["X"]["qty"] == 50 and pf["cash"] == 500, "buy 50%")
f = m.md_exec_sell(pf, "X", m.md_sell_qty("pct", 100, 12, pf["pos"]["X"]["qty"]), 12, via="target")
check(f["pnl"] == 100 and f["pos"] is None and pf["cash"] == 1100, "sell all")
m.md_exec_buy(pf, "Y", 10, 10)
m.md_exec_sell(pf, "Y", 10, 8)
st = m.mx_paper_stats(pf)
check(st["win_rate"] == 50 and abs(st["profit_factor"] - 5) < 1e-9 and st["auto"] == 1, st)
try:
    m.md_exec_buy(pf, "Z", 1e9, 10)
    check(False, "no cash")
except m.MarketError:
    ok += 1

# ── order triggers
check(m.mx_order_hit({"type": "limit", "side": "BUY", "trigger": 100}, 99), "limit buy")
check(not m.mx_order_hit({"type": "limit", "side": "BUY", "trigger": 100}, 101), "limit buy no")
check(m.mx_order_hit({"type": "limit", "side": "SELL", "trigger": 100}, 101), "limit sell")
check(m.mx_order_hit({"type": "stop", "side": "SELL", "trigger": 100}, 100), "stop")
check(m.mx_order_hit({"type": "target", "side": "SELL", "trigger": 100}, 105), "target")

# ── renderers
png = m.mx_render_backtest(up, m.mx_backtest(up, m.mx_strategy_states("sma", up)[0]), "1y", "SMA crossover")
check(png[:8] == b"\x89PNG\r\n\x1a\n", "bt png")
png2 = m.mx_render_corr(["A", "B", "C"], mat, "test")
check(png2[:4] == b"\x89PNG", "corr png")
OUT = tempfile.mkdtemp(prefix="md_previews_")
open(os.path.join(OUT, "preview_backtest.png"), "wb").write(png)
open(os.path.join(OUT, "preview_corr.png"), "wb").write(png2)


# ── commands end-to-end with a fake context + fake data feed
class FakeCh:
    id = 555

    def permissions_for(self, _):
        return types.SimpleNamespace(send_messages=True, attach_files=True)


class FakeCtx:
    def __init__(self, uid=42):
        self.author = types.SimpleNamespace(id=uid, display_name="tester")
        self.guild = None
        self.channel = FakeCh()
        self.clean_prefix = ","
        self.sent = []

    def typing(self):
        return _ATyping()

    async def send(self, **kw):
        self.sent.append(kw)

    def texts(self):
        out = []
        for kw in self.sent:
            def walk(item):
                for ch in getattr(item, "children", []) or []:
                    yield from walk(ch)
                if hasattr(item, "content"):
                    yield item.content
            for it in kw["view"].children:
                out.extend(walk(it))
        return "\n".join(out)


class _ATyping:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


PRICES = {}


async def fake_series(raw, rng_key="5d"):
    sym = m.md_candidates(raw)[0] if raw.upper() not in PRICES else raw.upper()
    seed = sum(map(ord, sym))
    n = {"1d": 78, "5d": 60, "1mo": 150, "3mo": 64, "6mo": 128, "ytd": 220, "1y": 252, "2y": 104, "5y": 260, "max": 300}[rng_key]
    s = series(sym, n=n, seed=seed, drift=0.001 * ((seed % 7) - 3))
    if sym in PRICES:
        s.price = s.c[-1] = PRICES[sym]
    return s


async def t_commands():
    m.md_series = fake_series
    ctx = FakeCtx()

    async def run(name, *args):
        ctx.sent.clear()
        cmd = m.bot.get_command(name)
        await cmd.callback(ctx, *args)
        return ctx.texts()

    t = await run("backtest", "AAPL", "rsi", "25", "75", "2y")
    check("Backtest" in t and "RSI14 — buy under 25, sell over 75" in t and "file" in ctx.sent[0], t[:200])
    t = await run("screener", "crypto")
    check("Screener · crypto" in t and "BTC" in t, t[:300])
    t = await run("screener", "megacaps", "bullish")
    check("bullish" in t, "screener filter")
    t = await run("sectors", "1w")
    check("Sectors · 1 week" in t and "Tech" in t, t[:200])
    t = await run("correlation", "BTC", "ETH", "SPX", "1y")
    check("Correlation" in t and "Most linked" in t, t[:200])
    ctx.sent.clear(); await m.bot.get_command("stock").callback(ctx, symbol="AAPL"); t = ctx.texts()
    check("via Yahoo" in t, "source footer")

    # paper: buy, then stop + target, then order loop fills the stop, OCO cancels the target
    m._MD["users"].pop("42", None)
    m._MD["orders"].clear()
    await run("pbuy", "AAPL", "$10000")
    pos = m._md_pf(42)["pos"]["AAPL"]
    check(pos["qty"] > 0, "pbuy")
    s_now = await fake_series("AAPL", "1d")
    PRICES["AAPL"] = s_now.price
    t = await run("pstop", "AAPL", str(round(s_now.price * 0.9, 2)))
    check("Order placed" in t and "stop-loss" in t, t)
    t = await run("ptarget", "AAPL", str(round(s_now.price * 1.2, 2)), "50%")
    check("take-profit" in t, t)
    try:
        await run("pstop", "AAPL", str(round(s_now.price * 1.1, 2)))
        check(False, "instant stop must be refused")
    except m.MarketError as e:
        check("fill instantly" in str(e), str(e))
    t = await run("plimit", "buy", "MSFT", "$1000", "@", "1")
    check("limit" in t, t)
    t = await run("porders")
    check(t.count("`#") == 3, t)

    notes = []

    async def fake_notify(uid, cid, embed):
        notes.append(embed)
    m._mx_notify = fake_notify
    PRICES["AAPL"] = s_now.price * 0.85          # crash through the stop
    await m._mx_order_loop.coro()
    check(len(notes) == 1 and "Stop-loss" in notes[0].title and "linked order" in notes[0].description, notes and notes[0].description)
    check("AAPL" not in m._md_pf(42)["pos"] and len(m._mx_my_orders(42)) == 1, "stop filled + OCO")
    t = await run("pstats")
    check("Win rate" in t and "filled by orders" in t, t[:400])
    t = await run("pcancel", "all")
    check("Cancelled **1**" in t, t)

    # alert loop with RSI
    m._MD["alerts"] = [{"id": 999, "uid": 42, "gid": None, "cid": 1, "sym": "ZZZ", "label": "ZZZ", "op": "rsi_below",
                        "target": 99, "ref": 1, "created": time.time()}]
    fired = []

    async def fake_deliver(a, price):
        fired.append(a)
    m._md_deliver_alert = fake_deliver
    await m._md_alert_loop.coro()
    check(len(fired) == 1 and not m._MD["alerts"], "rsi alert fired")

    # daily brief + recap builders
    cfg = m._md_daily_cfg(12345)
    e, png = await m.md_build_brief(cfg)
    names = [f.name for f in e.fields]
    check("Sectors (1D)" in names, names)
    for weekly in (False, True):
        e, png = await m.md_build_recap(cfg, weekly)
        check(png[:4] == b"\x89PNG" and ("Weekly Wrap" in e.title) == weekly, e.title)
        check(any("Watchlist this" in f.name for f in e.fields), [f.name for f in e.fields])
    open(os.path.join(OUT, "preview_recap.png"), "wb").write(png)
    # recap schedule uses the shared due-logic
    cfg.update(channel_id=1, recap=True, recap_time="00:00", tz="UTC", weekdays_only=False, recap_last=None)
    check(m.md_brief_due(m._mx_recap_view(cfg), m.datetime(2026, 11, 16, 1, 0, tzinfo=m.timezone.utc)), "recap due")
    cfg["recap_last"] = "2026-11-16"
    check(not m.md_brief_due(m._mx_recap_view(cfg), m.datetime(2026, 11, 16, 1, 0, tzinfo=m.timezone.utc)), "recap once")

asyncio.run(t_commands())
print(f"ALL OK — {ok} checks · previews in {OUT}")
os._exit(0)
