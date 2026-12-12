#!/bin/bash
# 2026-12-12：中央を netkeiba から取る準備。出馬表1レース・単勝オッズAPI 1回・一覧1回だけ
set -u
O=$1; mkdir -p $O
UA='Mozilla/5.0 (compatible; KEIBA-personal/0.1; +https://github.com/takaperon)'
curl -s -A "$UA" "https://race.netkeiba.com/race/shutuba.html?race_id=202606050311" -o $O/nk_shutuba.html -w "shutuba %{http_code} %{size_download}\n" >> $O/codes.txt; sleep 4
curl -s -A "$UA" "https://race.netkeiba.com/api/api_get_jra_odds.html?race_id=202606050311&type=1&action=update" -o $O/nk_odds.json -w "odds %{http_code} %{size_download}\n" >> $O/codes.txt; sleep 4
curl -s -A "$UA" "https://race.netkeiba.com/top/race_list_sub.html?kaisai_date=20261213" -o $O/nk_list13.html -w "list13 %{http_code} %{size_download}\n" >> $O/codes.txt
