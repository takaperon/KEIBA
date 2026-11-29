#!/bin/bash
# BN-5：かよちん・水分ボンバーのばんえいのページが今のパーサで読めるか
set -u
O=$1; mkdir -p $O
pip install -q beautifulsoup4 lxml >/dev/null 2>&1
UA='Mozilla/5.0 (compatible; KEIBA-personal/0.1)'
curl -s -A "$UA" "https://kayochinkeiba.com/261123obihiro/" -o k.html -w "kayo %{http_code}\n" >> $O/codes.txt; sleep 3
curl -s -A "$UA" "https://nar.k-ba.net/20261123/" -o d.html -w "sbo_day %{http_code}\n" >> $O/codes.txt; sleep 3
U=$(python3 -c "
import re;h=open('d.html',encoding='utf-8',errors='replace').read()
m=re.search(r'href=\"(//nar\.k-ba\.net/20261123/\d+/10/table\.html)\" title=\"帯広10R予想\"',h);print('https:'+m.group(1) if m else '')")
echo "sbo url $U" >> $O/codes.txt
[ -n "$U" ] && curl -s -A "$UA" "$U" -o s.html -w "sbo_race %{http_code}\n" >> $O/codes.txt
python3 - > $O/ban_ext.txt <<'P'
import sys, re
sys.path.insert(0, '.')
from keiba import ext
k = ext.kayo_post(open('k.html', encoding='utf-8', errors='replace').read())
print('かよちん ばんえい 11/23：レース数', len(k), {r: v for r, v in list(k.items())[9:10]})
h = open('d.html', encoding='utf-8', errors='replace').read()
print('水分ボンバー 日付ページの帯広のリンク数', len(re.findall(r'title="帯広\d+R予想"', h)))
try:
    print('水分ボンバー 帯広10R', ext.sbo_race(open('s.html', encoding='utf-8', errors='replace').read()))
except Exception as e:
    print('sbo err', e)
P
