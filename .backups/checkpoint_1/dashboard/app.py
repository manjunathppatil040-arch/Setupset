"""
CryptoPilot AI - Multi-Market Quantitative Terminal V8 (Real-Time WebSocket & Lightweight Charts).
Features:
- Live Binance WebSocket Engine with sub-50ms tick streaming & automatic reconnect.
- TradingView Lightweight Charts with instant candle updates & zero page refresh.
- Server-Sent Events (SSE) `/api/stream` endpoint for continuous event-driven pushes.
- Real-Time Market Intelligence (RSI, MACD, EMA 9/21/50, ATR, Support/Resistance, Trend).
- Strict data validation & genuine market data (No fabricated prices, indicators, or setups).
- Multi-market support: Binance Crypto + NSE/BSE Indian Markets.
- 1-Hour Forward Testing Engine & Safe Windows Shutdown Manager.
- Hardened security (OWASP headers, IP rate limiting, input sanitization, localhost bind).
"""

import os
import sys
import json
import math
import queue
import time
from pathlib import Path
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.data_collection.live_binance import BinanceLiveAdapter
from src.data_collection.live_websocket import (
    ws_engine,
    calculate_ema,
    calculate_rsi,
    calculate_macd,
    calculate_atr,
    SUPPORTED_SYMBOLS as CRYPTO_SYMBOLS,
    SUPPORTED_INTERVALS
)
from src.data_collection.indian_adapter import IndianMarketAdapter
from src.risk_management.immutable_engine import ImmutableSetupEngine
from src.prediction.opportunity_scanner import MarketOpportunityScanner
from src.backtesting.forward_tester import ForwardTestEngine
from src.utils.shutdown_manager import shutdown_manager
from src.utils.security import security

PORT = 8080
live_binance = BinanceLiveAdapter()
indian_adapter = IndianMarketAdapter()
immutable_engine = ImmutableSetupEngine()
scanner_engine = MarketOpportunityScanner()
forward_engine = ForwardTestEngine()

# Start background WebSocket streaming engine
try:
    ws_engine.start()
except Exception as _e:
    sys.stderr.write(f"WebSocket engine init warning: {_e}\n")


def compute_indian_indicators(candles: list) -> dict:
    """Computes technical indicators for Indian market candles."""
    if not candles or len(candles) < 15:
        return {}
    closes = [float(c["close"]) for c in candles]
    rsi = calculate_rsi(closes, 14)
    macd = calculate_macd(closes)
    ema9 = calculate_ema(closes, 9)
    ema21 = calculate_ema(closes, 21)
    ema50 = calculate_ema(closes, 50)
    atr = calculate_atr(candles, 14)

    trend = "NEUTRAL"
    if ema9 and ema21 and ema50:
        if ema9 > ema21 > ema50:
            trend = "STRONG BULLISH"
        elif ema9 > ema21:
            trend = "BULLISH"
        elif ema9 < ema21 < ema50:
            trend = "STRONG BEARISH"
        elif ema9 < ema21:
            trend = "BEARISH"

    high_20 = max(float(c["high"]) for c in candles[-20:])
    low_20 = min(float(c["low"]) for c in candles[-20:])

    return {
        "rsi": rsi,
        "macd": macd,
        "ema9": round(ema9, 2) if ema9 else None,
        "ema21": round(ema21, 2) if ema21 else None,
        "ema50": round(ema50, 2) if ema50 else None,
        "atr": atr,
        "trend": trend,
        "support": round(low_20, 2),
        "resistance": round(high_20, 2)
    }


