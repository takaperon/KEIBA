"""HUNT4：HUNT3 の両期間で残った条件に多かった「かよちん指数が低いのに人気がそこそこ」の馬を、それだけで確かめる。
かよちんのレース内順位と人気順の差（かよ順位−人気）で分け、確定オッズ帯ごとの単勝・複勝回収を前後半で出す。集計値だけ。
使い方：python3 scripts/hunt4.py nardata extdata
"""
import gzip, json, os, sys, re, collections
import numpy as np, pandas as pd
P = lambda *a: print(*a, flush=True)
NARD, EXTD = sys.argv[1], sys.argv[2]
D1_END = '20251117'
K = {}
for kind in ('kayo', 'sbo'):
    d = f'{EXTD}/{kind}'
    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        with gzip.open(f'{d}/{fn}', 'rt') as f:
            for l in f:
                x = json.loads(l)
                K[(kind, x['date'], x['place'], int(x['rno']))] = {int(k): (v.get('avg') if isinstance(v, dict) else v) for k, v in x['idx'].items()}
rows = []
for fn in sorted(os.listdir(f'{NARD}/races')):
    with gzip.open(f'{NARD}/races/{fn}', 'rt') as f:
        for l in f:
            r = json.loads(l)
            if r['place'] == '65':
                continue
            pay = r.get('payouts') or {}
            W, PL = collections.Counter(), collections.Counter()
            for kind, D in (('単勝', W), ('複勝', PL)):
                for p in pay.get(kind) or []:
                    for n in re.findall(r'\d+', str(p.get('combo'))):
                        try:
                            D[int(n)] += float(str(p.get('yen')).replace(',', ''))
                        except Exception:  # noqa
                            pass
            rn = [h for h in r['runners'] if h.get('num') and h.get('tan') and h.get('pop')]
            if len(rn) < 6 or not W or not PL:
                continue
            for kind in ('kayo', 'sbo'):
                kv = K.get((kind, r['date'], r['place'], r['rno'])) or {}
                vals = {h['num']: kv.get(h['num']) for h in rn if kv.get(h['num']) is not None}
                if len(vals) < len(rn) * .8:
                    continue
                order = sorted(vals, key=lambda n: -vals[n]); rk = {n: i + 1 for i, n in enumerate(order)}
                for h in rn:
                    if h['num'] in rk:
                        rows.append(dict(kind=kind, date=r['date'], venue=r.get('place_name'), field=len(rn), tan=h['tan'], pop=h['pop'], krk=rk[h['num']],
                                         w=W[h['num']], pl=PL[h['num']]))
X = pd.DataFrame(rows)
X['per'] = np.where(X.date < D1_END, '発見', '確認')
X['gap'] = X.krk - X['pop']
X['gb'] = pd.cut(X.gap, [-99, -5, -2, 1, 4, 99], labels=['指数が人気より5以上上', '指数が2-4上', 'ほぼ同じ', '指数が2-4下', '指数が人気より5以上下'])
X['ob'] = pd.cut(X.tan, [1, 3, 5, 10, 15, 20, 30, 50, 100, 9999], right=False)
for kind, nm in (('kayo', 'かよちん'), ('sbo', '水分ボンバー')):
    x = X[X.kind == kind]
    P(f'\n[{nm}] {len(x)}頭。指数の順位−人気（＋は人気の方が上＝指数は低いのに売れている）× 確定オッズ帯。単勝/複勝の回収（発見｜確認）')
    for (ob, gb), g in x.groupby(['ob', 'gb'], observed=True):
        if len(g) < 200:
            continue
        a, b = g[g.per == '発見'], g[g.per == '確認']
        f = lambda d, c: f'{d[c].sum() / (100 * len(d)):4.0%}' if len(d) else '  - '
        P(f'  {str(ob):<12} {gb:<14} {len(g):>6}頭 単 {f(a, "w")}｜{f(b, "w")}  複 {f(a, "pl")}｜{f(b, "pl")}')
P('\n終わり')
