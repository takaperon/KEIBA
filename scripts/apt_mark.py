"""AM（2026-11-30 オーナー「血統の横に、馬場適性（その日の馬場が得意か）・距離・競馬場で印」）。

馬自身の過去の走り（そのレースより前だけ）から、今日の条件が得意か苦手かの印をつける。
  馬場：今日と同じ馬場の組（良・稍重／重・不良）、距離：同じ芝ダで±200m、競馬場：同じ場（中央は芝ダも同じ）
  ◎＝その条件での3着内率が高く、ほかの条件より明らかに良い。✕＝その条件で何度も走って3着内なし。
基準は検証期間で選び、テスト期間で確かめる。比べるのは「人気から見込まれる3着内率」（同じ人気でも来るか）と複勝回収率。
出力は集計値だけ。使い方：python3 scripts/apt_mark.py jra ／ python3 scripts/apt_mark.py nar nardata
"""
import gzip, json, os, sys, collections
import numpy as np
P = print
MODE = sys.argv[1]
if MODE == 'jra':
    import importlib.util
    sp_ = importlib.util.spec_from_file_location('jm', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'jra_model.py'))
    JM = importlib.util.module_from_spec(sp_); sp_.loader.exec_module(JM)
    races = JM.load()
    TRAIN_END, VALID_END = JM.TRAIN_END, JM.VALID_END
    for r in races:
        r['venue'] = r['place_code'] + r['surface']
        g = r.get('going_turf') if r['surface'] == '芝' else (r.get('going_dirt') or r.get('going_turf'))
        r['gg'] = None if not g else ('重' if g[0] in '重不' else '良')
else:
    D = sys.argv[2]
    TRAIN_END, VALID_END = '20250816', '20251117'
    rs = {}
    for fn in sorted(os.listdir(f'{D}/races')):
        with gzip.open(f'{D}/races/{fn}', 'rt') as f:
            for l in f:
                r = json.loads(l)
                if r['place'] != '65':
                    rs[r['id']] = r
    races = sorted(rs.values(), key=lambda r: (r['date'], r.get('post_time') or '', r['place'], r['rno']))
    for r in races:
        r['venue'] = r['place']
        g = r.get('going') or ''
        r['gg'] = None if not g else ('重' if g[0] in '重不' else '良')
races = sorted(races, key=lambda r: (r['date'], r['rno']))
K3 = {'単勝', '複勝'}
hist = collections.defaultdict(list)  # horse_id -> [(surface, dist, venue, gg, top3)]
rows = []
by = collections.defaultdict(list)
for r in races:
    by[r['date']].append(r)


def rec(xs, f):
    a = [x[4] for x in xs if f(x)]
    return len(a), sum(a)


for day in sorted(by):
    for r in by[day]:
        n = sum(1 for h in r['runners'] if h.get('pos') or h.get('pop'))
        if n < 5:
            continue
        fk = {}
        for p in (r.get('payouts') or {}).get('複勝') or []:
            try:
                fk[int(p['combo'])] = float(p['yen'])
            except Exception:  # noqa
                pass
        for h in r['runners']:
            if not h.get('pos') or not h.get('pop') or not h.get('horse_id'):
                continue
            past = hist.get(h['horse_id'], [])
            if len(past) < 2:
                continue
            t3 = int(h['pos'] <= 3)
            o = {'date': r['date'], 'pop': int(h['pop']), 't3': t3, 'fk': fk.get(h['num'], 0) if t3 else 0, 'np': len(past),
                 'all': (len(past), sum(x[4] for x in past))}
            sf, ds = r.get('surface'), r.get('distance') or 0
            o['dist'] = rec(past, lambda x: x[0] == sf and abs((x[1] or 0) - ds) <= 200)
            o['dist_o'] = rec(past, lambda x: not (x[0] == sf and abs((x[1] or 0) - ds) <= 200))
            o['venue'] = rec(past, lambda x: x[2] == r['venue'])
            o['venue_o'] = rec(past, lambda x: x[2] != r['venue'])
            if r['gg']:
                o['going'] = rec(past, lambda x: x[3] == r['gg'] and x[0] == sf)
                o['going_o'] = rec(past, lambda x: x[3] is not None and x[3] != r['gg'] and x[0] == sf)
                o['gg'] = r['gg']
            rows.append(o)
    for r in by[day]:
        for h in r['runners']:
            if h.get('horse_id') and h.get('pos'):
                hist[h['horse_id']].append((r.get('surface'), r.get('distance'), r['venue'], r['gg'], int(h['pos'] <= 3)))
