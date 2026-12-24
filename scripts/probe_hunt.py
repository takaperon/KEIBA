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
V = [f'{N}/api/api_get_nar_odds.html?pid=api_get_nar_odds&input=UTF-8&output=json&race_id={rid}&type=4&action=init&compress=0',
     f'{N}/api/api_get_nar_odds.html?pid=api_get_nar_odds&input=UTF-8&output=json&race_id={rid}&type=5&action=init&compress=0',
     f'{N}/api/api_get_nar_odds.html?race_id={rid}&type=5&action=init',
     f'{N}/api/api_get_nar_odds.html?race_id={rid}&type=b5&action=init&compress=0']
for u in V:
    try:
        b = get(u)
        print('URL', u.split('?')[1][:90], 'len', len(b))
        try:
            j = json.loads(b)
            def walk(x, path='', depth=0):
                if depth > 4: return
                if isinstance(x, dict):
                    ks = list(x.keys())
                    print('   ', path, 'dict keys', ks[:6], 'n', len(ks))
                    for k in ks[:2]: walk(x[k], path + '/' + str(k), depth + 1)
                elif isinstance(x, list):
                    print('   ', path, 'list n', len(x), json.dumps(x[:3], ensure_ascii=False)[:150])
                else:
                    print('   ', path, repr(x)[:80])
            walk(j)
        except Exception:
            print('   not json:', b[:200].replace('\n', ' '))
    except Exception as e:
        print('ERR', u, e)
for t in ('b4', 'b5'):
    b = get(f'{N}/odds/index.html?type={t}&race_id={rid}')
    print('PAGE', t, 'len', len(b), 'api refs', sorted(set(re.findall(r'api_get_nar_odds[^"\' ]{0,120}', b)))[:5], 'odds cells', len(re.findall(r'class="Odds', b)))
