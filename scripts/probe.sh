#!/bin/bash
# JRA 出馬表の馬場状態の書き方（今日のもの）
set -u
O=$1; mkdir -p $O
pip install -q beautifulsoup4 lxml >/dev/null 2>&1
python3 - > $O/going.txt <<'P'
import sys, re, urllib.request, time
sys.path.insert(0, '.')
from keiba import jra
UA = 'Mozilla/5.0 (compatible; KEIBA-personal/0.1)'
g = lambda d: jra.decode(urllib.request.urlopen(urllib.request.Request('https://www.jra.go.jp/JRADB/accessD.html', data=d, headers={'User-Agent': UA}), timeout=30).read())
top = g(b'cname=pw01dli00/F3'); time.sleep(3)
c = [x for x in jra.cnames(top, 'pw01drl')][:1]; print('list', c)
h = g(('cname=' + c[0]).encode()); time.sleep(3)
rc = jra.cnames(h, 'pw01dde')[:1]; print('race', rc)
x = g(('cname=' + rc[0]).encode())
d = jra.parse_card(x); print({k: d.get(k) for k in ('going_turf', 'going_dirt', 'weather', 'surface')})
for m in re.finditer(r'class="[^"]*(baba|race_header|turf|durt|weather)[^"]*"', x):
    print(m.start(), re.sub(r'\s+', ' ', x[m.start():m.start() + 300]))
P
