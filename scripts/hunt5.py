"""HUNT5：HUNT4 で前後半とも100%前後だった「水分ボンバーの順位が人気より5以上上の穴馬（確定15〜100倍）の単勝」の深掘り。
しきい値・オッズ帯のまわり、月・場・払戻の偏り、2分前オッズで選んだ場合。集計値だけ。使い方：python3 scripts/hunt5.py nardata extdata oddsdata
"""
import gzip, json, os, sys, re, collections
import numpy as np, pandas as pd
P = lambda *a: print(*a, flush=True)
NARD, EXTD, ODD = sys.argv[1], sys.argv[2], sys.argv[3]
D1_END, LIVE = '20251117', '20261117'
K = {}
for fn in sorted(os.listdir(f'{EXTD}/sbo')):
    with gzip.open(f'{EXTD}/sbo/{fn}', 'rt') as f:
        for l in f:
            x = json.loads(l)
            K[(x['date'], x['place'], int(x['rno']))] = {int(k): (v.get('avg') if isinstance(v, dict) else v) for k, v in x['idx'].items()}
SN = {}
for fn in sorted(os.listdir(f'{ODD}/odds')) if os.path.isdir(f'{ODD}/odds') else []:
    with gzip.open(f'{ODD}/odds/{fn}', 'rt') as f:
        for l in f:
            x = json.loads(l)
            if x['mark'] == 2:
                SN[x['race_id']] = x.get('win') or {}
rows = []
for fn in sorted(os.listdir(f'{NARD}/races')):
    with gzip.open(f'{NARD}/races/{fn}', 'rt') as f:
        for l in f:
            r = json.loads(l)
            if r['place'] == '65':
                continue
            W, PL = collections.Counter(), collections.Counter()
            for kind, D in (('単勝', W), ('複勝', PL)):
                for p in (r.get('payouts') or {}).get(kind) or []:
                    for n in re.findall(r'\d+', str(p.get('combo'))):
                        try:
                            D[int(n)] += float(str(p.get('yen')).replace(',', ''))
                        except Exception:  # noqa
                            pass
            rn = [h for h in r['runners'] if h.get('num') and h.get('tan') and h.get('pop')]
            kv = K.get((r['date'], r['place'], r['rno'])) or {}
            vals = {h['num']: kv[h['num']] for h in rn if kv.get(h['num']) is not None}
            if len(rn) < 6 or not W or len(vals) < len(rn) * .8:
                continue
            rk = {n: i + 1 for i, n in enumerate(sorted(vals, key=lambda n: -vals[n]))}
            s2 = SN.get(r['id']) or {}
            o2 = {}
            for h in rn:
                v = s2.get(f'{h["num"]:02d}') or s2.get(str(h['num']))
                try:
                    o2[h['num']] = (float(v[0]), int(v[1]))
                except Exception:  # noqa
                    pass
            for h in rn:
                if h['num'] not in rk:
                    continue
                rows.append(dict(race=r['id'], date=r['date'], month=r['date'][:6], venue=r.get('place_name'), field=len(rn), tan=h['tan'], pop=h['pop'],
                                 rk=rk[h['num']], w=W[h['num']], pl=PL[h['num']], o2=o2.get(h['num'], (np.nan, None))[0], p2=o2.get(h['num'], (None, np.nan))[1]))
X = pd.DataFrame(rows)
X['per'] = np.where(X.date < D1_END, '発見', '確認')
X['gap'] = X['pop'] - X.rk       # ＋なら指数の順位が人気より上
P(f'水分ボンバーのある出走 {len(X)}頭・{X.race.nunique()}R（{X.date.min()}〜{X.date.max()}）')
P('場ごとの水分ボンバーのあるレースの割合：' + ' '.join(f'{v}:{n}R' for v, n in X.groupby('venue').race.nunique().items()))


