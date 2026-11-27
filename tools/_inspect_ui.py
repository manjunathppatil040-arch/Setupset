from pathlib import Path
p=Path(r'C:\Users\Manjunath\Desktop\hackers\dashboard\app.py')
t=p.read_text(encoding='utf-8')
for key in ['id="btc"','id="eth"','id="nifty"','id="dir"','id="feed"','id="active-count"']:
    i=t.find(key)
    print('---',key, i)
    print(t[max(0,i-300):i+140])