P(f'{MODE}：{len(races)}レース、印を考える馬（前走2走以上）{len(rows)}頭')
tr = [x for x in rows if x['date'] < TRAIN_END]
exp = collections.defaultdict(list)
for x in tr:
    exp[min(x['pop'], 14)].append(x['t3'])
EXP = {k: np.mean(v) for k, v in exp.items()}
for x in rows:
    x['exp'] = EXP.get(min(x['pop'], 14), 0.1)


def mark(x, c, nmin, rmin, gap, xmin):
    if c not in x:
        return 0
    n, k = x[c]; no, ko = x[c + '_o']
    if n >= nmin and k / n >= rmin and (no == 0 or k / n - ko / no >= gap):
        return 2
    if n >= xmin and k == 0 and x['all'][1] / x['all'][0] >= 0.3:
        return -1
    return 0


def ev(xs):
    if not xs:
        return None
    return dict(n=len(xs), act=np.mean([x['t3'] for x in xs]), exp=np.mean([x['exp'] for x in xs]), fk=np.mean([x['fk'] for x in xs]))


va = [x for x in rows if TRAIN_END <= x['date'] < VALID_END]
te = [x for x in rows if x['date'] >= VALID_END]
NAME = {'going': '馬場', 'dist': '距離', 'venue': '競馬場'}
CH = {}
for c in ('going', 'dist', 'venue'):
    P(f'\n[AM] {NAME[c]}：検証期間で基準を選ぶ（◎の 3着内率 実際−人気からの見込み、頭数、複回）')
    best = None
    for nmin in (2, 3, 4):
        for rmin in (0.5, 0.6, 0.7):
            for gap in (0.15, 0.25, 0.35):
                s = ev([x for x in va if mark(x, c, nmin, rmin, gap, 3) == 2])
                if s and s['n'] >= 200:
                    sc = s['act'] - s['exp']
                    if best is None or sc > best[0]:
                        best = (sc, nmin, rmin, gap, s)
    _, nmin, rmin, gap, s = best
    CH[c] = (nmin, rmin, gap)
    P(f'  選んだ基準：その条件で{nmin}走以上・3着内率{rmin:.0%}以上・ほかの条件より{gap:.0%}以上良い（検証 {s["n"]}頭 {s["act"]:.1%}／見込み{s["exp"]:.1%}（{s["act"] - s["exp"]:+.1%}）複回{s["fk"]:.0f}%）')
    for xmin in (3, 4, 5):
        s2 = ev([x for x in va if mark(x, c, nmin, rmin, gap, xmin) == -1])
        if s2:
            P(f'  ✕（その条件で{xmin}走以上・3着内なし、全体では30%以上）検証 {s2["n"]}頭 {s2["act"]:.1%}／{s2["exp"]:.1%}（{s2["act"] - s2["exp"]:+.1%}）複回{s2["fk"]:.0f}%')
P('\n[AM] テスト期間で確かめる（3着内率 実際／人気からの見込み（差）、複回、印のついた割合）')
for c in ('going', 'dist', 'venue'):
    nmin, rmin, gap = CH[c]
    for v, lab in ((2, '◎'), (-1, '✕'), (0, '印なし')):
        xs = [x for x in te if mark(x, c, nmin, rmin, gap, 4) == v]
        s = ev(xs)
        if s:
            P(f'  {NAME[c]}{lab:<4} {s["n"]:>6}頭（{s["n"] / len(te):5.1%}）{s["act"]:.1%}／{s["exp"]:.1%}（{s["act"] - s["exp"]:+.1%}）複回{s["fk"]:.0f}%')
    # 月ごとに同じ向きか
    mo = collections.defaultdict(list)
    for x in te:
        if mark(x, c, nmin, rmin, gap, 4) == 2:
            mo[x['date'][:6]].append(x['t3'] - x['exp'])
    P(f'    ◎が見込みより良い月 {sum(np.mean(v) > 0 for v in mo.values())}/{len(mo)}')
# 3つ全部◎・2つ以上◎
k2 = [x for x in te if sum(mark(x, c, *CH[c], 4) == 2 for c in ('going', 'dist', 'venue')) >= 2]
s = ev(k2)
if s:
    P(f'  ◎が2つ以上 {s["n"]}頭 {s["act"]:.1%}／{s["exp"]:.1%}（{s["act"] - s["exp"]:+.1%}）複回{s["fk"]:.0f}%')
json.dump({c: CH[c] for c in CH}, open(f'apt_rule_{MODE}.json', 'w'))
