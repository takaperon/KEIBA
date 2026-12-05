#!/bin/bash
# デイリー うま屋：チャンピオンズカップ（中京11R、12/6）のページ
set -u
O=$1; mkdir -p $O
pip install -q beautifulsoup4 lxml >/dev/null 2>&1
for id in 202607050211 202607040211 202607060211; do
  curl -s -A 'Mozilla/5.0 (compatible; KEIBA-personal/0.1)' "https://www.daily.co.jp/umaya/race/shutsuba.shtml?race_id=$id" -o p.html -w "$id %{http_code} %{size_download}\n" >> $O/codes.txt
  python3 -c "
import sys;sys.path.insert(0,'.')
from keiba import daily
from bs4 import BeautifulSoup
h=open('p.html',encoding='utf-8',errors='replace').read();p=daily.parse(h)
s=BeautifulSoup(h,'lxml');print('$id',(s.title.get_text(strip=True) if s.title else '')[:60],p['date'],len(p['rows']),list(p['rows'].items())[:3])
for tb in s.find_all('table')[:6]:
    tr=tb.find_all('tr')
    if tr: print('  表',[x.get_text('',strip=True)[:8] for x in tr[0].find_all(['th','td'])][:8])
" >> $O/daily_cc.txt
  sleep 4
done
