"""probe：nar.netkeiba のオッズAPIの type ごとの形（組番とオッズの形だけ表示。馬名は出さない）。3秒間隔・十数リクエスト。"""
import json, re, time, datetime, urllib.request
UA = 'Mozilla/5.0 (compatible; KEIBA-personal/0.1; +https://github.com/takaperon)'
N = 'https://nar.netkeiba.com'
def get(u):
    time.sleep(3)
    with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=30) as r:
        return r.read().decode('utf-8', 'replace')
day = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime('%Y%m%d')
h = get(f'{N}/top/race_list_sub.html?kaisai_date={day}')
ids = sorted({x for x in re.findall(r'race_id=(\d{12})', h) if x[4:6] != '65'})
print('races today', len(ids), ids[:3], ids[-3:])
rid = ids[-1] if ids else None
for t in ('b4', 'b5'):
    b = get(f'{N}/odds/index.html?type={t}&race_id={rid}')
    ms = [m.start() for m in re.finditer(r'class="Odds', b)]
    print('PAGE', t, 'cells', len(ms), 'title?', re.findall(r'<title>([^<]*)', b)[:1])
    for st in ms[12:15] + ms[-2:]:
        seg = b[max(0, st - 700): st + 250]
        seg = re.sub(r'<span class="HorseName.*?</span>', '[名]', seg, flags=re.S)
        seg = re.sub(r'\s+', ' ', seg)
        print('  ---', seg[-950:])
    print('  update time', re.findall(r'(\d+:\d+)\s*現在', b)[:3], 'official?', re.findall(r'(締切|確定|発売中)', b)[:3])
