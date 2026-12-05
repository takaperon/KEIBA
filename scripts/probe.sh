#!/bin/bash
# JRA が今こちらを断っているか（トップと出馬表の入口だけ）
set -u
O=$1; mkdir -p $O
UA='Mozilla/5.0 (compatible; KEIBA-personal/0.1)'
curl -s -A "$UA" "https://www.jra.go.jp/" -o /dev/null -w "top %{http_code}\n" >> $O/codes.txt; sleep 5
curl -s -A "$UA" -X POST -d 'cname=pw01dli00/F3' "https://www.jra.go.jp/JRADB/accessD.html" -o d.html -w "denma %{http_code} %{size_download}\n" >> $O/codes.txt; sleep 5
curl -s -A "Mozilla/5.0" "https://www.jra.go.jp/" -o /dev/null -w "top(別UA) %{http_code}\n" >> $O/codes.txt
