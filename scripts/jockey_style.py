"""JS（2026-11-30 オーナー「ジョッキーの逃げ・先行・差し・追い込みの得意不得意は分かる？逃げ馬は上手いけど追い込みは下手とか」）。

馬の脚質はレース前に分かるもの（その馬の近5走の1コーナー位置の平均）で分ける：逃げ≦15%・先行≦40%・差し≦70%・追込。
騎手の成績は「人気から見込まれる3着内率」との差（同じ人気の馬より来たか）。騎手全体の差を引いた「脚質ごとの得意不得意」が、
前半（〜テスト期間の前）と後半（テスト期間）で続くかを確かめる。続かなければ偶然の差。出力は集計値だけ。
使い方：python3 scripts/jockey_style.py jra ／ python3 scripts/jockey_style.py nar nardata
"""
import gzip, json, os, sys, re, collections
import numpy as np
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
hist = collections.defaultdict(list)
rows = []
by = collections.defaultdict(list)
for r in races:
    by[r['date']].append(r)
for day in sorted(by):
    for r in by[day]:
        fin = [h for h in r['runners'] if h.get('pos')]
        n = len(fin)
        if n < 6:
            continue
        for h in fin:
            p = [x for x in hist.get(h.get('horse_id'), [])[-5:] if x is not None]
            if len(p) < 2 or not h.get('pop'):
                continue
            c = np.mean(p)
            st = '逃げ' if c <= .15 else '先行' if c <= .4 else '差し' if c <= .7 else '追込'
            rows.append((r['date'], jk(h.get('jockey')), st, int(h['pop']), int(h['pos'] <= 3)))
    for r in by[day]:
        fin = [h for h in r['runners'] if h.get('pos')]
        n = len(fin)
        for h in fin:
            cs = h.get('corners') or []
            if h.get('horse_id'):
                hist[h['horse_id']].append((cs[0] - 1) / max(1, n - 1) if cs else None)
EXP = collections.defaultdict(list)
for d, j, s, p, t in rows:
    if d < TRAIN_END:
        EXP[min(p, 14)].append(t)
EXP = {k: np.mean(v) for k, v in EXP.items()}
P(f'{MODE}：{len(rows)}頭（脚質の分かる馬）')
P('  脚質ごとの割合と3着内率（全体）：' + '  '.join(f'{s} {sum(1 for x in rows if x[2] == s) / len(rows):.0%}・{np.mean([x[4] for x in rows if x[2] == s]):.0%}' for s in ('逃げ', '先行', '差し', '追込')))
ST = ('逃げ', '先行', '差し', '追込')


def table(xs):
    """騎手→脚質→(n, 差の合計)、騎手→(n, 差の合計)"""
    a = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0.0])); b = collections.defaultdict(lambda: [0, 0.0])
    for d, j, s, p, t in xs:
        e = t - EXP.get(min(p, 14), .1)
        a[j][s][0] += 1; a[j][s][1] += e; b[j][0] += 1; b[j][1] += e
    return a, b


A1, B1 = table([x for x in rows if x[0] < SPLIT]); A2, B2 = table([x for x in rows if x[0] >= SPLIT])
K = 30  # 縮める強さ
rel = lambda a, b, j, s: (a[j][s][1] / (a[j][s][0] + K)) - (b[j][1] / (b[j][0] + K))  # 脚質での差 − 騎手全体の差（縮めたもの）
P('\n[JS-1] 脚質ごとの得意不得意は続くか（前半と後半の相関。0なら偶然）')
for nmin in (30, 60, 100):
    xs, ys = [], []
    for j in A1:
        for s in ST:
            if A1[j][s][0] >= nmin and A2.get(j, {}).get(s, [0])[0] >= nmin // 2:
                xs.append(rel(A1, B1, j, s)); ys.append(rel(A2, B2, j, s))
    if len(xs) > 10:
        P(f'  前半{nmin}騎乗以上・後半{nmin // 2}以上：{len(xs)}組  相関 {np.corrcoef(xs, ys)[0, 1]:+.2f}')
# 騎手全体の腕（同じ人気より来るか）は続くか
xs = [B1[j][1] / (B1[j][0] + K) for j in B1 if B1[j][0] >= 200 and B2.get(j, [0])[0] >= 100]
ys = [B2[j][1] / (B2[j][0] + K) for j in B1 if B1[j][0] >= 200 and B2.get(j, [0])[0] >= 100]
P(f'  （比べ）騎手全体の腕：{len(xs)}人 相関 {np.corrcoef(xs, ys)[0, 1]:+.2f}')
# 前半と後半で同じ向きに大きい騎手（得意・不得意）
P('\n[JS-2] 前半・後半とも同じ向きの騎手（脚質での3着内率の差 − その騎手全体の差。前半/後半、騎乗数）')
out = []
for j in A1:
    for s in ST:
        n1, n2 = A1[j][s][0], A2.get(j, {}).get(s, [0])[0]
        if n1 >= 60 and n2 >= 30:
            a, b = rel(A1, B1, j, s), rel(A2, B2, j, s)
            if a * b > 0 and min(abs(a), abs(b)) >= 0.03:
                out.append((min(abs(a), abs(b)) * np.sign(a), j, s, a, b, n1, n2))
out.sort(key=lambda x: -x[0])
P('  得意：' + ('  '.join([f'{j}・{s} {a:+.0%}/{b:+.0%}（{n1}/{n2}）' for _, j, s, a, b, n1, n2 in out if _ > 0][:15]) or 'なし'))
P('  苦手：' + ('  '.join([f'{j}・{s} {a:+.0%}/{b:+.0%}（{n1}/{n2}）' for _, j, s, a, b, n1, n2 in out[::-1] if _ < 0][:15]) or 'なし'))
P(f'  （同じ向きの組 {len(out)} ／ 調べた組 {sum(1 for j in A1 for s in ST if A1[j][s][0] >= 60 and A2.get(j, {}).get(s, [0])[0] >= 30)}）')
