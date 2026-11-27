from pathlib import Path
p=Path(r'C:\Users\Manjunath\Desktop\hackers\dashboard\app.py')
s=p.read_text(encoding='utf-8')

old_css = '''<style>
:root{--bg:#0b1220;--bg2:#101a2e;--panel:#131f35;--panel2:#18263f;--line:#243754;--text:#e6efff;--muted:#90a4c2;--green:#22c55e;--red:#ef4444;--blue:#38bdf8;--amber:#f59e0b;--cyan:#22d3ee}
*{box-sizing:border-box;margin:0;padding:0;font-family:Inter,Segoe UI,system-ui,sans-serif}
body{background:radial-gradient(1200px 500px at 20% -10%,#162847 0%,transparent 60%),linear-gradient(180deg,#0b1220,#0a111d);color:var(--text);padding:14px}
.wrap{max-width:1600px;margin:0 auto}
.header{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:16px 18px;background:rgba(19,31,53,.92);border:1px solid var(--line);border-radius:14px;margin-bottom:12px;backdrop-filter:blur(6px)}
h1{font-size:1.4rem;color:#7dd3fc;letter-spacing:.2px}.sub{color:var(--muted);font-size:.8rem;margin-top:2px}
.badge{padding:5px 12px;border-radius:999px;font-size:.73rem;font-weight:700;border:1px solid var(--line);background:#0b1220}
.ok{color:var(--green)}.bad{color:var(--red)}.warn{color:var(--amber)}.blue{color:var(--blue)}
.toolbar{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px;align-items:center}
.btn{background:var(--panel);color:var(--text);border:1px solid var(--line);padding:8px 12px;border-radius:10px;cursor:pointer;font-weight:600;font-size:.82rem}
.btn:hover{border-color:#3b82f6}.btn.active{background:#1d4ed8;border-color:#3b82f6}
select,input{background:#0b1220;color:var(--text);border:1px solid var(--line);padding:8px 10px;border-radius:10px;font-size:.82rem}
.cards{display:grid;grid-template-columns:repeat(8,1fr);gap:10px;margin-bottom:12px}
@media(max-width:1400px){.cards{grid-template-columns:repeat(4,1fr)}}@media(max-width:700px){.cards{grid-template-columns:repeat(2,1fr)}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px}
.lbl{font-size:.7rem;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}.val{font-size:1.15rem;font-weight:700;margin-top:4px}
.grid{display:grid;grid-template-columns:1.6fr 1fr;gap:12px;margin-bottom:12px}
@media(max-width:1200px){.grid{grid-template-columns:1fr}}
.panel{background:rgba(19,31,53,.95);border:1px solid var(--line);border-radius:12px;padding:14px}
.panel h2{font-size:.92rem;color:#bae6fd;margin-bottom:10px;display:flex;justify-content:space-between;align-items:center;gap:8px}
.chart-box{position:relative;border:1px solid var(--line);border-radius:10px;overflow:hidden;background:#0f172a}
#chart{height:420px} #rsi-chart{height:110px;border-top:1px solid var(--line)} #macd-chart{height:120px;border-top:1px solid var(--line)}
.legend{position:absolute;top:8px;left:10px;z-index:10;font-size:.74rem;color:#cbd5e1;background:rgba(11,18,32,.72);padding:6px 8px;border-radius:8px;pointer-events:none;line-height:1.5}
table{width:100%;border-collapse:collapse;font-size:.82rem} th,td{padding:9px 7px;border-bottom:1px solid #1d2b42;text-align:left}
th{font-size:.7rem;color:var(--muted);text-transform:uppercase;letter-spacing:.03em} tr:hover td{background:rgba(56,189,248,.04);cursor:pointer}
.pill{padding:2px 8px;border-radius:999px;font-size:.7rem;font-weight:700}.long{background:rgba(34,197,94,.14);color:var(--green)} .short{background:rgba(239,68,68,.14);color:var(--red)}
.muted{color:var(--muted)} .small{font-size:.74rem}
.controls{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}
#detail{display:none;margin-top:12px}.dgrid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}@media(max-width:1000px){.dgrid{grid-template-columns:repeat(2,1fr)}}
.box{background:var(--panel2);border:1px solid var(--line);border-radius:10px;padding:10px}.k{font-size:.71rem;color:var(--muted);text-transform:uppercase}.v{margin-top:3px;font-size:.86rem;white-space:pre-wrap}
.note{color:var(--muted);font-size:.73rem;margin-top:8px}
.split{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px}@media(max-width:900px){.split{grid-template-columns:1fr}}
</style>'''
new_css = '''<style>
:root{--bg:#0b1220;--bg2:#101a2e;--panel:#131f35;--panel2:#18263f;--line:#243754;--text:#e6efff;--muted:#90a4c2;--green:#22c55e;--red:#ef4444;--blue:#38bdf8;--amber:#f59e0b;--cyan:#22d3ee}
[data-theme="light"]{--bg:#f3f7fb;--bg2:#e8eef7;--panel:#ffffff;--panel2:#f8fbff;--line:#d7e3f3;--text:#142033;--muted:#5a6d85;--green:#059669;--red:#dc2626;--blue:#0284c7;--amber:#d97706;--cyan:#0891b2}
*{box-sizing:border-box;margin:0;padding:0;font-family:Inter,Segoe UI,system-ui,sans-serif}
body{background:radial-gradient(1200px 500px at 20% -10%,rgba(56,189,248,.08) 0%,transparent 60%),linear-gradient(180deg,var(--bg),var(--bg2));color:var(--text);padding:14px;transition:background .2s,color .2s}
.wrap{max-width:1600px;margin:0 auto}
.header{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:16px 18px;background:var(--panel);border:1px solid var(--line);border-radius:14px;margin-bottom:12px;backdrop-filter:blur(6px)}
h1{font-size:1.4rem;color:var(--blue);letter-spacing:.2px}.sub{color:var(--muted);font-size:.8rem;margin-top:2px}
.badge{padding:5px 12px;border-radius:999px;font-size:.73rem;font-weight:700;border:1px solid var(--line);background:var(--bg)}
.ok{color:var(--green)}.bad{color:var(--red)}.warn{color:var(--amber)}.blue{color:var(--blue)}
.toolbar{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px;align-items:center}
.btn{background:var(--panel);color:var(--text);border:1px solid var(--line);padding:8px 12px;border-radius:10px;cursor:pointer;font-weight:600;font-size:.82rem}
.btn:hover{border-color:var(--blue)}.btn.active{background:#1d4ed8;border-color:#3b82f6;color:#fff}
[data-theme="light"] .btn.active{background:#2563eb;color:#fff}
select,input{background:var(--bg);color:var(--text);border:1px solid var(--line);padding:8px 10px;border-radius:10px;font-size:.82rem}
.cards{display:grid;grid-template-columns:repeat(8,1fr);gap:10px;margin-bottom:12px}
@media(max-width:1400px){.cards{grid-template-columns:repeat(4,1fr)}}@media(max-width:700px){.cards{grid-template-columns:repeat(2,1fr)}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px}
.lbl{font-size:.7rem;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}.val{font-size:1.15rem;font-weight:700;margin-top:4px}
.grid{display:grid;grid-template-columns:1.6fr 1fr;gap:12px;margin-bottom:12px}
@media(max-width:1200px){.grid{grid-template-columns:1fr}}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px}
.panel h2{font-size:.92rem;color:var(--blue);margin-bottom:10px;display:flex;justify-content:space-between;align-items:center;gap:8px}
.chart-box{position:relative;border:1px solid var(--line);border-radius:10px;overflow:hidden;background:var(--bg)}
#chart{height:420px} #rsi-chart{height:110px;border-top:1px solid var(--line)} #macd-chart{height:120px;border-top:1px solid var(--line)}
.legend{position:absolute;top:8px;left:10px;z-index:10;font-size:.74rem;color:var(--text);background:rgba(0,0,0,.15);padding:6px 8px;border-radius:8px;pointer-events:none;line-height:1.5}
table{width:100%;border-collapse:collapse;font-size:.82rem} th,td{padding:9px 7px;border-bottom:1px solid var(--line);text-align:left}
th{font-size:.7rem;color:var(--muted);text-transform:uppercase;letter-spacing:.03em} tr:hover td{background:rgba(56,189,248,.04);cursor:pointer}
.pill{padding:2px 8px;border-radius:999px;font-size:.7rem;font-weight:700}.long{background:rgba(34,197,94,.14);color:var(--green)} .short{background:rgba(239,68,68,.14);color:var(--red)}
.muted{color:var(--muted)} .small{font-size:.74rem}
.controls{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}
#detail{display:none;margin-top:12px}.dgrid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}@media(max-width:1000px){.dgrid{grid-template-columns:repeat(2,1fr)}}
.box{background:var(--panel2);border:1px solid var(--line);border-radius:10px;padding:10px}.k{font-size:.71rem;color:var(--muted);text-transform:uppercase}.v{margin-top:3px;font-size:.86rem;white-space:pre-wrap}
.note{color:var(--muted);font-size:.73rem;margin-top:8px}
.split{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px}@media(max-width:900px){.split{grid-template-columns:1fr}}
.nav{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
</style>'''
if old_css not in s:
    print('css not found')
else:
    s=s.replace(old_css,new_css)
    p.write_text(s,encoding='utf-8')
    print('ok')
