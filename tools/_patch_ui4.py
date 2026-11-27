from pathlib import Path
p=Path(r'C:\Users\Manjunath\Desktop\hackers\dashboard\app.py')
s=p.read_text(encoding='utf-8')
old='''  </div>
</div>
<script>
const $=id=>document.getElementById(id);'''
new='''  </div>

  <div id="tab-extra" style="display:none">
    <div id="extra-scanner" class="panel" style="display:none">
      <h2>Market Scanner <span class="small muted" id="scanner-meta">—</span></h2>
      <div style="overflow:auto"><table><thead><tr><th>Symbol</th><th>Price</th><th>24h%</th><th>Quote Vol</th><th>Liquidity</th><th>Strongest Setup</th></tr></thead><tbody id="scanner-body"><tr><td colspan="6" class="muted">Loading...</td></tr></tbody></table></div>
    </div>
    <div id="extra-analytics" class="panel" style="display:none">
      <h2>Strategy Analytics</h2>
      <div id="analytics-box" class="muted">Loading...</div>
    </div>
    <div id="extra-settings" class="panel" style="display:none">
      <h2>Settings</h2>
      <div id="settings-box" class="muted">Loading...</div>
    </div>
  </div>
</div>
<script>
const $=id=>document.getElementById(id);'''
if old not in s:
    print('not found')
else:
    p.write_text(s.replace(old,new),encoding='utf-8')
    print('ok')
