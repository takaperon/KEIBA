#!/bin/bash
# 2026-12-13：中央の新馬の血統（父・母父）を netkeiba の馬柱ページから取れるか（2リクエスト）
set -u
O=$1; mkdir -p $O
UA='Mozilla/5.0 (compatible; KEIBA-personal/0.1; +https://github.com/takaperon)'
RID=$(curl -s -A "$UA" "https://race.netkeiba.com/top/race_list_sub.html?kaisai_date=20261213" | grep -o 'race_id=202607[0-9]\{4\}05' | head -1 | cut -d= -f2)
echo "rid $RID" >> $O/codes.txt; sleep 4
curl -s -A "$UA" "https://race.netkeiba.com/race/shutuba_past.html?race_id=$RID" -o $O/nk_past.html -w "past %{http_code} %{size_download}\n" >> $O/codes.txt
