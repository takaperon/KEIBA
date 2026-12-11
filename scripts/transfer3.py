"""TR3（2026-12-11 オーナー「狙い目だけ印が欲しい。他競馬場も検証してからつけて」）。元：TR2（2026-12-11 オーナー「門別は1000〜1200中心・名古屋は1500中心。冬は門別が無いので移籍するが、逆に好走する馬の条件に特徴は？」）。元：TR（2026-12-11 オーナー「移籍初戦で競馬場ごとの成績を検証できる？門別→名古屋初戦の成績がいい・悪いとか」）。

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


from sklearn.linear_model import LogisticRegression
P(f'移籍初戦 {len(rows)}頭（前半 {sum(x["date"] < SPLIT for x in rows)}・後半 {sum(x["date"] >= SPLIT for x in rows)}）')
A = [x for x in rows if x['date'] < SPLIT]; B = [x for x in rows if x['date'] >= SPLIT]


def st(xs):
    if not xs:
        return '該当なし'
    f = sorted([x['fk'] for x in xs], reverse=True)
    mo = collections.defaultdict(list)
    for x in xs:
        mo[x['date'][:6]].append(x['e'])
    return (f'{len(xs)}頭 3着内{np.mean([x["t3"] for x in xs]):.1%} 差{np.mean([x["e"] for x in xs]):+.1%} 複回{np.mean(f):.0f}%'
            f'（最高1本除く{(sum(f) - f[0]) / len(f):.0f}%） 平均人気{np.mean([x["pop"] for x in xs]):.1f} 差が＋の月 {sum(np.mean(v) > 0 for v in mo.values())}/{len(mo)}')


# 1) 組（移籍元→移籍先）だけで選ぶ：前半で差+4pt以上・40頭以上の組 → 後半で確かめる
G = collections.defaultdict(list)
for x in A:
    G[(x['fo'], x['too'])].append(x)
good = {k for k, v in G.items() if len(v) >= 40 and np.mean([x['e'] for x in v]) >= 0.04}
P('\n[TR3-1] 組だけ（前半で差+4pt以上・40頭以上）：' + '、'.join(f'{a}→{b}' for a, b in sorted(good)))
P('  前半 ' + st([x for x in A if (x['fo'], x['too']) in good]))
P('  後半 ' + st([x for x in B if (x['fo'], x['too']) in good]))
# 2) 馬の条件も入れたモデル（前半で学習、後半で確かめる）。人気からの見込みを土台に、上乗せ分を当てる
ORGS = sorted(set(ORG.values()))
def fx(x, enc):
    v = [np.log(max(EXP.get(min(x['pop'], 14), .1), 1e-3) / (1 - min(EXP.get(min(x['pop'], 14), .1), .999)))]
    v += [int(x['fo'] == o) for o in ORGS] + [int(x['too'] == o) for o in ORGS]
    v += [enc.get((x['fo'], x['too']), 0.0), int(x['age'] == 2), int(x['age'] == 3), int(x['lastpos'] >= 7), int(x['best3'] > .25),
          int(x['dchg'] >= 100), int(x['dchg'] <= -100), int(x['dmax'] < x['dnow'] - 100), min(x['gap'], 120) / 120, x['jrate'], int(x['jn'] >= 50 and x['jrate'] >= .4),
          min(x['nrun'], 30) / 30, int(x['month'] in (11, 12, 1, 2, 3)), int(x['win_any'])]
    return v
def enc_of(xs):
    g = collections.defaultdict(list)
    for x in xs:
        g[(x['fo'], x['too'])].append(x['e'])
    return {k: sum(v) / (len(v) + 30) for k, v in g.items()}
# 前半の中でも、組の数字は「その馬より前」だけで作る（前半を2つに分けて、前の方の組の数字で後ろの方を学習）
A1 = [x for x in A if x['date'] < '20250501']; A2 = [x for x in A if x['date'] >= '20250501']
e1 = enc_of(A1)
lr = LogisticRegression(C=0.5, max_iter=2000).fit(np.array([fx(x, e1) for x in A2]), [x['t3'] for x in A2])
eA = enc_of(A)
pb = lr.predict_proba(np.array([fx(x, eA) for x in B]))[:, 1]
for x, p in zip(B, pb):
    x['up'] = p - EXP.get(min(x['pop'], 14), .1)
pa = lr.predict_proba(np.array([fx(x, e1) for x in A2]))[:, 1]
upa = sorted([p - EXP.get(min(x['pop'], 14), .1) for x, p in zip(A2, pa)], reverse=True)
P('\n[TR3-2] 馬の条件も入れたモデル（前半で学習）：見込みより来そうな上位の馬だけ → 後半')
for q in (0.05, 0.10, 0.15, 0.25):
    th = upa[int(len(upa) * q)]
    P(f'  上位{q:.0%}（上乗せ{th:+.1%}以上）後半 ' + st([x for x in B if x['up'] >= th]))
names = ['人気の見込み'] + [f'元{o}' for o in ORGS] + [f'先{o}' for o in ORGS] + ['組の数字', '2歳', '3歳', '前走7着以下', '近3走上位なし', '延長', '短縮', '距離未経験', '間隔', '騎手の率', '地元上位騎手', 'キャリア', '冬', '勝ちあり']
P('  効いている向き（係数の大きい順）：' + '  '.join(f'{n} {c:+.2f}' for n, c in sorted(zip(names, lr.coef_[0]), key=lambda t: -abs(t[1]))[:14]))
# 3) 分かりやすい条件の組み合わせ（前半で選んで後半で確かめる）
CAND = {'2歳': lambda x: x['age'] == 2, '前走7着以下': lambda x: x['lastpos'] >= 7, '近3走上位なし': lambda x: x['best3'] > .25,
        '地元上位騎手': lambda x: x['jn'] >= 50 and x['jrate'] >= .4, '延長': lambda x: x['dchg'] >= 100, '冬': lambda x: x['month'] in (11, 12, 1, 2, 3)}
P('\n[TR3-3] 良い組 × 条件（前半→後半）')
for cn, f in CAND.items():
    a_ = [x for x in A if (x['fo'], x['too']) in good and f(x)]; b_ = [x for x in B if (x['fo'], x['too']) in good and f(x)]
    P(f'  良い組・{cn:<8} 前半 {st(a_)}\n  {"":<14}後半 {st(b_)}')
json.dump({'good_pairs': sorted(good)}, open('tr3_rule.json', 'w'), ensure_ascii=False)
