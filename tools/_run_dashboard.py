import os, sys
os.environ.setdefault('CRYPTOPILOT_SCAN_INTERVAL','300')
os.environ.setdefault('CRYPTOPILOT_MAX_SCAN_COINS','10')
sys.path.insert(0, r'C:\Users\Manjunath\Desktop\hackers')
os.chdir(r'C:\Users\Manjunath\Desktop\hackers')
from dashboard.app import run
run('127.0.0.1', 8765)
