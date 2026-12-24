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
for t in ('1', '2', '3', '4', '5', '6', '7', '8', 'b1', 'b4', 'b5'):
    try:
        j = json.loads(get(f'{N}/api/api_get_nar_odds.html?race_id={rid}&type={t}&action=update'))
        d = j.get('data') if isinstance(j.get('data'), dict) else {}
        a = j.get('ary_odds') or (d.get('odds') if d else None)
        print(f'type={t} keys={list(j.keys())[:8]} status={j.get("odds_status") or j.get("status")}')
        if isinstance(a, dict):
            ks = list(a.keys())[:4]
            print('   ary keys sample', ks, 'n', len(a))
            for k in ks[:2]:
                v = a[k]
                print('   ', k, json.dumps(v, ensure_ascii=False)[:200])
        else:
            print('   raw', json.dumps(j, ensure_ascii=False)[:300])
    except Exception as e:
        print('type', t, 'ERR', e)