def st(g, col='w'):
    if not len(g):
        return '該当なし'
    s = np.sort(g[col].values)[::-1]; k = max(1, len(s) // 100)
    return f'{len(g)}頭 的中{int((g[col] > 0).sum())} 回収{g[col].sum() / (100 * len(g)):.0%}（最高1本除く{(g[col].sum() - s[0]) / (100 * len(g)):.0%}・上位1%除く{(g[col].sum() - s[:k].sum()) / (100 * len(g)):.0%}）'


P('\n[S1] しきい値（指数の順位が人気より何番上か）× 確定オッズ帯の単勝（発見｜確認）')
for lo, hi in ((10, 15), (15, 20), (20, 30), (30, 50), (50, 100), (15, 100), (100, 9999)):
    for t in (3, 4, 5, 6, 8):
        g = X[(X.tan >= lo) & (X.tan < hi) & (X.gap >= t)]
        a, b = g[g.per == '発見'], g[g.per == '確認']
        P(f'  {lo}-{hi}倍 指数が{t}以上上：発見 {st(a)}｜確認 {st(b)}')
R = X[(X.tan >= 15) & (X.tan < 100) & (X.gap >= 5)].copy()
P(f'\n[S2] 本命の形：確定15〜100倍・指数が人気より5以上上 → {st(R)}、複勝 {R.pl.sum() / (100 * len(R)):.0%}')
for per in ('発見', '確認'):
    g = R[R.per == per]
    gr = g.groupby('race').w.agg(['sum', 'size']); rng = np.random.default_rng(1)
    bs = [gr['sum'].values[i].sum() / (100 * gr['size'].values[i].sum()) for i in (rng.integers(0, len(gr), len(gr)) for _ in range(2000))]
    P(f'  {per}：{st(g)} 95%の幅 {np.percentile(bs, 2.5):.0%}〜{np.percentile(bs, 97.5):.0%}、100%を下回る確率 {(np.array(bs) < 1).mean():.0%}')
P('  月ごと ' + ' '.join(f'{m[2:]}:{g.w.sum() / (100 * len(g)):.0%}({len(g)})' for m, g in R.groupby('month')))
mo = R.groupby('month').apply(lambda g: g.w.sum() / (100 * len(g)), include_groups=False)
P(f'  100%を超えた月 {int((mo >= 1).sum())}/{len(mo)}、収支 {int(R.w.sum() - 100 * len(R)):+d}円（1頭100円）')
P('  場ごと（発見｜確認）')
for v, g in R.groupby('venue'):
    a, b = g[g.per == '発見'], g[g.per == '確認']
    P(f'    {v:<4} {len(g):>4}頭 全体{g.w.sum() / (100 * len(g)):4.0%}｜発見 {a.w.sum() / (100 * max(1, len(a))):4.0%}({len(a)}) 確認 {b.w.sum() / (100 * max(1, len(b))):4.0%}({len(b)})')
P('  頭数：' + ' '.join(f'{k}:{g.w.sum() / (100 * len(g)):.0%}({len(g)})' for k, g in R.groupby(pd.cut(R.field, [0, 8, 10, 12, 99]), observed=True)))
P('  人気：' + ' '.join(f'{int(k)}番:{g.w.sum() / (100 * len(g)):.0%}({len(g)})' for k, g in R.groupby(R['pop'].clip(upper=12))))
top = R.nlargest(10, 'w')
P(f'  払戻の大きい10本の合計が全払戻に占める割合 {top.w.sum() / R.w.sum():.0%}（全払戻 {int(R.w.sum())}円、的中 {int((R.w > 0).sum())}本）')
P('\n[S3] 締切2分前のオッズと人気で選んだ場合（2026-11-17〜）')
L = X[X.o2.notna() & X.p2.notna()].copy()
L['gap2'] = L.p2 - L.rk
for lo, hi in ((15, 100), (20, 120)):
    g = L[(L.o2 >= lo) & (L.o2 < hi) & (L.gap2 >= 5)]
    P(f'  2分前 {lo}-{hi}倍・指数が2分前人気より5以上上：{st(g)}')
g = L[(L.tan >= 15) & (L.tan < 100) & (L.gap >= 5)]
P(f'  比べ：同じ期間を確定オッズ・確定人気で選んだ場合 {st(g)}')
P('\n終わり')