def update_live_signal_lifecycles(symbol: str, market_type: str, timeframe: str, candles: list):
    """Resolve immutable setups from post-creation live candles without editing levels."""
    active = immutable_engine.get_active_setups(symbol, timeframe, market_type)
    for setup in active:
        try:
            created_at = datetime.fromisoformat(setup["created_at"].replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError, KeyError):
            continue
        for candle in candles:
            close_ms = candle.get("close_time_ms")
            if close_ms is None or close_ms / 1000 <= created_at:
                continue
            status = immutable_engine.update_signal_lifecycle(
                setup["signal_id"], float(candle["high"]), float(candle["low"]), float(candle["close"])
            )
            if status:
                break


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>CryptoPilot AI — Institutional Market Terminal</title>
    <!-- High-Performance TradingView Lightweight Charts -->
    <script src="/lightweight-charts.js"></script>
    <script src="/plotly.min.js"></script>
    <style>
        :root {
            --bg-primary: #0a0e17;
            --bg-card: #111827;
            --bg-accent: #1e293b;
            --text-main: #f8fafc;
            --text-muted: #94a3b8;
            --accent-green: #10b981;
            --accent-red: #ef4444;
            --accent-blue: #38bdf8;
            --accent-orange: #f59e0b;
            --accent-purple: #a855f7;
            --border-color: #334155;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, monospace; }
        body { background-color: var(--bg-primary); color: var(--text-main); padding: 16px; overflow-x: hidden; }
        
        .header {
            display: flex; justify-content: space-between; align-items: center;
            padding-bottom: 12px; border-bottom: 1px solid var(--border-color); margin-bottom: 14px;
        }
        .header h1 { font-size: 19px; font-weight: 700; letter-spacing: -0.3px; }
        
        .status-strip {
            display: flex; gap: 10px; align-items: center; font-size: 12px;
        }
        .badge {
            padding: 4px 10px; border-radius: 4px; font-weight: 600; font-size: 11px;
            display: inline-flex; align-items: center; gap: 6px;
        }
        .badge.connected { background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4); color: #10b981; }
        .badge.connecting { background: rgba(245, 158, 11, 0.15); border: 1px solid rgba(245, 158, 11, 0.4); color: #f59e0b; }
        .badge.stale { background: rgba(249, 115, 22, 0.15); border: 1px solid rgba(249, 115, 22, 0.4); color: #f97316; }
        .badge.disconnected { background: rgba(239, 68, 68, 0.15); border: 1px solid rgba(239, 68, 68, 0.4); color: #ef4444; }
        .badge.latency { background: #1e293b; border: 1px solid #334155; color: #38bdf8; }

        .pulse-dot {
            width: 7px; height: 7px; border-radius: 50%; background: currentColor;
            animation: pulse 1.5s infinite;
        }
        @keyframes pulse {
            0% { opacity: 1; transform: scale(1); }
            50% { opacity: 0.4; transform: scale(1.2); }
            100% { opacity: 1; transform: scale(1); }
        }

        .nav-tabs { display: flex; gap: 8px; margin-bottom: 14px; flex-wrap: wrap; }
        .nav-btn {
            background: #1e293b; color: var(--text-muted); border: 1px solid var(--border-color);
            padding: 7px 14px; border-radius: 6px; cursor: pointer; font-size: 12px; font-weight: 700;
        }
        .nav-btn.active { background: var(--accent-blue); color: #0a0e17; border-color: var(--accent-blue); }
        .nav-btn.purple.active { background: var(--accent-purple); color: #fff; border-color: var(--accent-purple); }

        .controls-row {
            display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; flex-wrap: wrap; gap: 10px;
        }
        .market-pills { display: flex; gap: 6px; }
        .pill-btn {
            background: #1e293b; color: var(--text-muted); border: 1px solid var(--border-color);
            padding: 5px 12px; border-radius: 6px; cursor: pointer; font-size: 11px; font-weight: 700;
        }
        .pill-btn.active { background: var(--accent-blue); color: #0a0e17; border-color: var(--accent-blue); }
        
        select {
            background: #1e293b; color: var(--text-main); border: 1px solid var(--border-color);
            padding: 5px 10px; border-radius: 6px; font-size: 12px; font-weight: 600; outline: none;
        }

        .stats-grid {
            display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; margin-bottom: 12px;
        }
        .stat-card {
            background-color: var(--bg-card); padding: 12px 14px; border-radius: 6px; border: 1px solid var(--border-color);
            position: relative; overflow: hidden;
        }
        .stat-card .label { font-size: 10px; color: var(--text-muted); margin-bottom: 4px; text-transform: uppercase; font-weight: 700; }
        .stat-card .value { font-size: 22px; font-weight: 800; transition: color 0.2s ease; }
        .stat-card .change { font-size: 11px; margin-top: 3px; color: var(--text-muted); }

        /* Price Tick Flash Animations */
        .flash-up { color: #10b981 !important; }
        .flash-down { color: #ef4444 !important; }

        /* Real-Time Market Intelligence Strip */
        .intel-strip {
            display: grid; grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); gap: 8px; margin-bottom: 12px;
        }
        .intel-box {
            background: #0f172a; border: 1px solid #1e293b; border-radius: 6px; padding: 8px 10px;
        }
        .intel-box .i-lbl { font-size: 9px; color: var(--text-muted); text-transform: uppercase; font-weight: 700; margin-bottom: 2px; }
        .intel-box .i-val { font-size: 13px; font-weight: 700; color: #f8fafc; }

        .main-layout { display: grid; grid-template-columns: 3.2fr 1fr; gap: 12px; }
        @media(max-width: 1080px) { .main-layout { grid-template-columns: 1fr; } }

        .chart-container {
            background-color: var(--bg-card); padding: 10px; border-radius: 6px; border: 1px solid var(--border-color);
            min-height: 520px; position: relative;
        }
        .chart-legend {
            position: absolute; top: 18px; left: 20px; z-index: 10; font-size: 11px; color: var(--text-muted);
            background: rgba(15, 23, 42, 0.85); padding: 5px 10px; border-radius: 4px; border: 1px solid #1e293b;
            pointer-events: none;
        }

        .panel {
            background-color: var(--bg-card); padding: 14px; border-radius: 6px; border: 1px solid var(--border-color);
            display: flex; flex-direction: column; gap: 10px;
        }
        .panel h3 { font-size: 13px; border-bottom: 1px solid var(--border-color); padding-bottom: 6px; }

        .signal-box { border-radius: 6px; padding: 10px; text-align: center; border: 1px solid; }
        .signal-box.long { background: rgba(16, 185, 129, 0.1); border-color: rgba(16, 185, 129, 0.4); color: var(--accent-green); }
        .signal-box.short { background: rgba(239, 68, 68, 0.1); border-color: rgba(239, 68, 68, 0.4); color: var(--accent-red); }
        .signal-box.neutral { background: rgba(148, 163, 184, 0.1); border-color: rgba(148, 163, 184, 0.3); color: var(--text-muted); }

        .signal-title { font-size: 20px; font-weight: 800; margin: 2px 0; }
        .signal-meta { font-size: 10px; color: var(--text-muted); }

        .param-row { display: flex; justify-content: space-between; font-size: 12px; padding: 4px 0; border-bottom: 1px dashed #223049; }
        .param-row .p-name { color: var(--text-muted); }
        .param-row .p-val { font-weight: 600; }

        .setup-table { width: 100%; border-collapse: collapse; font-size: 12px; }
        .setup-table th { text-align: left; padding: 8px 10px; background: #1e293b; color: var(--text-muted); font-size: 10px; text-transform: uppercase; }
        .setup-table td { padding: 10px; border-bottom: 1px solid #1e293b; }
        .setup-table tr:hover { background: #162032; }

        .rank-pill { padding: 3px 8px; border-radius: 4px; font-size: 10px; font-weight: 700; display: inline-block; }
        .rank-good { background: rgba(245, 158, 11, 0.2); color: #f59e0b; border: 1px solid #f59e0b; }
    </style>
</head>
<body>
    <div class="header">
        <div>
            <h1>CryptoPilot AI <span style="font-size:13px; color:var(--text-muted); font-weight:400;">| Institutional Market Terminal</span></h1>
        </div>
        <div class="status-strip">
            <div id="status-pill" class="badge connecting"><div class="pulse-dot"></div><span id="txt-status">CONNECTING…</span></div>
            <div id="badge-latency" class="badge latency">⚡ -- ms</div>
        </div>
    </div>

    <!-- Navigation Tabs -->
    <div class="nav-tabs">
        <button id="nav-terminal" class="nav-btn active" onclick="switchPage('terminal')">📈 LIVE TRADING TERMINAL</button>
        <button id="nav-board" class="nav-btn" onclick="switchPage('board')">⚡ ALL TRADING SETUPS</button>
        <button id="nav-tester" class="nav-btn purple" onclick="switchPage('tester')">⏱ 1-HOUR FORWARD TESTER & SHUTDOWN</button>
    </div>

    <!-- PAGE 1: LIVE TRADING TERMINAL -->
    <div id="page-terminal">
        <div class="controls-row">
            <div class="market-pills">
                <button id="btn-crypto" class="pill-btn active" onclick="switchMarket('crypto')">CRYPTOCURRENCY</button>
                <button id="btn-indian" class="pill-btn" onclick="switchMarket('indian')">🇮🇳 INDIAN MARKETS (NSE)</button>
            </div>
            <div style="display:flex; gap:8px; align-items:center;">
                <select id="asset-select" onchange="onAssetOrTimeframeChange()">
                    <option value="BTCUSDT">BTCUSDT (Binance Spot)</option>
                    <option value="ETHUSDT">ETHUSDT (Binance Spot)</option>
                    <option value="SOLUSDT">SOLUSDT (Binance Spot)</option>
                    <option value="BNBUSDT">BNBUSDT (Binance Spot)</option>
                    <option value="XRPUSDT">XRPUSDT (Binance Spot)</option>
                </select>
                <select id="crypto-market-type" onchange="onAssetOrTimeframeChange()">
                    <option value="spot" selected>Spot Market</option>
                    <option value="futures">USDT-M Futures (Paper)</option>
                </select>
                <select id="timeframe-select" onchange="onAssetOrTimeframeChange()">
                    <option value="1m">1 minute</option>
                    <option value="5m" selected>5 minutes</option>
                    <option value="15m">15 minutes</option>
                    <option value="1h">1 hour</option>
                    <option value="4h">4 hours</option>
                    <option value="1d">1 day</option>
                </select>
            </div>
        </div>

        <!-- 4 Primary Stat Cards -->
        <div class="stats-grid">
            <div class="stat-card">
                <div class="label">LAST VALID PRICE</div>
                <div class="value" id="val-price">—</div>
                <div class="change" id="val-ex-time">Waiting for live data feed…</div>
            </div>
            <div class="stat-card">
                <div class="label">DATA CONNECTION & SESSION</div>
                <div class="value" id="val-feed-status" style="font-size:15px; color:var(--text-muted);">CONNECTING</div>
                <div class="change" id="val-session">Validating market stream…</div>
            </div>
            <div class="stat-card">
                <div class="label">LOCKED SIGNAL ID</div>
                <div class="value" id="val-sig-id" style="font-size:13px; color:var(--accent-blue);">—</div>
                <div class="change">Stored in SQLite Registry</div>
            </div>
            <div class="stat-card">
                <div class="label">SIGNAL STATUS</div>
                <div class="value" id="val-sig-status" style="color:var(--text-muted); font-size:16px;">NO VALID TRADE SETUP</div>
                <div class="change">Paper research only</div>
            </div>
        </div>

        <!-- Real-Time Market Intelligence Strip -->
        <div class="intel-strip">
            <div class="intel-box">
                <div class="i-lbl">MARKET TREND</div>
                <div class="i-val" id="intel-trend" style="color:var(--accent-green);">ANALYZING…</div>
            </div>
            <div class="intel-box">
                <div class="i-lbl">RSI (14)</div>
                <div class="i-val" id="intel-rsi">--</div>
            </div>
            <div class="intel-box">
                <div class="i-lbl">MACD (12,26,9)</div>
                <div class="i-val" id="intel-macd">--</div>
            </div>
            <div class="intel-box">
                <div class="i-lbl">EMA (9 / 21 / 50)</div>
                <div class="i-val" id="intel-ema" style="font-size:11px;">--</div>
            </div>
            <div class="intel-box">
                <div class="i-lbl">ATR VOLATILITY</div>
                <div class="i-val" id="intel-atr">--</div>
            </div>
            <div class="intel-box">
                <div class="i-lbl">SUPPORT / RESIST</div>
                <div class="i-val" id="intel-sr" style="font-size:11px;">--</div>
            </div>
        </div>

        <!-- Main Chart & Panel Layout -->
        <div class="main-layout">
            <div class="chart-container">
                <div class="chart-legend" id="chart-legend">O: -- | H: -- | L: -- | C: -- | Vol: --</div>
                <div id="chart-mount" style="width:100%; height:490px;"></div>
            </div>
            <div class="panel">
                <h3>IMMUTABLE TRADE SETUP</h3>
                <div class="signal-meta">Entry, stop and targets remain locked to signal creation.</div>
                <div class="signal-box neutral" id="signal-card">
                    <div class="signal-meta">DIRECTION</div>
                    <div class="signal-title" id="signal-direction">NO VALID SETUP</div>
                    <div class="signal-meta" id="signal-created">Monitoring live market conditions</div>
                </div>
                <div class="param-row"><span class="p-name">Current Price</span><span class="p-val" id="sig-current-price">—</span></div>
                <div class="param-row"><span class="p-name">Fixed Entry</span><span class="p-val" id="sig-entry">--</span></div>
                <div class="param-row"><span class="p-name">Fixed Stop Loss</span><span class="p-val" style="color:var(--accent-red);" id="sig-sl">--</span></div>
                <div class="param-row"><span class="p-name">Fixed Target 1</span><span class="p-val" style="color:var(--accent-green);" id="sig-tp1">--</span></div>
                <div class="param-row"><span class="p-name">Fixed Target 2</span><span class="p-val" style="color:var(--accent-green);" id="sig-tp2">--</span></div>
                <div class="param-row"><span class="p-name">Locked ATR</span><span class="p-val" id="sig-atr">--</span></div>
                <div class="param-row"><span class="p-name">Risk / Reward</span><span class="p-val" id="sig-rr">1 : 1.50</span></div>
                <div id="contract-specs-box" style="font-size:11px; color:var(--text-muted); padding:6px 8px; background:#0d1527; border-radius:4px; border:1px solid #1e293b; margin-top:auto;">
                    <strong>Execution Mode:</strong> Paper Research Terminal
                </div>
            </div>
        </div>
    </div>

    <!-- PAGE 2: ALL TRADING SETUPS -->
    <div id="page-board" style="display:none;">
        <div style="background:var(--bg-card); padding:16px; border-radius:6px; border:1px solid var(--border-color);">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
                <h3 style="font-size:15px;">OPPORTUNITY SCANNER — ACTIVE SETUPS</h3>
                <button onclick="fetchBoardSetups()" class="pill-btn" style="background:#1e293b; color:#38bdf8;">🔄 REFRESH SCANNER</button>
            </div>
            <table class="setup-table">
                <thead>
                    <tr>
                        <th>#</th><th>SYMBOL</th><th>EXCHANGE</th><th>DIRECTION</th><th>TIMEFRAME</th>
                        <th>SCORE</th><th>ENTRY</th><th>STOP LOSS</th><th>TARGET 1</th><th>R:R</th><th>STATUS</th>
                    </tr>
                </thead>
                <tbody id="board-setups-body">
                    <tr><td colspan="11" style="text-align:center; padding:20px; color:#94a3b8;">Scanning market setups…</td></tr>
                </tbody>
            </table>
        </div>
    </div>

    <!-- PAGE 3: 1-HOUR FORWARD TESTER & SHUTDOWN -->
    <div id="page-tester" style="display:none;">
        <div style="background:var(--bg-card); padding:16px; border-radius:6px; border:1px solid var(--border-color);">
            <h3 style="font-size:15px; margin-bottom:8px;">1-HOUR FORWARD TESTING ENGINE</h3>
            <p style="font-size:12px; color:var(--text-muted); margin-bottom:14px;">Evaluates signal quality using live forward market ticks without real-money execution.</p>
            <div style="display:flex; gap:10px; margin-bottom:14px;">
                <button class="pill-btn active" onclick="startForwardTest(60)">START 60-MIN TEST</button>
                <button class="pill-btn" onclick="startForwardTest(30)">START 30-MIN TEST</button>
            </div>
            <div id="tester-session-info" style="font-size:13px; color:var(--text-muted);">Loading session state…</div>
        </div>
    </div>

    <script>
        let currentMarket = 'crypto';
        let currentPage = 'terminal';
        let eventSource = null;
        let lwChart = null;
        let candleSeries = null;
        let volumeSeries = null;
        let lastPrice = null;
        let rawCandles = [];

        function switchPage(page) {
            currentPage = page;
            document.getElementById('page-terminal').style.display = page === 'terminal' ? 'block' : 'none';
            document.getElementById('page-board').style.display = page === 'board' ? 'block' : 'none';
            document.getElementById('page-tester').style.display = page === 'tester' ? 'block' : 'none';
            document.getElementById('nav-terminal').className = 'nav-btn' + (page === 'terminal' ? ' active' : '');
            document.getElementById('nav-board').className = 'nav-btn' + (page === 'board' ? ' active' : '');
            document.getElementById('nav-tester').className = 'nav-btn purple' + (page === 'tester' ? ' active' : '');
            if (page === 'board') fetchBoardSetups();
            if (page === 'tester') fetchTesterStatus();
        }

        function switchMarket(market) {
            if (currentMarket === market) return;
            currentMarket = market;
            document.getElementById('btn-crypto').className = 'pill-btn' + (market === 'crypto' ? ' active' : '');
            document.getElementById('btn-indian').className = 'pill-btn' + (market === 'indian' ? ' active' : '');

            const assetSel = document.getElementById('asset-select');
            const marketTypeSel = document.getElementById('crypto-market-type');
            if (market === 'crypto') {
                marketTypeSel.style.display = '';
                assetSel.innerHTML = `
                    <option value="BTCUSDT">BTCUSDT (Binance Spot)</option>
                    <option value="ETHUSDT">ETHUSDT (Binance Spot)</option>
                    <option value="SOLUSDT">SOLUSDT (Binance Spot)</option>
                    <option value="BNBUSDT">BNBUSDT (Binance Spot)</option>
                    <option value="XRPUSDT">XRPUSDT (Binance Spot)</option>
                `;
            } else {
                marketTypeSel.style.display = 'none';
                assetSel.innerHTML = `
                    <option value="NIFTY50">NIFTY 50 (NSE Index)</option>
                    <option value="BANKNIFTY">BANK NIFTY (NSE Index)</option>
                    <option value="FINNIFTY">FINNIFTY (NSE Index)</option>
                    <option value="RELIANCE">RELIANCE (NSE Large Cap)</option>
                    <option value="TCS">TCS (NSE Large Cap)</option>
                    <option value="INFY">INFY (NSE Large Cap)</option>
                    <option value="HDFCBANK">HDFCBANK (NSE Large Cap)</option>
                `;
            }
            onAssetOrTimeframeChange();
        }

        function initLightweightChart() {
            const mount = document.getElementById('chart-mount');
            mount.innerHTML = '';
            if (typeof LightweightCharts === 'undefined') {
                console.warn('LightweightCharts not loaded, using Plotly fallback.');
                return false;
            }
            try {
                lwChart = LightweightCharts.createChart(mount, {
                    width: mount.clientWidth || 750,
                    height: 490,
                    layout: {
                        background: { color: '#111827' },
                        textColor: '#94a3b8',
                    },
                    grid: {
                        vertLines: { color: '#1e293b' },
                        horzLines: { color: '#1e293b' },
                    },
                    crosshair: {
                        mode: LightweightCharts.CrosshairMode.Normal,
                    },
                    rightPriceScale: {
                        borderColor: '#334155',
                        scaleMargins: { top: 0.1, bottom: 0.2 },
                    },
                    timeScale: {
                        borderColor: '#334155',
                        timeVisible: true,
                        secondsVisible: false,
                    },
                });

                candleSeries = lwChart.addCandlestickSeries({
                    upColor: '#10b981',
                    downColor: '#ef4444',
                    borderVisible: false,
                    wickUpColor: '#10b981',
                    wickDownColor: '#ef4444',
                });

                volumeSeries = lwChart.addHistogramSeries({
                    color: '#38bdf8',
                    priceFormat: { type: 'volume' },
                    priceScaleId: '',
                    scaleMargins: { top: 0.82, bottom: 0 },
                });

                lwChart.subscribeCrosshairMove(param => {
                    if (!param.time || !param.seriesData.get(candleSeries)) {
                        return;
                    }
                    const c = param.seriesData.get(candleSeries);
                    const v = param.seriesData.get(volumeSeries);
                    const prefix = currentMarket === 'crypto' ? '$' : '₹';
                    document.getElementById('chart-legend').innerText = 
                        `O: ${prefix}${Number(c.open).toLocaleString()} | H: ${prefix}${Number(c.high).toLocaleString()} | ` +
                        `L: ${prefix}${Number(c.low).toLocaleString()} | C: ${prefix}${Number(c.close).toLocaleString()} | ` +
                        `Vol: ${(v ? Number(v.value).toLocaleString() : '--')}`;
                });

                window.addEventListener('resize', () => {
                    if (lwChart && mount) lwChart.applyOptions({ width: mount.clientWidth });
                });

                return true;
            } catch (err) {
                console.error('Error initializing Lightweight Charts:', err);
                return false;
            }
        }

        function formatCandleTime(ts) {
            if (typeof ts === 'number') {
                return ts > 1e11 ? Math.floor(ts / 1000) : ts;
            }
            return Math.floor(new Date(ts).getTime() / 1000);
        }

        function updatePriceDisplay(price) {
            if (!price || !Number.isFinite(Number(price))) return;
            const pNum = Number(price);
            const prefix = currentMarket === 'crypto' ? '$' : '₹';
            const priceEl = document.getElementById('val-price');
            const sigPriceEl = document.getElementById('sig-current-price');
            
            const formatted = prefix + pNum.toLocaleString(undefined, {
                minimumFractionDigits: pNum < 10 ? 4 : 2,
                maximumFractionDigits: pNum < 10 ? 4 : 2
            });

            if (lastPrice !== null && lastPrice !== pNum) {
                priceEl.className = 'value ' + (pNum > lastPrice ? 'flash-up' : 'flash-down');
                setTimeout(() => { priceEl.className = 'value'; }, 300);
            }
            priceEl.innerText = formatted;
            if (sigPriceEl) sigPriceEl.innerText = formatted;
            lastPrice = pNum;
        }

        function updateStatusBadge(status, latency) {
            const pill = document.getElementById('status-pill');
            const txt = document.getElementById('txt-status');
            const feedStatusEl = document.getElementById('val-feed-status');
            const latEl = document.getElementById('badge-latency');

            if (latency !== undefined && latency !== null) {
                latEl.innerText = `⚡ ${Math.round(latency)}ms`;
            }

            status = (status || 'CONNECTING').toUpperCase();
            if (status.includes('CONNECTED') || status.includes('LIVE')) {
                pill.className = 'badge connected';
                txt.innerText = 'CONNECTED – LIVE STREAM';
                feedStatusEl.innerText = 'CONNECTED · ACTIVE STREAM';
                feedStatusEl.style.color = '#10b981';
            } else if (status.includes('STALE') || status.includes('DELAYED')) {
                pill.className = 'badge stale';
                txt.innerText = 'STALE / DELAYED';
                feedStatusEl.innerText = 'DATA DELAYED';
                feedStatusEl.style.color = '#f59e0b';
            } else if (status.includes('CONNECTING')) {
                pill.className = 'badge connecting';
                txt.innerText = 'CONNECTING…';
                feedStatusEl.innerText = 'CONNECTING';
                feedStatusEl.style.color = '#f59e0b';
            } else {
                pill.className = 'badge disconnected';
                txt.innerText = 'DISCONNECTED';
                feedStatusEl.innerText = 'DISCONNECTED';
                feedStatusEl.style.color = '#ef4444';
            }
        }

        function updateIndicatorsUI(ind) {
            if (!ind) return;
            if (ind.trend) {
                const trendEl = document.getElementById('intel-trend');
                trendEl.innerText = ind.trend;
                trendEl.style.color = ind.trend.includes('BULL') ? '#10b981' : (ind.trend.includes('BEAR') ? '#ef4444' : '#94a3b8');
            }
            if (ind.rsi !== undefined && ind.rsi !== null) {
                const rsiEl = document.getElementById('intel-rsi');
                rsiEl.innerText = ind.rsi;
                rsiEl.style.color = ind.rsi >= 70 ? '#ef4444' : (ind.rsi <= 30 ? '#10b981' : '#f8fafc');
            }
            if (ind.macd) {
                const m = ind.macd;
                const macdEl = document.getElementById('intel-macd');
                macdEl.innerText = `${m.macd !== null ? m.macd : '--'} (${m.hist !== null ? (m.hist >= 0 ? '+' : '') + m.hist : '--'})`;
                macdEl.style.color = (m.hist && m.hist >= 0) ? '#10b981' : '#ef4444';
            }
            if (ind.ema9 || ind.ema21 || ind.ema50) {
                document.getElementById('intel-ema').innerText = `${ind.ema9 || '--'} / ${ind.ema21 || '--'} / ${ind.ema50 || '--'}`;
            }
            if (ind.atr !== undefined && ind.atr !== null) {
                document.getElementById('intel-atr').innerText = ind.atr;
            }
            if (ind.support !== undefined && ind.resistance !== undefined) {
                const prefix = currentMarket === 'crypto' ? '$' : '₹';
                document.getElementById('intel-sr').innerText = `S:${prefix}${ind.support} | R:${prefix}${ind.resistance}`;
            }
        }

        function updateSetupUI(setup) {
            const card = document.getElementById('signal-card');
            const dir = document.getElementById('signal-direction');
            const created = document.getElementById('signal-created');
            const statusEl = document.getElementById('val-sig-status');
            const sigIdEl = document.getElementById('val-sig-id');

            if (!setup || !setup.direction || setup.direction === 'NO TRADE') {
                card.className = 'signal-box neutral';
                dir.innerText = 'NO VALID SETUP';
                created.innerText = 'Strict institutional rules: Waiting for setup';
                statusEl.innerText = 'NO VALID TRADE SETUP';
                statusEl.style.color = 'var(--text-muted)';
                sigIdEl.innerText = '—';
                document.getElementById('sig-entry').innerText = '--';
                document.getElementById('sig-sl').innerText = '--';
                document.getElementById('sig-tp1').innerText = '--';
                document.getElementById('sig-tp2').innerText = '--';
                document.getElementById('sig-atr').innerText = '--';
                return;
            }

            const prefix = currentMarket === 'crypto' ? '$' : '₹';
            const isLong = setup.direction === 'LONG';
            card.className = 'signal-box ' + (isLong ? 'long' : 'short');
            dir.innerText = setup.direction;
            created.innerText = `Strength Score: ${setup.strength_score || '--'} / 100`;
            statusEl.innerText = `${setup.direction} ACTIVE`;
            statusEl.style.color = isLong ? '#10b981' : '#ef4444';
            sigIdEl.innerText = setup.signal_id || 'LOCKED-SETUP';

            document.getElementById('sig-entry').innerText = prefix + Number(setup.entry_price).toLocaleString();
            document.getElementById('sig-sl').innerText = prefix + Number(setup.stop_loss).toLocaleString();
            document.getElementById('sig-tp1').innerText = prefix + Number(setup.target_1).toLocaleString();
            document.getElementById('sig-tp2').innerText = prefix + Number(setup.target_2).toLocaleString();
            document.getElementById('sig-atr').innerText = setup.initial_atr || '--';
            document.getElementById('sig-rr').innerText = `1 : ${setup.initial_risk_reward || '1.5'}`;
        }

        function renderCandles(candles) {
            if (!candles || !candles.length) return;
            rawCandles = candles;
            if (candleSeries && volumeSeries) {
                const cData = [];
                const vData = [];
                for (const c of candles) {
                    const t = formatCandleTime(c.start_time_ms || c.timestamp);
                    const o = Number(c.open);
                    const h = Number(c.high);
                    const l = Number(c.low);
                    const cl = Number(c.close);
                    const v = Number(c.volume || 0);
                    if (Number.isFinite(t) && Number.isFinite(o) && Number.isFinite(h) && Number.isFinite(l) && Number.isFinite(cl)) {
                        cData.push({ time: t, open: o, high: h, low: l, close: cl });
                        vData.push({ time: t, value: v, color: cl >= o ? 'rgba(16, 185, 129, 0.4)' : 'rgba(239, 68, 68, 0.4)' });
                    }
                }
                cData.sort((a, b) => a.time - b.time);
                vData.sort((a, b) => a.time - b.time);

                // Deduplicate times
                const cleanC = [];
                const cleanV = [];
                const seen = new Set();
                for (let i = 0; i < cData.length; i++) {
                    if (!seen.has(cData[i].time)) {
                        seen.add(cData[i].time);
                        cleanC.push(cData[i]);
                        cleanV.push(vData[i]);
                    }
                }

                candleSeries.setData(cleanC);
                volumeSeries.setData(cleanV);
                lwChart.timeScale().fitContent();
            } else {
                // Fallback Plotly rendering
                const dates = candles.map(c => c.timestamp);
                const trace = {
                    x: dates, open: candles.map(c => c.open), high: candles.map(c => c.high),
                    low: candles.map(c => c.low), close: candles.map(c => c.close),
                    type: 'candlestick',
                    increasing: { line: { color: '#10b981' } },
                    decreasing: { line: { color: '#ef4444' } }
                };
                Plotly.react('chart-mount', [trace], {
                    paper_bgcolor: '#111827', plot_bgcolor: '#111827',
                    margin: { t: 20, r: 20, b: 30, l: 50 },
                    xaxis: { color: '#94a3b8', gridcolor: '#1e293b', rangeslider: { visible: false } },
                    yaxis: { color: '#94a3b8', gridcolor: '#1e293b' }
                });
            }
        }

        function onAssetOrTimeframeChange() {
            if (eventSource) {
                eventSource.close();
                eventSource = null;
            }
            const symbol = document.getElementById('asset-select').value;
            const timeframe = document.getElementById('timeframe-select').value;
            const marketType = document.getElementById('crypto-market-type').value;

            document.getElementById('val-price').innerText = '—';
            document.getElementById('val-ex-time').innerText = 'Fetching validated candles…';
            document.getElementById('val-feed-status').innerText = 'CONNECTING…';

            // Initial REST fetch for immediate historical candles
            const endpoint = (currentMarket === 'crypto')
                ? `/api/live?symbol=${encodeURIComponent(symbol)}&interval=${encodeURIComponent(timeframe)}&market_type=${encodeURIComponent(marketType)}`
                : `/api/indian_chart?symbol=${encodeURIComponent(symbol)}&interval=${encodeURIComponent(timeframe)}`;

            fetch(endpoint, { cache: 'no-store' })
                .then(res => res.json())
                .then(data => {
                    if (data.candles && data.candles.length) {
                        renderCandles(data.candles);
                    }
                    if (data.last_price) {
                        updatePriceDisplay(data.last_price);
                    }
                    if (data.indicators) {
                        updateIndicatorsUI(data.indicators);
                    }
                    updateStatusBadge(data.data_status || data.status, data.latency_ms || 25);
                    const sessionMsg = data.session_status || data.market_status || 'Live Data Feed';
                    document.getElementById('val-session').innerText = `${data.provider || 'Binance'} · ${sessionMsg}`;
                    document.getElementById('val-ex-time').innerText = `Last candle: ${data.exchange_timestamp_utc ? new Date(data.exchange_timestamp_utc).toLocaleTimeString() : 'Current'}`;
                    updateSetupUI(data.setup);

                    // Establish real-time SSE stream
                    connectSSE(symbol, timeframe, currentMarket);
                })
                .catch(err => {
                    console.error('Initial fetch failed:', err);
                    updateStatusBadge('DISCONNECTED', 0);
                    // Still attempt SSE connection
                    connectSSE(symbol, timeframe, currentMarket);
                });
        }

        function connectSSE(symbol, interval, market) {
            if (eventSource) {
                eventSource.close();
            }
            const sseUrl = `/api/stream?symbol=${encodeURIComponent(symbol)}&interval=${encodeURIComponent(interval)}&market=${encodeURIComponent(market)}`;
            eventSource = new EventSource(sseUrl);

            eventSource.onopen = () => {
                updateStatusBadge('CONNECTED', 20);
            };

            eventSource.onmessage = (event) => {
                if (!event.data) return;
                try {
                    const msg = JSON.parse(event.data);
                    const p = msg.payload || {};
                    if (p.price) {
                        updatePriceDisplay(p.price);
                    }
                    if (p.latency_ms !== undefined) {
                        document.getElementById('badge-latency').innerText = `⚡ ${Math.round(p.latency_ms)}ms`;
                    }
                    if (p.status) {
                        updateStatusBadge(p.status, p.latency_ms);
                    }
                    if (p.indicators) {
                        updateIndicatorsUI(p.indicators);
                    }
                    if (p.active_candle && candleSeries) {
                        const ac = p.active_candle;
                        const t = formatCandleTime(ac.start_time_ms || ac.timestamp);
                        const o = Number(ac.open);
                        const h = Number(ac.high);
                        const l = Number(ac.low);
                        const c = Number(ac.close);
                        const v = Number(ac.volume || 0);
                        if (Number.isFinite(t) && Number.isFinite(o) && Number.isFinite(h) && Number.isFinite(l) && Number.isFinite(c)) {
                            candleSeries.update({ time: t, open: o, high: h, low: l, close: c });
                            if (volumeSeries) {
                                volumeSeries.update({ time: t, value: v, color: c >= o ? 'rgba(16, 185, 129, 0.4)' : 'rgba(239, 68, 68, 0.4)' });
                            }
                        }
                    }
                    if (p.setup) {
                        updateSetupUI(p.setup);
                    }
                } catch (e) {
                    console.warn('SSE message parse error:', e);
                }
            };

            eventSource.onerror = () => {
                updateStatusBadge('STALE DATA', 0);
            };
        }

        function fetchBoardSetups() {
            fetch('/api/board_setups?market=' + currentMarket)
                .then(r => r.json())
                .then(data => {
                    const tbody = document.getElementById('board-setups-body');
                    if (!data.setups || !data.setups.length) {
                        tbody.innerHTML = '<tr><td colspan="11" style="text-align:center; padding:20px; color:#94a3b8;">No qualified setups found. Capital preserved.</td></tr>';
                        return;
                    }
                    const prefix = currentMarket === 'crypto' ? '$' : '₹';
                    tbody.innerHTML = data.setups.map((s, idx) => `
                        <tr>
                            <td>#${idx + 1}</td>
                            <td><strong>${s.symbol}</strong></td>
                            <td>${s.exchange}</td>
                            <td style="color:${s.direction === 'LONG' ? '#10b981' : '#ef4444'}; font-weight:700;">${s.direction}</td>
                            <td>${s.timeframe}</td>
                            <td><span class="rank-pill rank-good">${s.strength_score} / 100</span></td>
                            <td>${prefix}${Number(s.entry_price).toLocaleString()}</td>
                            <td style="color:#ef4444;">${prefix}${Number(s.stop_loss).toLocaleString()}</td>
                            <td style="color:#10b981;">${prefix}${Number(s.target_1).toLocaleString()}</td>
                            <td>1 : ${s.initial_risk_reward}</td>
                            <td>${s.status}</td>
                        </tr>
                    `).join('');
                });
        }

        function fetchTesterStatus() {
            fetch('/api/tester_status')
                .then(r => r.json())
                .then(sess => {
                    const el = document.getElementById('tester-session-info');
                    if (!sess || !sess.session_id) {
                        el.innerHTML = 'No active forward-testing session.';
                        return;
                    }
                    el.innerHTML = `
                        <strong>Session:</strong> ${sess.session_id} | 
                        <strong>Status:</strong> <span style="color:#10b981;">${sess.status}</span> | 
                        <strong>Signals Monitored:</strong> ${sess.signals ? sess.signals.length : 0} | 
                        <strong>Remaining:</strong> ${sess.remaining_minutes || 0} min
                    `;
                });
        }

        function startForwardTest(duration) {
            fetch('/api/tester_start?duration=' + duration)
                .then(r => r.json())
                .then(sess => {
                    alert('Forward test session started: ' + sess.session_id);
                    fetchTesterStatus();
                });
        }

        // Initialize chart and stream on DOM ready
        window.addEventListener('DOMContentLoaded', () => {
            initLightweightChart();
            onAssetOrTimeframeChange();
        });
    </script>
</body>
</html>
"""


class DashboardHandler(SimpleHTTPRequestHandler):
    def _send_security_headers(self):
        for k, v in security.get_security_headers().items():
            self.send_header(k, v)

    def _send_json(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(json.dumps(data).encode("utf-8"))

    def do_GET(self):
        client_ip = self.client_address[0] if self.client_address else "127.0.0.1"
        if not security.check_rate_limit(client_ip, max_requests=120, window_seconds=60):
            self._send_json({"error": "Rate limit exceeded. Please wait a moment."}, status=429)
            return

        try:
            self._route_get()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            return
        except Exception as exc:
            sys.stderr.write(f"[CryptoPilot Server Error]: {exc}\n")
            try:
                self._send_json({"error": "Internal server error"}, status=500)
            except Exception:
                pass

    def _route_get(self):
        # 1. Local JavaScript Bundles
        if self.path == "/lightweight-charts.js":
            js_path = ROOT / "dashboard" / "lightweight-charts.js"
            if js_path.exists():
                payload = js_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Cache-Control", "public, max-age=86400")
                self._send_security_headers()
                self.end_headers()
                self.wfile.write(payload)
                return
            else:
                self._send_json({"error": "Lightweight charts JS missing"}, status=404)
                return

        elif self.path == "/plotly.min.js":
            import plotly
            asset = Path(plotly.__file__).resolve().parent / "package_data" / "plotly.min.js"
            try:
                payload = asset.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Cache-Control", "public, max-age=86400")
                self._send_security_headers()
                self.end_headers()
                self.wfile.write(payload)
            except OSError:
                self._send_json({"error": "Plotly JavaScript bundle is unavailable"}, status=503)

        elif self.path == "/" or self.path.startswith("/index.html"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(HTML_TEMPLATE.encode("utf-8"))

        # 2. Server-Sent Events (SSE) Real-Time Push Stream
        elif self.path.startswith("/api/stream"):
            query = parse_qs(urlparse(self.path).query)
            symbol = security.sanitize_string(query.get("symbol", ["BTCUSDT"])[0], max_length=20).upper()
            interval = security.sanitize_string(query.get("interval", ["5m"])[0], max_length=10).lower()
            market = security.sanitize_string(query.get("market", ["crypto"])[0], max_length=20).lower()

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self._send_security_headers()
            self.end_headers()

            if market == "crypto":
                sub_q = ws_engine.subscribe()
                try:
                    # Initial immediate snapshot
                    snap = ws_engine.get_snapshot(symbol, interval)
                    self.wfile.write(f"data: {json.dumps({'type': 'snapshot', 'payload': snap})}\n\n".encode("utf-8"))
                    self.wfile.flush()

                    last_push = time.time()
                    while True:
                        try:
                            item = sub_q.get(timeout=1.0)
                            if item.get("symbol") == symbol:
                                snap = ws_engine.get_snapshot(symbol, interval)
                                self.wfile.write(f"data: {json.dumps({'type': 'tick', 'payload': snap})}\n\n".encode("utf-8"))
                                self.wfile.flush()
                                last_push = time.time()
                        except queue.Empty:
                            # Periodic heartbeat & indicator sync
                            if time.time() - last_push > 3.0:
                                snap = ws_engine.get_snapshot(symbol, interval)
                                self.wfile.write(f"data: {json.dumps({'type': 'heartbeat', 'payload': snap})}\n\n".encode("utf-8"))
                                self.wfile.flush()
                                last_push = time.time()
                except (BrokenPipeError, ConnectionResetError):
                    pass
                finally:
                    ws_engine.unsubscribe(sub_q)
            else:
                # Indian Market Poll-and-Push stream
                try:
                    while True:
                        ind_chart = indian_adapter.fetch_indian_klines(symbol=symbol, interval=interval)
                        candles = ind_chart.get("candles", [])
                        last_p = ind_chart.get("last_price") or (candles[-1]["close"] if candles else None)
                        indicators = compute_indian_indicators(candles)
                        payload = {
                            "symbol": symbol,
                            "interval": interval,
                            "status": ind_chart.get("data_status", "CONNECTED"),
                            "price": last_p,
                            "latency_ms": 15.0,
                            "active_candle": candles[-1] if candles else None,
                            "indicators": indicators,
                            "setup": scanner_engine.scan_candidate(symbol, "NSE", "indian_equity", interval, candles[:-1]) if len(candles) > 1 else None
                        }
                        self.wfile.write(f"data: {json.dumps({'type': 'indian_tick', 'payload': payload})}\n\n".encode("utf-8"))
                        self.wfile.flush()
                        time.sleep(2.5)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        # 3. REST Initial Snapshot for Crypto
        elif self.path.startswith("/api/live"):
            query = parse_qs(urlparse(self.path).query)
            symbol = security.sanitize_string(query.get("symbol", ["BTCUSDT"])[0], max_length=20).upper()
            interval = security.sanitize_string(query.get("interval", ["5m"])[0], max_length=10).lower()
            market_type = security.sanitize_string(query.get("market_type", ["spot"])[0], max_length=20).lower()
            if market_type not in {"spot", "futures"}:
                market_type = "spot"

            live_payload = live_binance.fetch_live_klines(symbol=symbol, interval=interval, limit=100, market_type=market_type)
            
            # Seed websocket cache with historical candles
            if live_payload.get("candles"):
                ws_engine.seed_candles(symbol, interval, live_payload["candles"])

            # Refresh snapshot with newly seeded historical candles
            snap = ws_engine.get_snapshot(symbol, interval)

            # Use instantaneous WebSocket price if available
            if snap.get("price"):
                live_payload["last_price"] = snap["price"]
                live_payload["latency_ms"] = snap.get("latency_ms", 25.0)
            else:
                live_payload["last_price"] = live_payload["candles"][-1]["close"] if live_payload["candles"] else None

            # Attach real-time computed indicators
            live_payload["indicators"] = snap.get("indicators") or {}

            if live_payload.get("is_live"):
                update_live_signal_lifecycles(symbol, market_type, interval, live_payload["candles"])
            closed_candles = [c for c in live_payload["candles"] if c.get("is_closed")]
            tick_size = live_binance.get_tick_size(symbol, market_type) if live_payload.get("is_live") else None
            live_payload["setup"] = scanner_engine.scan_candidate(
                symbol, "Binance", market_type, interval, closed_candles, tick_size=tick_size
            ) if live_payload.get("is_live") else None

            self._send_json(live_payload)

        # 4. REST Initial Snapshot for Indian Markets (NSE)
        elif self.path.startswith("/api/indian_chart"):
            query = parse_qs(urlparse(self.path).query)
            symbol = security.sanitize_string(query.get("symbol", ["NIFTY50"])[0], max_length=20).upper()
            interval = security.sanitize_string(query.get("interval", ["5m"])[0], max_length=10).lower()

            ind_chart = indian_adapter.fetch_indian_klines(symbol=symbol, interval=interval)
            candles = ind_chart.get("candles", [])
            ind_chart["last_price"] = ind_chart.get("last_price") or (candles[-1]["close"] if candles else None)
            ind_chart["indicators"] = compute_indian_indicators(candles)
            closed_candles = candles[:-1] if len(candles) > 1 else candles
            ind_chart["setup"] = scanner_engine.scan_candidate(
                symbol, "NSE", "indian_equity", interval, closed_candles
            ) if ind_chart.get("data_status") == "LIVE DATA CONNECTED" else None
            ind_chart["exchange_timestamp_utc"] = candles[-1]["timestamp"] if candles else None

            self._send_json(ind_chart)

        # 5. Opportunity Scanner Ranked Setups
        elif self.path.startswith("/api/board_setups"):
            query = parse_qs(urlparse(self.path).query)
            market = security.sanitize_string(query.get("market", ["crypto"])[0], max_length=20).lower()
            sort_val = security.sanitize_string(query.get("sort", ["strongest"])[0], max_length=20)
            setups = scanner_engine.get_all_ranked_setups(sort_by=sort_val, market_filter=market)
            self._send_json({"setups": setups})

        # 6. Forward Testing Engine Controls
        elif self.path.startswith("/api/tester_start"):
            duration = 60
            if "duration=" in self.path:
                try:
                    raw_dur = security.sanitize_string(self.path.split("duration=")[1].split("&")[0], max_length=10)
                    duration = int(raw_dur)
                except Exception:
                    duration = 60
            sess = forward_engine.start_session(duration_minutes=duration)
            top_setups = scanner_engine.get_all_ranked_setups(sort_by="strongest")
            for setup in top_setups[:5]:
                forward_engine.register_signal_for_monitoring(sess["session_id"], setup)
            self._send_json(sess)

        elif self.path.startswith("/api/tester_status"):
            sess = forward_engine.get_current_session()
            if sess:
                signals = forward_engine.get_session_signals(sess["session_id"])
                sess["signals"] = signals
                sess["shutdown_status"] = {
                    "action": shutdown_manager.post_test_action,
                    "shutdown_in_progress": shutdown_manager.shutdown_in_progress,
                    "countdown_remaining": shutdown_manager.countdown_remaining
                }
            self._send_json(sess or {})

        elif self.path.startswith("/api/set_shutdown_action"):
            act = "KEEP_RUNNING"
            if "action=" in self.path:
                act = security.sanitize_string(self.path.split("action=")[1].split("&")[0], max_length=30)
            ok, msg = shutdown_manager.set_post_test_action(act)
            self._send_json({"success": ok, "message": msg})

        elif self.path.startswith("/api/cancel_shutdown"):
            ok, msg = shutdown_manager.cancel_shutdown()
            self._send_json({"success": ok, "message": msg})

        else:
            self._send_json({"error": "Endpoint not found"}, status=404)


def run_server():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), DashboardHandler)
    print(f"CryptoPilot Terminal V8 serving at http://localhost:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    run_server()
