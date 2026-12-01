#!/bin/bash
# かよちん：12月のサイトマップと今日の記事が取れるか
set -u
O=$1; mkdir -p $O
UA='Mozilla/5.0 (compatible; KEIBA-personal/0.1)'
for u in "https://kayochinkeiba.com/sitemap-posttype-post.202612.xml" "https://kayochinkeiba.com/sitemap.xml" "https://kayochinkeiba.com/261201ooi/" "https://kayochinkeiba.com/"; do
  curl -s -L -A "$UA" "$u" -o p.html -w "$u %{http_code} %{size_download}\n" >> $O/codes.txt
  grep -o '<loc>[^<]*</loc>' p.html | tail -5 >> $O/codes.txt
  grep -o 'href="https://kayochinkeiba.com/26120[^"]*"' p.html | sort -u | head -10 >> $O/codes.txt
  sleep 3
done
