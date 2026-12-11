"""TR（2026-12-11 オーナー「移籍初戦で競馬場ごとの成績を検証できる？門別→名古屋初戦の成績がいい・悪いとか」）。

地方の馬が、前走と違う主催者（地区）の競馬場へ移って初めて走るレース（移籍初戦）を拾い、どこからどこへの移籍が
人気から見込まれる3着内率より来るか・来ないか、複勝回収率はどうかを数える。地区：北海道（門別）・岩手（盛岡・水沢）・
南関東（浦和・船橋・大井・川崎）・金沢・笠松・名古屋・兵庫（園田・姫路）・高知・佐賀。
たまたまの差でないかは、前半（〜2025-11-16）と後半（テスト期間）で同じ向きかで見る。出力は集計値だけ。
使い方：python3 scripts/transfer.py nardata
"""
import gzip, json, os, sys, collections
import numpy as np
P = print
SPLIT, TRAIN_END = '20251117', '20250816'
ORG = {'30': '北海道', '35': '岩手', '36': '岩手', '42': '南関東', '43': '南関東', '44': '南関東', '45': '南関東', '46': '金沢', '47': '笠松',
       '48': '名古屋', '50': '兵庫', '51': '兵庫', '54': '高知', '55': '佐賀'}
NAME = {'30': '門別', '35': '盛岡', '36': '水沢', '42': '浦和', '43': '船橋', '44': '大井', '45': '川崎', '46': '金沢', '47': '笠松', '48': '名古屋',
        '50': '園田', '51': '姫路', '54': '高知', '55': '佐賀'}
rs = {}
for fn in sorted(os.listdir(f'{sys.argv[1]}/races')):
    with gzip.open(f'{sys.argv[1]}/races/{fn}', 'rt') as f:
        for l in f:
            r = json.loads(l)
            if r['place'] in ORG:
                rs[r['id']] = r
races = sorted(rs.values(), key=lambda r: (r['date'], r['rno']))
EXP = collections.defaultdict(list)
for r in races:
    if r['date'] < TRAIN_END:
        for h in r['runners']:
            if h.get('pos') and h.get('pop'):
                EXP[min(int(h['pop']), 14)].append(int(h['pos'] <= 3))
EXP = {k: np.mean(v) for k, v in EXP.items()}
last = {}  # horse_id -> (place, date, pos, field)
rows = []
for r in races:
    fk = {}
    for p in (r.get('payouts') or {}).get('複勝') or []:
        try:
            fk[int(p['combo'])] = float(p['yen'])
        except Exception:  # noqa
            pass
    fin = [h for h in r['runners'] if h.get('pos') and h.get('pop')]
    for h in fin:
        L = last.get(h.get('horse_id'))
        if L and ORG[L[0]] != ORG[r['place']]:
            t3 = int(h['pos'] <= 3)
            rows.append(dict(date=r['date'], fr=L[0], to=r['place'], fo=ORG[L[0]], too=ORG[r['place']], pop=int(h['pop']), t3=t3,
                             e=t3 - EXP.get(min(int(h['pop']), 14), .1), fk=fk.get(h['num'], 0) if t3 else 0, lastpos=L[2], lastn=L[3]))
    for h in r['runners']:
        if h.get('pos') and h.get('horse_id'):
            last[h['horse_id']] = (r['place'], r['date'], h['pos'], len(fin))
P(f'移籍初戦（前走と違う地区）{len(rows)}頭 {races[0]["date"]}〜{races[-1]["date"]}')
a = np.array([[x['t3'], x['e'], x['fk']] for x in rows])
P(f'  全体：3着内 {a[:, 0].mean():.1%}、人気からの見込みとの差 {a[:, 1].mean():+.1%}、複回 {a[:, 2].mean():.0f}%')


def s(xs):
    if not xs:
        return None
    return dict(n=len(xs), t3=np.mean([x['t3'] for x in xs]), e=np.mean([x['e'] for x in xs]), fk=np.mean([x['fk'] for x in xs]), pop=np.mean([x['pop'] for x in xs]))


def line(lab, xs):
    A, B = [x for x in xs if x['date'] < SPLIT], [x for x in xs if x['date'] >= SPLIT]
    t, a_, b_ = s(xs), s(A), s(B)
    same = a_ and b_ and a_['n'] >= 15 and b_['n'] >= 15 and a_['e'] * b_['e'] > 0
    return (f'  {lab:<14} {t["n"]:>5}頭 3着内{t["t3"]:5.1%} 差{t["e"]:+5.1%} 複回{t["fk"]:4.0f}% 平均人気{t["pop"]:4.1f}'
            f'  前半 差{a_["e"] if a_ else 0:+.1%}({a_["n"] if a_ else 0}) 後半 差{b_["e"] if b_ else 0:+.1%}({b_["n"] if b_ else 0}){" ←同じ向き" if same else ""}')


P('\n[TR-1] 移籍先ごと（どこから来たかは問わない）')
for to in sorted({x['too'] for x in rows}):
    P(line(to + 'へ', [x for x in rows if x['too'] == to]))
P('\n[TR-2] 移籍元ごと')
for fo in sorted({x['fo'] for x in rows}):
    P(line(fo + 'から', [x for x in rows if x['fo'] == fo]))
P('\n[TR-3] 移籍元 → 移籍先（60頭以上）')
G = collections.defaultdict(list)
for x in rows:
    G[(x['fo'], x['too'])].append(x)
for (fo, to), xs in sorted(G.items(), key=lambda kv: -s(kv[1])['e']):
    if len(xs) >= 60:
        P(line(f'{fo}→{to}', xs))
P('\n[TR-4] 門別から：移籍先の競馬場ごと（40頭以上）')
for to in sorted({x['to'] for x in rows if x['fr'] == '30'}):
    xs = [x for x in rows if x['fr'] == '30' and x['to'] == to]
    if len(xs) >= 40:
        P(line(f'門別→{NAME[to]}', xs))
P('\n[TR-5] 前走の着順ごと（移籍初戦全体）')
for lab, f in (('前走1〜3着', lambda x: x['lastpos'] <= 3), ('前走4〜6着', lambda x: 4 <= x['lastpos'] <= 6), ('前走7着以下', lambda x: x['lastpos'] >= 7)):
    P(line(lab, [x for x in rows if f(x)]))
# 偶然でも「同じ向き」はどれくらい出るか
same = sum(1 for xs in G.values() if len(xs) >= 60 and (lambda A, B: A and B and A['n'] >= 15 and B['n'] >= 15 and A['e'] * B['e'] > 0)(s([x for x in xs if x['date'] < SPLIT]), s([x for x in xs if x['date'] >= SPLIT])))
tot = sum(1 for xs in G.values() if len(xs) >= 60)
P(f'\n  60頭以上の組 {tot}、前半後半で同じ向き {same}（偶然なら半分くらい）')
