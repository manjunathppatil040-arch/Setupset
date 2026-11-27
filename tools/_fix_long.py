from pathlib import Path
p=Path(r'C:\Users\Manjunath\Desktop\hackers\src\prediction\lifecycle_monitor.py')
s=p.read_text(encoding='utf-8')
s=s.replace('direction == LONG', 'direction == "LONG"').replace('direction == SHORT', 'direction == "SHORT"')
p.write_text(s, encoding='utf-8')
print('ok')
