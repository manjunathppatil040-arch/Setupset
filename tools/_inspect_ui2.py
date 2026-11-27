from pathlib import Path
t=Path(r'C:\Users\Manjunath\Desktop\hackers\dashboard\app.py').read_text(encoding='utf-8')
i=t.find('<div class="cards">')
print(repr(t[i:i+900]))
