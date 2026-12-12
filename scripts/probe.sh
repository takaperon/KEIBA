#!/bin/bash
# 2026-12-12：中央（JRA）が 12/8〜 403。原因の確認（同じ UA で各1回だけ）と、netkeiba の中央出馬表が取れるか
set -u
O=$1; mkdir -p $O
UA='Mozilla/5.0 (compatible; KEIBA-personal/0.1; +https://github.com/takaperon)'
curl -s -A "$UA" https://www.jra.go.jp/robots.txt -o $O/jra_robots.txt -w "robots %{http_code}\n" >> $O/codes.txt; sleep 4
curl -s -A "$UA" https://www.jra.go.jp/ -o $O/jra_top.html -D $O/jra_top.hdr -w "top %{http_code} %{size_download}\n" >> $O/codes.txt; sleep 4
curl -s -A "$UA" -d 'cname=pw01dli00/F3' https://www.jra.go.jp/JRADB/accessD.html -o $O/jra_d.html -D $O/jra_d.hdr -w "accessD %{http_code} %{size_download}\n" >> $O/codes.txt; sleep 4
curl -s -A "$UA" https://race.netkeiba.com/robots.txt -o $O/nk_robots.txt -w "nk_robots %{http_code}\n" >> $O/codes.txt; sleep 4
curl -s -A "$UA" "https://race.netkeiba.com/top/race_list_sub.html?kaisai_date=20261212" -o $O/nk_list.html -w "nk_list %{http_code} %{size_download}\n" >> $O/codes.txt
head -c 1500 $O/jra_d.html > $O/jra_d_head.txt; head -c 1500 $O/jra_top.html > $O/jra_top_head.txt
grep -o 'race_id=[0-9]*' $O/nk_list.html | sort -u | head -40 > $O/nk_ids.txt
rm -f $O/jra_top.html $O/jra_d.html
