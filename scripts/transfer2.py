"""TR2（2026-12-11 オーナー「門別は1000〜1200中心・名古屋は1500中心。冬は門別が無いので移籍するが、逆に好走する馬の条件に特徴は？」）。元：TR（2026-12-11 オーナー「移籍初戦で競馬場ごとの成績を検証できる？門別→名古屋初戦の成績がいい・悪いとか」）。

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
import re, datetime
dd_ = lambda a, b: (datetime.date(int(a[:4]), int(a[4:6]), int(a[6:])) - datetime.date(int(b[:4]), int(b[4:6]), int(b[6:]))).days
H = collections.defaultdict(list)   # horse_id -> [(place, date, pos, field, distance)]
JL = collections.defaultdict(lambda: [0, 0])  # (地区, 騎手) -> [騎乗, 3着内]
last = {}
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
            past = H[h['horse_id']]
            dn, dp = r.get('distance') or 0, past[-1][4] or 0
            jk = re.sub(r'[▲△☆◇★\s]', '', h.get('jockey') or ''); jl = JL[(ORG[r['place']], jk)]
            age = int(re.sub(r'\D', '', h.get('sexage') or '') or 0)
            rows.append(dict(date=r['date'], fr=L[0], to=r['place'], fo=ORG[L[0]], too=ORG[r['place']], pop=int(h['pop']), t3=t3,
                             e=t3 - EXP.get(min(int(h['pop']), 14), .1), fk=fk.get(h['num'], 0) if t3 else 0, lastpos=L[2], lastn=L[3],
                             dchg=dn - dp, dmax=max(x[4] or 0 for x in past), dnow=dn, nrun=len(past), gap=dd_(r['date'], past[-1][1]),
                             month=int(r['date'][4:6]), age=age, jrate=(jl[1] + 0.3 * 30) / (jl[0] + 30), jn=jl[0],
                             best3=min((x[2] - 1) / max(1, x[3] - 1) for x in past[-3:]), win_any=any(x[2] == 1 for x in past)))
    for h in r['runners']:
        if h.get('pos') and h.get('horse_id'):
            last[h['horse_id']] = (r['place'], r['date'], h['pos'], len(fin))
            H[h['horse_id']].append((r['place'], r['date'], h['pos'], len(fin), r.get('distance')))
            jk = re.sub(r'[▲△☆◇★\s]', '', h.get('jockey') or ''); JL[(ORG[r['place']], jk)][0] += 1; JL[(ORG[r['place']], jk)][1] += int(h['pos'] <= 3)

def s(xs):
    if not xs:
        return None
    return dict(n=len(xs), t3=np.mean([x['t3'] for x in xs]), e=np.mean([x['e'] for x in xs]), fk=np.mean([x['fk'] for x in xs]), pop=np.mean([x['pop'] for x in xs]))


def line(lab, xs):
    if len(xs) < 20:
        return f'  {lab:<20} {len(xs)}頭（少ない）'
    A, B = [x for x in xs if x['date'] < SPLIT], [x for x in xs if x['date'] >= SPLIT]
    t, a_, b_ = s(xs), s(A), s(B)
    same = a_ and b_ and a_['n'] >= 10 and b_['n'] >= 10 and a_['e'] * b_['e'] > 0
    return (f'  {lab:<20} {t["n"]:>5}頭 3着内{t["t3"]:5.1%} 差{t["e"]:+5.1%} 複回{t["fk"]:4.0f}% 人気{t["pop"]:4.1f}'
            f'  前半{a_["e"] if a_ else 0:+.1%}({a_["n"] if a_ else 0}) 後半{b_["e"] if b_ else 0:+.1%}({b_["n"] if b_ else 0}){" ←同じ向き" if same else ""}')


FAC = [
    ('距離の変化', [('短縮（−100m以上）', lambda x: x['dchg'] <= -100), ('ほぼ同じ（±99m）', lambda x: abs(x['dchg']) < 100),
                ('延長100〜299m', lambda x: 100 <= x['dchg'] < 300), ('延長300m以上', lambda x: x['dchg'] >= 300)]),
    ('今回の距離を走ったことがあるか', [('今回−100m以上を経験あり', lambda x: x['dmax'] >= x['dnow'] - 100), ('経験なし（今回が一番長い）', lambda x: x['dmax'] < x['dnow'] - 100)]),
    ('移籍の時期', [('冬（11〜3月）', lambda x: x['month'] in (11, 12, 1, 2, 3)), ('それ以外（4〜10月）', lambda x: x['month'] in range(4, 11))]),
    ('年齢', [('2歳', lambda x: x['age'] == 2), ('3歳', lambda x: x['age'] == 3), ('4歳以上', lambda x: x['age'] >= 4)]),
    ('間隔', [('〜30日', lambda x: x['gap'] <= 30), ('31〜60日', lambda x: 31 <= x['gap'] <= 60), ('61日〜', lambda x: x['gap'] > 60)]),
    ('前走の着順', [('前走1〜3着', lambda x: x['lastpos'] <= 3), ('前走4〜6着', lambda x: 4 <= x['lastpos'] <= 6), ('前走7着以下', lambda x: x['lastpos'] >= 7)]),
    ('近3走の最高', [('近3走で上位1/4あり', lambda x: x['best3'] <= .25), ('なし', lambda x: x['best3'] > .25)]),
    ('勝ったことがあるか', [('勝ちあり', lambda x: x['win_any']), ('未勝利', lambda x: not x['win_any'])]),
    ('移籍先の騎手', [('地元の上位騎手（3着内40%以上）', lambda x: x['jrate'] >= .40 and x['jn'] >= 50), ('中くらい', lambda x: .25 <= x['jrate'] < .40), ('下位（25%未満）', lambda x: x['jrate'] < .25)]),
    ('キャリア', [('〜5走', lambda x: x['nrun'] <= 5), ('6〜15走', lambda x: 6 <= x['nrun'] <= 15), ('16走〜', lambda x: x['nrun'] > 15)]),
]
for lab, sub in (('門別から（全部）', lambda x: x['fr'] == '30'), ('門別→名古屋', lambda x: x['fr'] == '30' and x['to'] == '48'),
                 ('門別→園田・名古屋（成績の悪い2場）', lambda x: x['fr'] == '30' and x['to'] in ('48', '50')), ('移籍初戦（全部）', lambda x: True)):
    xs = [x for x in rows if sub(x)]
    P(f'\n==== {lab} {len(xs)}頭 ====')
    P(line('全体', xs))
    for fn, gs in FAC:
        P(f' [{fn}]')
        for gl, f in gs:
            P(line(gl, [x for x in xs if f(x)]))
# 組み合わせ：門別からの移籍で、距離を延ばして、その距離の経験あり／なし
xs = [x for x in rows if x['fr'] == '30']
P('\n==== 門別から：距離延長 × 経験 × 騎手 ====')
for gl, f in (('延長・経験あり', lambda x: x['dchg'] >= 100 and x['dmax'] >= x['dnow'] - 100), ('延長・経験なし', lambda x: x['dchg'] >= 100 and x['dmax'] < x['dnow'] - 100),
              ('延長・上位騎手', lambda x: x['dchg'] >= 100 and x['jrate'] >= .40 and x['jn'] >= 50), ('延長・それ以外の騎手', lambda x: x['dchg'] >= 100 and not (x['jrate'] >= .40 and x['jn'] >= 50)),
              ('冬・前走3着内', lambda x: x['month'] in (11, 12, 1, 2, 3) and x['lastpos'] <= 3), ('冬・前走4着以下', lambda x: x['month'] in (11, 12, 1, 2, 3) and x['lastpos'] >= 4)):
    P(line(gl, [x for x in xs if f(x)]))
