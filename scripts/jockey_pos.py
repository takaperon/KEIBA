"""JP（2026-11-30 オーナー「新馬戦とか経験が浅い馬のときに、前に行かせることができるか見たい」）。

経験の浅い馬（これまで0〜2走）に乗ったとき、騎手がどれだけ前の位置を取るか。
  位置＝そのレースの1コーナーの順位（0＝先頭、1＝最後方）。人気・枠（馬番）・頭数・キャリアから見込まれる位置との差で騎手を比べる
  （人気の馬や内枠は前に行きやすいので、その分は除く）。マイナスほど「見込みより前に行かせる」。
  1) 騎手の「前に行かせる度」は前半と後半で続くか（続かなければ偶然）
  2) 前半で前に行かせる騎手は、後半の経験の浅い馬で、同じ人気の馬より3着内に来るか
出力は集計値だけ。使い方：python3 scripts/jockey_pos.py jra ／ python3 scripts/jockey_pos.py nar nardata
"""
import gzip, json, os, sys, re, collections
import numpy as np
from sklearn.linear_model import LinearRegression
P = print
MODE = sys.argv[1]
if MODE == 'jra':
    import importlib.util
    sp_ = importlib.util.spec_from_file_location('jm', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'jra_model.py'))
    JM = importlib.util.module_from_spec(sp_); sp_.loader.exec_module(JM)
    races = JM.load(); SPLIT = JM.VALID_END; TRAIN_END = JM.TRAIN_END
else:
    rs = {}
    for fn in sorted(os.listdir(f'{sys.argv[2]}/races')):
        with gzip.open(f'{sys.argv[2]}/races/{fn}', 'rt') as f:
            for l in f:
                r = json.loads(l)
                if r['place'] != '65':
                    rs[r['id']] = r
    races = list(rs.values()); SPLIT = '20251117'; TRAIN_END = '20250816'
races.sort(key=lambda r: (r['date'], r['rno']))
jk = lambda s: re.sub(r'[▲△☆◇★\s]', '', s or '')
nprev = collections.Counter()
rows = []
by = collections.defaultdict(list)
for r in races:
    by[r['date']].append(r)
for day in sorted(by):
    for r in by[day]:
        fin = [h for h in r['runners'] if h.get('pos') and h.get('corners')]
        n = len(fin)
        if n >= 6:
            for h in fin:
                if not h.get('pop'):
                    continue
                k = nprev[h.get('horse_id')]
                rows.append(dict(date=r['date'], j=jk(h.get('jockey')), np=min(k, 9), shin=int(k == 0),
                                 pop=(int(h['pop']) - 1) / (n - 1), gate=(h['num'] - 1) / (n - 1), n=n, sf=1 if r.get('surface') == '芝' else 0,
                                 c1=(h['corners'][0] - 1) / (n - 1), t3=int(h['pos'] <= 3), popr=int(h['pop'])))
    for r in by[day]:
        for h in r['runners']:
            if h.get('pos') and h.get('horse_id'):
                nprev[h['horse_id']] += 1
X = lambda xs: np.array([[x['pop'], x['gate'], x['n'], x['sf'], x['np'], x['shin'], x['pop'] ** 2] for x in xs])
trn = [x for x in rows if x['date'] < TRAIN_END]
reg = LinearRegression().fit(X(trn), np.array([x['c1'] for x in trn]))
pr = reg.predict(X(rows))
EXP = collections.defaultdict(list)
for x in trn:
    EXP[min(x['popr'], 14)].append(x['t3'])
EXP = {k: np.mean(v) for k, v in EXP.items()}
for x, p in zip(rows, pr):
    x['res'] = x['c1'] - p; x['e3'] = x['t3'] - EXP.get(min(x['popr'], 14), .1)
young = [x for x in rows if x['np'] <= 2]
P(f'{MODE}：経験の浅い馬（0〜2走）の騎乗 {len(young)}（うち新馬 {sum(x["shin"] for x in young)}）／全騎乗 {len(rows)}')
# 前に行けた馬は来るか（経験の浅い馬）
for lab, f in (('1角で前1/3', lambda x: x['c1'] <= 1 / 3), ('中', lambda x: 1 / 3 < x['c1'] <= 2 / 3), ('後ろ1/3', lambda x: x['c1'] > 2 / 3)):
    xs = [x for x in young if f(x)]
    P(f'  経験の浅い馬で1角{lab}：{len(xs)}頭 3着内 {np.mean([x["t3"] for x in xs]):.1%}（同じ人気からの見込みとの差 {np.mean([x["e3"] for x in xs]):+.1%}）')
K = 15


def jt(xs):
    d = collections.defaultdict(lambda: [0, 0.0, 0.0])
    for x in xs:
        d[x['j']][0] += 1; d[x['j']][1] += x['res']; d[x['j']][2] += x['e3']
    return d


for lab, sub in (('経験の浅い馬', lambda x: x['np'] <= 2), ('新馬だけ', lambda x: x['shin'] == 1), ('（比べ）経験3走以上', lambda x: x['np'] >= 3)):
    a = jt([x for x in rows if sub(x) and x['date'] < SPLIT]); b = jt([x for x in rows if sub(x) and x['date'] >= SPLIT])
    js = [j for j in a if a[j][0] >= 30 and b.get(j, [0])[0] >= 15]
    if len(js) > 10:
        xa = [a[j][1] / (a[j][0] + K) for j in js]; xb = [b[j][1] / (b[j][0] + K) for j in js]
        P(f'\n[JP-1] {lab}：騎手の「前に行かせる度」前半と後半の相関 {np.corrcoef(xa, xb)[0, 1]:+.2f}（{len(js)}人、前半30騎乗・後半15騎乗以上）')
    if lab == '経験の浅い馬':
        A, B, JS = a, b, js
# 前半で前に行かせる騎手 → 後半の成績
P('\n[JP-2] 前半の「前に行かせる度」で騎手を3つに分け、後半の経験の浅い馬での成績（同じ人気からの見込みとの差）')
sc = sorted(JS, key=lambda j: A[j][1] / (A[j][0] + K))
t = len(sc) // 3
for lab, grp in (('前に行かせる騎手', sc[:t]), ('中くらい', sc[t:2 * t]), ('前に行かせない騎手', sc[2 * t:])):
    n = sum(B[j][0] for j in grp)
    P(f'  {lab:<10} {len(grp)}人 後半{n}騎乗：1角位置の差 {sum(B[j][1] for j in grp) / n:+.3f}  3着内の差 {sum(B[j][2] for j in grp) / n:+.1%}')
P('\n[JP-3] 前半・後半とも前に行かせる騎手（位置の差。−0.05で頭数の5%ぶん前。前半/後半・騎乗数）')
L = sorted(JS, key=lambda j: max(A[j][1] / (A[j][0] + K), B[j][1] / (B[j][0] + K)))
P('  前に行かせる：' + '  '.join(f'{j} {A[j][1] / (A[j][0] + K):+.2f}/{B[j][1] / (B[j][0] + K):+.2f}（{A[j][0]}/{B[j][0]}）' for j in L[:12] if A[j][1] < 0 and B[j][1] < 0))
L = sorted(JS, key=lambda j: -min(A[j][1] / (A[j][0] + K), B[j][1] / (B[j][0] + K)))
P('  前に行かせない：' + '  '.join(f'{j} {A[j][1] / (A[j][0] + K):+.2f}/{B[j][1] / (B[j][0] + K):+.2f}（{A[j][0]}/{B[j][0]}）' for j in L[:12] if A[j][1] > 0 and B[j][1] > 0))
