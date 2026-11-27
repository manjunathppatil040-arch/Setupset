import sys
from pathlib import Path
root = Path(__file__).resolve().parent.parent
# read part1
p1 = (root / 'tools' / '_dash_part1.txt').read_text(encoding='utf-8')

rest = r'''

# ---------------------------------------------------------------------------
# API handlers
# ---------------------------------------------------------------------------

def api_market_overview():
    with _scan_lock:
        cache = dict(_scan_cache)
    try:
        btc = binance_adapter.fetch_live_klines("BTCUSDT", "5m", 2, "spot")
        eth = binance_adapter.fetch_live_klines("ETHUSDT", "5m", 2, "spot")
        btc_p = btc.get("last_price")
        eth_p = eth.get("last_price")
    except Exception:
        btc_p = eth_p = None
    vol = "UNKNOWN"
    try:
        from src.features import technical as ta
        import pandas as pd
        btc_candles = binance_adapter.fetch_live_klines("BTCUSDT", "1h", 60, "spot").get("candles", [])
        df = pd.DataFrame([c for c in btc_candles if c.get("is_closed", True)])
        if len(df) > 20:
            atr = ta.atr(df["high"].astype(float), df["low"].astype(float), df["close"].astype(float))
            atr_pct = float(atr.iloc[-1] / df["close"].astype(float).iloc[-1])
            vol = "HIGH" if atr_pct > 0.02 else "MEDIUM" if atr_pct > 0.008 else "LOW"
    except Exception:
        pass
    overall = "NEUTRAL"
    if cache["bullish"] > cache["bearish"] * 1.2: overall = "BULLISH"
    elif cache["bearish"] > cache["bullish"] * 1.2: overall = "BEARISH"
    return {
        "btc_price": btc_p, "eth_price": eth_p,
        "overall_direction": overall,
        "total_eligible_coins": cache.get("eligible", 0),
        "coins_scanned": cache.get("scanned", 0),
        "bullish": cache.get("bullish", 0),
        "bearish": cache.get("bearish", 0),
        "neutral": cache.get("neutral", 0),
        "market_volatility": vol,
        "feed_status": cache.get("feed_status", "UNKNOWN"),
        "last_update": cache.get("last_scan_at"),
        "last_error": cache.get("last_error"),
        "scanning": cache.get("scanning", False),
        "source": cache.get("source"),
        "correlation_warnings": cache.get("correlation_warnings", []),
    }


def api_setups(qs):
    sort_by = qs.get("sort", ["strongest"])[0]
    direction = qs.get("direction", [None])[0]
    symbol = qs.get("symbol", [None])[0]
    strategy = qs.get("strategy", [None])[0]
    timeframe = qs.get("timeframe", [None])[0]
    status = qs.get("status", [None])[0]
    limit = int(qs.get("limit", ["100"])[0])
    rows = scanner_engine.get_all_strategy_setups(
        sort_by=sort_by, symbol=symbol, direction=direction,
        strategy=strategy, timeframe=timeframe, status=status, limit=limit,
    )
    now = datetime.now(timezone.utc)
    for r in rows:
        try:
            created = datetime.fromisoformat(str(r.get("created_at")).replace("Z", "+00:00"))
            r["setup_age_minutes"] = round((now - created).total_seconds() / 60, 1)
        except Exception:
            r["setup_age_minutes"] = None
        # only expose calibrated probability if present and validated flag; never fabricate
        if not r.get("calibrated_probability"):
            r["estimated_probability"] = None
            r["probability_note"] = "Not displayed: probability not calibrated/validated."
        else:
            r["estimated_probability"] = r["calibrated_probability"]
    return {"setups": rows, "count": len(rows)}


def api_setup_detail(setup_id: str):
    import sqlite3
    conn = sqlite3.connect(str(scanner_engine.db_path))
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM strategy_setups WHERE setup_id=?", (setup_id,)).fetchone()
    conn.close()
    if not row:
        return {"error": "not_found"}
    s = dict(row)
    for k in ("explanation", "invalidation", "risks", "conflicts"):
        try: s[k] = json.loads(s.get(k) or "[]")
        except Exception: pass
    sym, tf = s["symbol"], s["timeframe"]
    try:
        feed = binance_adapter.fetch_live_klines(sym, tf, 120, "spot")
        candles = feed.get("candles", [])
        s["live_price"] = feed.get("last_price")
        s["chart_candles"] = candles[-120:]
    except Exception:
        s["live_price"] = None
        s["chart_candles"] = []
    s["events"] = lifecycle_monitor.get_events(setup_id)
    try:
        import pandas as pd
        from src.features import technical as ta
        df = pd.DataFrame([c for c in s.get("chart_candles", []) if c.get("is_closed", True)])
        if len(df) >= 50:
            close = df["close"].astype(float); high = df["high"].astype(float); low = df["low"].astype(float)
            macd_line, sig, hist = ta.macd(close)
            s["indicators"] = {
                "rsi": round(float(ta.rsi(close, 14).iloc[-1]), 2),
                "ema9": round(float(ta.ema(close, 9).iloc[-1]), 6),
                "ema21": round(float(ta.ema(close, 21).iloc[-1]), 6),
                "ema50": round(float(ta.ema(close, 50).iloc[-1]), 6),
                "atr": round(float(ta.atr(high, low, close, 14).iloc[-1]), 6),
                "macd_hist": round(float(hist.iloc[-1]), 6),
            }
            avg20 = float(df["volume"].astype(float).rolling(20).mean().iloc[-1])
            s["volume_analysis"] = {"last_volume": float(df["volume"].iloc[-1]), "avg_volume_20": avg20,
                                    "volume_ratio": round(float(df["volume"].iloc[-1]) / avg20, 2) if avg20 else None}
            s["trend_confirmation"] = "BULLISH" if close.iloc[-1] > ta.ema(close,21).iloc[-1] > ta.ema(close,50).iloc[-1] else (
                "BEARISH" if close.iloc[-1] < ta.ema(close,21).iloc[-1] < ta.ema(close,50).iloc[-1] else "NEUTRAL")
            s["market_structure"] = {"recent_high": float(high.iloc[-20:].max()), "recent_low": float(low.iloc[-20:].min())}
    except Exception:
        pass
    try:
        s["risk_sizing"] = risk_manager.size_position(s["entry_price"], s["stop_loss"], s["direction"], atr=s.get("atr_at_creation"))
    except Exception:
        pass
    s["unusual_activity"] = detect_unusual_activity(s.get("chart_candles", []))
    s["performance_class"] = "PAPER"
    return s


def api_coin_scanner(qs):
    query = qs.get("q", [""])[0].strip().upper()
    limit = int(qs.get("limit", ["100"])[0])
    disc = discover_pairs("spot", adapter=binance_adapter)
    eligible = disc.get("eligible", [])
    if query:
        eligible = [e for e in eligible if query in e["symbol"] or query in e["base"]]
    eligible = eligible[:limit]
    wl = {w["symbol"]: w for w in get_watchlist()}
    for e in eligible:
        w = wl.get(e["symbol"])
        e["watchlist_enabled"] = bool(w["enabled"]) if w else False
        e["in_watchlist"] = w is not None
    with _scan_lock:
        cache = dict(_scan_cache)
    best = {}
    for s in cache.get("setups", []):
        sym = s.get("symbol")
        if sym not in best or float(s.get("quality_score", 0)) > float(best[sym].get("quality_score", 0)):
            best[sym] = s
    for e in eligible:
        b = best.get(e["symbol"])
        e["strongest_setup"] = {"quality_score": b.get("quality_score"), "direction": b.get("direction"), "strategy": b.get("strategy")} if b else None
    return {"pairs": eligible, "total_eligible": len(disc.get("eligible", [])), "total_rejected": len(disc.get("rejected", [])),
            "stale": disc.get("stale", False), "source": disc.get("source"), "last_scan_at": cache.get("last_scan_at"), "scanning": cache.get("scanning", False)}


def api_performance():
    return full_performance(scanner_engine.db_path)


def api_notifications(qs):
    limit = int(qs.get("limit", ["50"])[0])
    return {"notifications": notification_service.list_notifications(limit=limit), "config": notification_service.config()}


def api_watchlist():
    wl = get_watchlist()
    return {"watchlist": wl}


# ---------------------------------------------------------------------------
# HTML (clean trading terminal - no dataset/model/testing panels)
# ---------------------------------------------------------------------------
HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>CryptoPilot AI — Quantitative Terminal</title>
<style>
:root{--bg:#0b1220;--card:#121a2b;--card2:#182338;--text:#e5eefb;--muted:#93a4bf;--green:#22c55e;--red:#ef4444;--blue:#38bdf8;--amber:#f59e0b;--border:#24324d}
*{box-sizing:border-box;margin:0;padding:0;font-family:Inter,Segoe UI,system-ui,sans-serif}
body{background:var(--bg);color:var(--text);padding:16px}
.header{display:flex;justify-content:space-between;align-items:center;padding:16px 20px;background:linear-gradient(135deg,#121a2b,#0f172a);border:1px solid var(--border);border-radius:14px;margin-bottom:14px}
.header h1{font-size:1.5rem;color:#7dd3fc;letter-spacing:.5px}.sub{color:var(--muted);font-size:.82rem}
.badge{padding:4px 10px;border-radius:999px;font-size:.72rem;font-weight:700;border:1px solid var(--border);background:#0b1220}
.badge.ok{color:var(--green)}.badge.bad{color:var(--red)}.badge.warn{color:var(--amber)}
.nav{display:flex;gap:8px;margin-bottom:14px;flex-wrap:wrap}
.nav button{background:var(--card);color:var(--text);border:1px solid var(--border);padding:10px 14px;border-radius:10px;cursor:pointer;font-weight:600}
.nav button.active{background:#1d4ed8;border-color:#3b82f6}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin-bottom:14px}
.card{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:14px}
.card .label{font-size:.72rem;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
.card .value{font-size:1.35rem;font-weight:700;margin-top:4px}
.green{color:var(--green)}.red{color:var(--red)}.blue{color:var(--blue)}.amber{color:var(--amber)}
.section{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:14px;margin-bottom:14px}
.section h2{font-size:1rem;margin-bottom:10px;color:#bae6fd}
table{width:100%;border-collapse:collapse;font-size:.82rem}
th,td{padding:9px 8px;border-bottom:1px solid #1f2d45;text-align:left;vertical-align:top}
th{color:var(--muted);font-size:.72rem;text-transform:uppercase;letter-spacing:.03em}
tr:hover td{background:#17233a}
.pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:.7rem;font-weight:700}
.pill.long{background:rgba(34,197,94,.15);color:var(--green)}.pill.short{background:rgba(239,68,68,.15);color:var(--red)}
.controls{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}
.controls select,.controls input{background:#0b1220;color:var(--text);border:1px solid var(--border);padding:8px 10px;border-radius:8px}
.btn{background:#2563eb;color:#fff;border:none;padding:8px 12px;border-radius:8px;cursor:pointer;font-weight:600}.btn:hover{filter:brightness(1.1)}
.btn.sm{padding:5px 8px;font-size:.72rem}.btn.gray{background:#334155}
.muted{color:var(--muted)}.small{font-size:.75rem}
.two{display:grid;grid-template-columns:1.2fr .8fr;gap:14px}
@media(max-width:1100px){.two{grid-template-columns:1fr}}
#detail-panel{display:none}.detail-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}
.kv{background:var(--card2);border:1px solid var(--border);border-radius:10px;padding:10px}.kv .k{color:var(--muted);font-size:.72rem}.kv .v{font-weight:600;margin-top:2px;white-space:pre-wrap}
pre{white-space:pre-wrap;font-size:.75rem;color:#cbd5e1;background:#0b1220;padding:10px;border-radius:8px;overflow:auto}
.warn-box{background:rgba(245,158,11,.1);border:1px solid rgba(245,158,11,.35);color:#fde68a;padding:10px;border-radius:10px;margin-bottom:10px;font-size:.82rem}
</style>
</head>
<body>
<div class="header">
  <div><h1>CryptoPilot AI</h1><div class="sub">Multi-Market Quantitative Terminal &bull; Real-data only &bull; Paper trading intelligence</div></div>
  <div style="text-align:right"><div id="feed-badge" class="badge warn">CONNECTING</div><div class="sub" id="last-update">—</div></div>
</div>
<div class="nav">
  <button class="active" data-page="overview" onclick="showPage('overview',this)">Market Overview</button>
  <button data-page="setups" onclick="showPage('setups',this)">Live Trading Setups</button>
  <button data-page="scanner" onclick="showPage('scanner',this)">Coin Scanner</button>
  <button data-page="performance" onclick="showPage('performance',this)">Trade Performance</button>
  <button data-page="notifications" onclick="showPage('notifications',this)">Notifications</button>
</div>

<div id="page-overview">
  <div class="grid">
    <div class="card"><div class="label">BTC / USDT</div><div class="value" id="btc-price">—</div></div>
    <div class="card"><div class="label">ETH / USDT</div><div class="value" id="eth-price">—</div></div>
    <div class="card"><div class="label">Market Direction</div><div class="value" id="mkt-dir">—</div></div>
    <div class="card"><div class="label">Eligible Coins</div><div class="value" id="eligible-coins">—</div></div>
    <div class="card"><div class="label">Scanned</div><div class="value" id="scanned-coins">—</div></div>
    <div class="card"><div class="label">Bullish / Bearish / Neutral</div><div class="value small" id="bbn">—</div></div>
    <div class="card"><div class="label">Market Volatility</div><div class="value" id="mkt-vol">—</div></div>
    <div class="card"><div class="label">Feed Status</div><div class="value small" id="feed-status">—</div></div>
  </div>
  <div id="corr-warn"></div>
  <div class="section"><h2>Opportunity Watchlist (Approaching Entry — Not Confirmed)</h2>
    <div class="muted small" style="margin-bottom:8px">Watchlist items are early-stage candidates. They are NOT confirmed trade signals.</div>
    <div style="overflow:auto"><table><thead><tr><th>Symbol</th><th>Dir</th><th>Strategy</th><th>TF</th><th>Score</th><th>Regime</th><th>Status</th></tr></thead><tbody id="watch-body"><tr><td colspan="7" class="muted">Scanning...</td></tr></tbody></table></div>
  </div>
</div>

<div id="page-setups" style="display:none">
  <div class="section">
    <h2>Live Trading Setups (Strongest → Weakest)</h2>
    <div class="controls">
      <select id="f-sort"><option value="strongest">Strongest</option><option value="newest">Newest</option><option value="highest_rr">Highest R:R</option></select>
      <select id="f-dir"><option value="">All Directions</option><option value="LONG">LONG</option><option value="SHORT">SHORT</option></select>
      <select id="f-status"><option value="">All Status</option><option value="ACTIVE">Active/Triggered</option><option value="COMPLETED">Completed</option><option value="INVALIDATED">Invalidated</option><option value="EXPIRED">Expired</option></select>
      <input id="f-symbol" placeholder="Symbol (e.g. BTCUSDT)">
      <input id="f-strategy" placeholder="Strategy">
      <select id="f-tf"><option value="">All TF</option><option>1m</option><option>5m</option><option>15m</option><option>1h</option><option>4h</option><option>1d</option></select>
      <button class="btn" onclick="loadSetups()">Apply</button>
    </div>
    <div style="overflow:auto"><table>
      <thead><tr><th>#</th><th>Pair</th><th>Dir</th><th>Strategy</th><th>Entry / Zone</th><th>SL</th><th>TP1</th><th>TP2</th><th>TP3</th><th>R:R</th><th>Score</th><th>Prob*</th><th>TF</th><th>Age</th><th>Status</th><th></th></tr></thead>
      <tbody id="setups-body"><tr><td colspan="16" class="muted">Loading...</td></tr></tbody>
    </table></div>
    <div class="muted small" style="margin-top:8px">*Estimated probability shown only when properly calibrated/validated. No guarantees.</div>
  </div>
  <div id="detail-panel" class="section">
    <h2 id="detail-title">Setup Analysis</h2>
    <div id="detail-content" class="muted">Select a setup.</div>
  </div>
</div>

<div id="page-scanner" style="display:none">
  <div class="section">
    <h2>Coin Scanner</h2>
    <div class="controls">
      <input id="scan-q" placeholder="Search coin/pair..." oninput="debounceScan()">
      <button class="btn" onclick="loadScanner()">Refresh</button>
      <span class="muted small" id="scan-meta"></span>
    </div>
    <div style="overflow:auto"><table>
      <thead><tr><th>Symbol</th><th>Price</th><th>24h %</th><th>24h Vol (USDT)</th><th>Liquidity</th><th>Volatility</th><th>Spread %</th><th>Strongest Setup</th><th>Watchlist</th></tr></thead>
      <tbody id="scan-body"><tr><td colspan="9" class="muted">Loading...</td></tr></tbody>
    </table></div>
  </div>
</div>

<div id="page-performance" style="display:none">
  <div class="section"><h2>Trade Performance (PAPER / BACKTESTED / LIVE separated)</h2>
    <div class="warn-box">Paper performance is not proof of future returns. Real-money live trading is disabled.</div>
    <div class="grid" id="perf-cards"></div>
    <div class="two" style="margin-top:14px">
      <div><h3 class="small muted" style="margin-bottom:6px">BY STRATEGY (PAPER)</h3><div style="overflow:auto"><table><thead><tr><th>Strategy</th><th>Samples</th><th>Win Rate</th><th>Profit Factor</th><th>Avg R</th><th>Max DD (R)</th></tr></thead><tbody id="perf-strat"></tbody></table></div></div>
      <div><h3 class="small muted" style="margin-bottom:6px">BY COIN (PAPER)</h3><div style="overflow:auto"><table><thead><tr><th>Coin</th><th>Samples</th><th>Win Rate</th><th>Profit Factor</th><th>Avg R</th></tr></thead><tbody id="perf-coin"></tbody></table></div></div>
    </div>
  </div>
</div>

<div id="page-notifications" style="display:none">
  <div class="section"><h2>Notifications</h2>
    <div class="muted small" id="notif-config" style="margin-bottom:10px"></div>
    <div style="overflow:auto"><table><thead><tr><th>Time</th><th>Event</th><th>Severity</th><th>Title</th><th>Details</th></tr></thead><tbody id="notif-body"><tr><td colspan="5" class="muted">Loading...</td></tr></tbody></table></div>
  </div>
</div>

<script>
const $ = id => document.getElementById(id);
let scanTimer=null;
function showPage(name, btn){['overview','setups','scanner','performance','notifications'].forEach(p=>{$('page-'+p).style.display=p===name?'block':'none';});
  document.querySelectorAll('.nav button').forEach(b=>b.classList.remove('active')); if(btn)btn.classList.add('active');
  if(name==='setups') loadSetups(); if(name==='scanner') loadScanner(); if(name==='performance') loadPerformance(); if(name==='notifications') loadNotifications();
}
function fmt(n,d=2){if(n===null||n===undefined||Number.isNaN(Number(n))) return '—'; return Number(n).toLocaleString(undefined,{maximumFractionDigits:d});}
function pill(dir){const d=(dir||'').toUpperCase(); return `<span class="pill ${d==='LONG'?'long':'short'}">${d}</span>`;}
async function api(path,opts){const r=await fetch(path,opts); return r.json();}
async function loadOverview(){
  const d = await api('/api/market_overview');
  $('btc-price').textContent = d.btc_price? '$'+fmt(d.btc_price,2):'—';
  $('eth-price').textContent = d.eth_price? '$'+fmt(d.eth_price,2):'—';
  $('mkt-dir').textContent = d.overall_direction||'—';
  $('mkt-dir').className = 'value '+(d.overall_direction==='BULLISH'?'green':d.overall_direction==='BEARISH'?'red':'');
  $('eligible-coins').textContent = fmt(d.total_eligible_coins,0);
  $('scanned-coins').textContent = fmt(d.coins_scanned,0);
  $('bbn').innerHTML = `<span class="green">${d.bullish||0} bullish</span> / <span class="red">${d.bearish||0} bearish</span> / <span class="muted">${d.neutral||0} neutral</span>`;
  $('mkt-vol').textContent = d.market_volatility||'—';
  $('feed-status').textContent = d.feed_status||'—';
  $('feed-badge').textContent = d.feed_status||'—';
  $('feed-badge').className = 'badge '+(d.feed_status==='CONNECTED'?'ok':d.feed_status==='DEGRADED'?'warn':'bad');
  $('last-update').textContent = d.last_update? 'Updated '+new Date(d.last_update).toLocaleTimeString():'—';
  const cw = d.correlation_warnings||[];
  $('corr-warn').innerHTML = cw.length? `<div class="warn-box"><strong>Correlation exposure warning:</strong> ${cw.map(w=>w.warning).join(' | ')}</div>`:'';
  const wl = await api('/api/watchlist_opportunities');
  $('watch-body').innerHTML = (wl.items||[]).slice(0,20).map(w=>`<tr><td><strong>${w.symbol}</strong></td><td>${pill(w.direction)}</td><td>${w.strategy}</td><td>${w.timeframe}</td><td>${fmt(w.quality_score,1)}</td><td>${w.regime||'—'}</td><td><span class="badge warn">WATCHLIST</span></td></tr>`).join('') || '<tr><td colspan="7" class="muted">No watchlist opportunities right now.</td></tr>';
}
async function loadSetups(){
  const qs = new URLSearchParams({sort:$('f-sort').value,direction:$('f-dir').value,status:$('f-status').value,symbol:$('f-symbol').value,strategy:$('f-strategy').value,timeframe:$('f-tf').value,limit:'100'});
  const d = await api('/api/setups?'+qs.toString());
  const rows = d.setups||[];
  $('setups-body').innerHTML = rows.map((s,i)=>`<tr>
    <td>${i+1}</td><td><strong>${s.symbol}</strong><div class="small muted">${s.exchange||''}</div></td><td>${pill(s.direction)}</td><td>${s.strategy||'—'}</td>
    <td>${fmt(s.entry_price,6)}<div class="small muted">zone: ${Array.isArray(s.entry_zone)?s.entry_zone.map(x=>fmt(x,6)).join('–'):''}</div></td>
    <td>${fmt(s.stop_loss,6)}</td><td>${fmt(s.target_1,6)}</td><td>${fmt(s.target_2,6)}</td><td>${fmt(s.target_3,6)}</td>
    <td>${fmt(s.risk_reward,2)}</td><td><strong>${fmt(s.quality_score,1)}</strong><div class="small muted">${s.rank_label||''}</div></td>
    <td>${s.estimated_probability?fmt(s.estimated_probability*100,1)+'%':'<span class="muted small">N/A</span>'}</td>
    <td>${s.timeframe||''}</td><td>${s.setup_age_minutes!=null?fmt(s.setup_age_minutes,0)+'m':'—'}</td>
    <td><span class="badge ${['TARGET_1_HIT','TARGET_2_HIT','TARGET_3_HIT'].includes(s.status)?'ok':s.status==='STOP_LOSS_HIT'?'bad':'warn'}">${s.status}</span></td>
    <td><button class="btn sm" onclick="openDetail('${s.setup_id}')">Open</button></td></tr>`).join('') || '<tr><td colspan="16" class="muted">No setups found. Scanner runs in background on real market data.</td></tr>';
}
async function openDetail(id){
  $('detail-panel').style.display='block';
  $('detail-content').innerHTML='Loading...';
  const s = await api('/api/setup?id='+encodeURIComponent(id));
  if(s.error){$('detail-content').textContent='Setup not found';return;}
  $('detail-title').textContent = `${s.symbol} ${s.direction} — ${s.strategy} (${s.timeframe})`;
  const ind=s.indicators||{}; const va=s.volume_analysis||{};
  $('detail-content').innerHTML = `
    <div class="detail-grid">
      <div class="kv"><div class="k">Status / Age</div><div class="v">${s.status} • ${s.created_at||''}</div></div>
      <div class="kv"><div class="k">Entry / Zone</div><div class="v">${fmt(s.entry_price,6)}</div></div>
      <div class="kv"><div class="k">Stop Loss</div><div class="v red">${fmt(s.stop_loss,6)}</div></div>
      <div class="kv"><div class="k">Targets</div><div class="v green">TP1 ${fmt(s.target_1,6)} / TP2 ${fmt(s.target_2,6)} / TP3 ${fmt(s.target_3,6)}</div></div>
      <div class="kv"><div class="k">Risk:Reward / Quality</div><div class="v">${fmt(s.risk_reward,2)} • ${fmt(s.quality_score,1)}</div></div>
      <div class="kv"><div class="k">Live Price</div><div class="v">${fmt(s.live_price,6)}</div></div>
      <div class="kv"><div class="k">Trend Confirmation</div><div class="v">${s.trend_confirmation||'—'}</div></div>
      <div class="kv"><div class="k">RSI / MACD hist</div><div class="v">${fmt(ind.rsi,2)} / ${fmt(ind.macd_hist,6)}</div></div>
      <div class="kv"><div class="k">EMA 9/21/50</div><div class="v">${fmt(ind.ema9,4)} / ${fmt(ind.ema21,4)} / ${fmt(ind.ema50,4)}</div></div>
      <div class="kv"><div class="k">Volume (last / avg20)</div><div class="v">${fmt(va.last_volume,2)} / ${fmt(va.avg_volume_20,2)} (x${fmt(va.volume_ratio,2)})</div></div>
      <div class="kv"><div class="k">Multi-Timeframe</div><div class="v">${s.mtf_confirmed?'Confirmed':'Not fully confirmed'}</div></div>
      <div class="kv"><div class="k">Unusual Activity</div><div class="v">${(s.unusual_activity&&s.unusual_activity.alerts&&s.unusual_activity.alerts.length)?s.unusual_activity.alerts.join('; '):'None detected'}</div></div>
    </div>
    <div style="margin-top:12px" class="two">
      <div><div class="k muted small">Why this setup was detected</div><pre>${(s.explanation||[]).join('\n')||'—'}</pre></div>
      <div><div class="k muted small">Invalidation / Risks / Conflicts</div><pre>${['INVALIDATION:',...(s.invalidation||[]),'','RISKS:',...(s.risks||[]),'','CONFLICTS:',...(s.conflicts||[])].join('\n')}</pre></div>
    </div>
    <div style="margin-top:12px"><div class="k muted small">Lifecycle Events</div><pre>${(s.events||[]).map(e=>`${e.timestamp}  ${e.old_status||'—'} -> ${e.new_status}  ${e.notes||''}`).join('\n')||'—'}</pre></div>
    <div class="muted small" style="margin-top:8px">Performance class: ${s.performance_class||'PAPER'}. No guaranteed profit. Real-money execution disabled.</div>`;
}
function debounceScan(){clearTimeout(scanTimer); scanTimer=setTimeout(loadScanner,300);}
async function loadScanner(){
  const q=$('scan-q').value.trim();
  const d=await api('/api/coin_scanner?q='+encodeURIComponent(q)+'&limit=100');
  $('scan-meta').textContent = `${d.total_eligible||0} eligible pairs • source: ${d.source||'—'} ${d.stale?'(stale cache)':''}`;
  $('scan-body').innerHTML = (d.pairs||[]).map(p=>`<tr>
    <td><strong>${p.symbol}</strong><div class="small muted">${p.base}/${p.quote}</div></td>
    <td>${fmt(p.price,6)}</td><td class="${(p.change_pct_24h||0)>=0?'green':'red'}">${fmt(p.change_pct_24h,2)}%</td>
    <td>${fmt(p.quote_volume_24h,0)}</td><td>${p.liquidity_tier||'—'}</td><td>${p.volatility_tier||'—'}</td><td>${fmt(p.spread_pct,4)}</td>
    <td>${p.strongest_setup?`${pill(p.strongest_setup.direction)} ${p.strongest_setup.strategy} <span class="muted">${fmt(p.strongest_setup.quality_score,1)}</span>`:'<span class="muted">—</span>'}</td>
    <td><button class="btn sm gray" onclick="toggleWatch('${p.symbol}', ${p.watchlist_enabled? 'false':'true'})">${p.watchlist_enabled?'Disable':'Enable'}</button></td>
  </tr>`).join('') || '<tr><td colspan="9" class="muted">No pairs found.</td></tr>';
}
async function toggleWatch(symbol,enabled){
  await api('/api/watchlist/toggle',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({symbol,enabled})});
  loadScanner();
}
async function loadPerformance(){
  const d=await api('/api/performance');
  const p=d.paper||{};
  $('perf-cards').innerHTML = [
    ['Detected',p.total_detected_setups],['Triggered',p.total_triggered_setups],['Wins',p.winning],['Losses',p.losing],
    ['Win Rate', (p.win_rate!=null?fmt(p.win_rate*100,1)+'%':'—')],['Profit Factor',fmt(p.profit_factor,2)],
    ['Max DD (R)',fmt(p.max_drawdown_r,3)],['Avg R',fmt(p.avg_realized_r,3)],['Avg R:R',fmt(p.avg_risk_reward,2)]
  ].map(([k,v])=>`<div class="card"><div class="label">${k}</div><div class="value" style="font-size:1.1rem">${v??'—'}</div></div>`).join('');
  function rows(obj, cols){return Object.entries(obj||{}).map(([k,v])=>`<tr>${cols(k,v)}</tr>`).join('')||'<tr><td colspan="6" class="muted">No data yet.</td></tr>';}
  $('perf-strat').innerHTML = rows(p.by_strategy,(k,v)=>`<td>${k}</td><td>${v.samples||0}</td><td>${fmt((v.win_rate||0)*100,1)}%</td><td>${fmt(v.profit_factor,2)}</td><td>${fmt(v.avg_realized_r,3)}</td><td>${fmt(v.max_drawdown_r,3)}</td>`);
  $('perf-coin').innerHTML = rows(p.by_coin,(k,v)=>`<td>${k}</td><td>${v.samples||0}</td><td>${fmt((v.win_rate||0)*100,1)}%</td><td>${fmt(v.profit_factor,2)}</td><td>${fmt(v.avg_realized_r,3)}</td>`);
}
async function loadNotifications(){
  const d=await api('/api/notifications?limit=50');
  const cfg=d.config||{};
  $('notif-config').textContent = `Email configured: ${cfg.email_enabled?'yes':'no (set SMTP_HOST/SMTP_USERNAME/SMTP_PASSWORD/EMAIL_RECIPIENT env vars)'} • Events: ${(cfg.events_enabled||[]).join(', ')}`;
  $('notif-body').innerHTML = (d.notifications||[]).map(n=>`<tr><td class="small muted">${n.created_at||''}</td><td>${n.event_type}</td><td>${n.severity}</td><td>${n.title}</td><td class="small muted">${n.body||''}</td></tr>`).join('') || '<tr><td colspan="5" class="muted">No notifications.</td></tr>';
}
async function loadWatchlistOpps(){ /* loaded in overview */ }
loadOverview(); loadSetups();
setInterval(loadOverview, 30000);
setInterval(()=>{ if($('page-setups').style.display!=='none') loadSetups(); }, 30000);
</script>
</body></html>
"""


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------
class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        return  # quiet

    def _send_security(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")

    def do_GET(self):
        ip = self.client_address[0]
        if not _rate_ok(ip):
            return _json(self, {"error": "rate_limited"}, 429)
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if path == "/" or path == "/index.html":
                payload = HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self._send_security()
                self.end_headers()
                self.wfile.write(payload)
                return
            if path == "/api/market_overview": return _json(self, api_market_overview())
            if path == "/api/setups": return _json(self, api_setups(qs))
            if path == "/api/setup": return _json(self, api_setup_detail(qs.get("id", [""])[0]))
            if path == "/api/coin_scanner": return _json(self, api_coin_scanner(qs))
            if path == "/api/performance": return _json(self, api_performance())
            if path == "/api/notifications": return _json(self, api_notifications(qs))
            if path == "/api/watchlist": return _json(self, api_watchlist())
            if path == "/api/watchlist_opportunities":
                with _scan_lock: cache = dict(_scan_cache)
                return _json(self, {"items": cache.get("watchlist", [])[:30]})
            if path == "/api/scan_status":
                with _scan_lock: cache = dict(_scan_cache)
                return _json(self, {"scanning": cache["scanning"], "last_scan_at": cache["last_scan_at"], "eligible": cache["eligible"], "scanned": cache["scanned"], "feed_status": cache["feed_status"]})
            if path == "/api/stream":
                # SSE - lightweight status push
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self._send_security()
                self.end_headers()
                for _ in range(30):  # 30 ticks max per connection
                    with _scan_lock: cache = dict(_scan_cache)
                    msg = json.dumps({"type":"status","last_scan_at":cache["last_scan_at"],"scanning":cache["scanning"],"feed_status":cache["feed_status"]})
                    self.wfile.write(f"data: {msg}\n\n".encode())
                    self.wfile.flush()
                    time.sleep(2)
                return
            # keep /api/live for chart compat
            if path == "/api/live":
                symbol = qs.get("symbol", ["BTCUSDT"])[0].upper()
                tf = qs.get("timeframe", ["5m"])[0]
                feed = binance_adapter.fetch_live_klines(symbol, tf, 200, "spot")
                return _json(self, feed)

            return _json(self, {"error": "not_found"}, 404)
        except Exception as e:
            return _json(self, {"error": str(e)}, 500)

    def do_POST(self):
        ip = self.client_address[0]
        if not _rate_ok(ip):
            return _json(self, {"error": "rate_limited"}, 429)
        parsed = urlparse(self.path)
        path = parsed.path
        body = _read_json(self)
        try:
            if path == "/api/watchlist/toggle":
                sym = str(body.get("symbol", "")).upper()
                enabled = bool(body.get("enabled", True))
                if not sym:
                    return _json(self, {"error": "symbol required"}, 400)
                res = set_watchlist_entry(sym, enabled=enabled)
                return _json(self, {"ok": True, **res})
            if path == "/api/notifications/read":
                notification_service.mark_read(body.get("ids"))
                return _json(self, {"ok": True})
            if path == "/api/scan_now":
                threading.Thread(target=_scan_once, daemon=True).start()
                return _json(self, {"ok": True, "started": True})
            return _json(self, {"error": "not_found"}, 404)
        except Exception as e:
            return _json(self, {"error": str(e)}, 500)


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True


def run(host=DASHBOARD_HOST, port=DASHBOARD_PORT):
    server = QuietServer((host, port), Handler)
    print(f"CryptoPilot dashboard running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    run()
'''
(root / 'dashboard' / 'app.py').write_text(p1 + rest, encoding='utf-8')
print('written', len(p1+rest))
