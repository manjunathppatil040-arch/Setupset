from pathlib import Path
p=Path(r'C:\Users\Manjunath\Desktop\hackers\dashboard\app.py')
s=p.read_text(encoding='utf-8')

old_header = '''  <div class="header">
    <div><h1>CryptoPilot AI</h1><div class="sub">Institutional Quantitative Terminal • Real OHLCV • Best Trained Models</div></div>
    <div style="text-align:right"><div id="feed" class="badge warn">CONNECTING</div><div class="sub" id="updated">—</div></div>
  </div>

  <div class="toolbar">
    <button class="btn active" id="m-crypto" onclick="setMarket('crypto')">Crypto</button>
    <button class="btn" id="m-indian" onclick="setMarket('indian')">Indian</button>
    <span style="width:1px;height:28px;background:var(--line)"></span>
    <select id="symbol" onchange="onSymbolChange()"></select>
    <div id="tf-btns" style="display:flex;gap:6px;flex-wrap:wrap"></div>
    <span style="flex:1"></span>
    <button class="btn active" id="t-overview" onclick="showTab('overview')">Dashboard</button>
    <button class="btn" id="t-setups" onclick="showTab('setups')">All Setups</button>
  </div>'''

new_header = '''  <div class="header">
    <div><h1>CryptoPilot AI</h1><div class="sub">Institutional Quantitative Terminal • Real OHLCV • Automated Scanning</div></div>
    <div style="text-align:right;display:flex;gap:8px;align-items:center;flex-wrap:wrap;justify-content:flex-end">
      <div id="feed" class="badge warn">CONNECTING</div>
      <div class="badge" id="feed-health">Feed: —</div>
      <div class="sub" id="updated">Last updated: —</div>
      <button class="btn" onclick="refreshNow()">Refresh Now</button>
      <button class="btn active" id="auto-btn" onclick="toggleAutoRefresh()">Auto Refresh: ON</button>
      <select id="refresh-interval" onchange="setRefreshInterval()" title="Refresh interval"><option value="15000">15s</option><option value="30000">30s</option><option value="45000" selected>45s</option><option value="60000">60s</option><option value="120000">120s</option></select>
      <button class="btn" id="theme-btn" onclick="toggleTheme()">Light Mode</button>
    </div>
  </div>

  <div class="nav" id="main-nav">
    <button class="btn active" data-nav="overview" onclick="navTo('overview')">Overview</button>
    <button class="btn" data-nav="live" onclick="navTo('live')">Live Setups</button>
    <button class="btn" data-nav="strongest" onclick="navTo('strongest')">Strongest Setups</button>
    <button class="btn" data-nav="active" onclick="navTo('active')">Active Setups</button>
    <button class="btn" data-nav="completed" onclick="navTo('completed')">Completed Setups</button>
    <button class="btn" data-nav="scanner" onclick="navTo('scanner')">Market Scanner</button>
    <button class="btn" data-nav="analytics" onclick="navTo('analytics')">Strategy Analytics</button>
    <button class="btn" data-nav="settings" onclick="navTo('settings')">Settings</button>
  </div>

  <div class="toolbar">
    <button class="btn active" id="m-crypto" onclick="setMarket('crypto')">Crypto</button>
    <button class="btn" id="m-indian" onclick="setMarket('indian')">Indian</button>
    <span style="width:1px;height:28px;background:var(--line)"></span>
    <select id="symbol" onchange="onSymbolChange()"></select>
    <div id="tf-btns" style="display:flex;gap:6px;flex-wrap:wrap"></div>
    <span style="flex:1"></span>
    <span class="small muted" id="scan-status">Scanner: —</span>
  </div>'''

if old_header not in s:
    print('not found')
else:
    p.write_text(s.replace(old_header, new_header), encoding='utf-8')
    print('ok')
