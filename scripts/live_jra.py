"""LV-中央：中央版 HORSE指数をアプリに出し始めてから（2026-11-21〜）の成績（2026-12-12 オーナー「中央の成績どうなってる？」）。

HORSE は jra_model と同じ（〜2025-08 で学習、2025-09〜12 で止め時）。合成（HORSE＋デイリーSP＋本紙印）の重みは 2025-09〜12 で決める（roi.py と同じ）。
公開後の期間は設計に使っていない。11/16 以降の結果は db.netkeiba 由来（キャッシュ）。
比べるもの：HORSE、合成、デイリー本紙の◎、1番人気（確定オッズ＝締切前には分からない参考）。出力は集計値だけ。
"""
import gzip, json, os, re, sys, collections
import numpy as np, pandas as pd, lightgbm as lgb
from sklearn.metrics import roc_auc_score
from sklearn.linear_model import LogisticRegression
import importlib.util
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sp_ = importlib.util.spec_from_file_location('jm', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'jra_model.py'))
JM = importlib.util.module_from_spec(sp_); sp_.loader.exec_module(JM)
P = print
LIVE = '20261121'
PARAMS = dict(objective='binary', learning_rate=0.05, num_leaves=31, min_data_in_leaf=200, feature_fraction=0.8,
              bagging_fraction=0.8, bagging_freq=1, lambda_l2=5.0, verbose=-1, seed=7)
lg = lambda p: np.log(np.clip(p, 1e-4, 1 - 1e-4) / (1 - np.clip(p, 1e-4, 1 - 1e-4)))
races = JM.load()
TRAIN_END, VALID_END = JM.TRAIN_END, JM.VALID_END
P(f'中央 {len(races)}レース {races[0]["date"]}〜{races[-1]["date"]}（netkeiba 由来 {sum(r.get("src") == "netkeiba" for r in races)}）')
df, _vt, _wj, cols = JM.frame(races, TRAIN_END)
df = df[df.field >= 5].copy()
df['split'] = np.where(df.date < TRAIN_END, 'train', np.where(df.date < VALID_END, 'valid', 'test'))
nid = {r['id']: f"{r['date'][:4]}{r['place_code']}{r['kai']:02d}{r['day']:02d}{r['rno']:02d}" for r in races if r.get('kai') and r.get('day')}
DY = {}
with gzip.open('dailydata/races.jsonl.gz', 'rt') as f:
    for l in f:
        x = json.loads(l); DY[x['id']] = {int(k): v for k, v in x['rows'].items()}
tr, va = df[df.split == 'train'], df[df.split == 'valid']
m = lgb.train(PARAMS, lgb.Dataset(tr[cols], tr.top3), 3000, valid_sets=[lgb.Dataset(va[cols], va.top3)], callbacks=[lgb.early_stopping(100, verbose=False)])
df['h'] = m.predict(df[cols], num_iteration=m.best_iteration)
row = lambda a, b: ((DY.get(nid.get(a)) or {}).get(int(b)) or {})
df['sp'] = pd.to_numeric(pd.Series([row(a, b).get('sp') for a, b in zip(df.race, df.num)], index=df.index), errors='coerce')
MK = {'◎': 4, '○': 3, '▲': 2, '△': 1, '☆': 1, '注': 1}
mk = [MK.get(row(a, b).get('mark') or '', 0) for a, b in zip(df.race, df.num)]
g = df.groupby('race').sp
df['sp_z'] = ((df.sp - g.transform('mean')) / g.transform('std').replace(0, np.nan)).fillna(-1.5); df['sp_na'] = df.sp.isna().astype(int)
for k in (1, 2, 3, 4):
    df[f'mk{k}'] = [int(v == k) for v in mk]
df['lh'] = lg(df.h); df['has'] = [nid.get(a) in DY for a in df.race]
C2 = ['lh', 'sp_z', 'sp_na', 'mk1', 'mk2', 'mk3', 'mk4']
v2 = df[(df.split == 'valid') & df.has]
lr = LogisticRegression(C=1.0, max_iter=1000).fit(v2[C2], v2.top3)
df['s2'] = np.where(df.has, lr.predict_proba(df[C2])[:, 1], np.nan)
df['honshi'] = np.where(df.has, df.mk4 * 2 + df.mk3, np.nan) + np.where(df.has, df.sp_z * 0.01, 0)  # 本紙◎→○の順、同じ印はSP順
df['mkt'] = 1 / df.tan
RACE = {r['id']: r for r in races}


def nums(s):
    return tuple(int(x) for x in re.findall(r'\d+', str(s)))


def fuku(rid):
    d = {}
    for k, v in (RACE[rid].get('payouts') or {}).items():
        if k == '複勝':
            for p in v or []:
                c = nums(p.get('combo'))
                if len(c) == 1 and p.get('yen'):
                    d[c[0]] = float(p['yen'])
    return d


df = df[df.tan.notna() & df.pos.notna()].copy()
FK = {rid: fuku(rid) for rid in df.race.unique()}
df = df[df.race.map(lambda r: bool(FK.get(r)))]
df['fk'] = [FK[a].get(int(b), 0) if t else 0 for a, b, t in zip(df.race, df.num, df.top3)]
df['tw'] = np.where(df.win == 1, df.tan * 100, 0)
pre = df[(df.date >= VALID_END) & (df.date < LIVE)].copy()
pre['pr'] = pre.groupby('race').tan.rank(method='first').clip(upper=12)
EXP = pre.groupby('pr').top3.mean()
df['pr'] = df.groupby('race').tan.rank(method='first').clip(upper=12); df['exp'] = df.pr.map(EXP)
df['src'] = df.race.map(lambda r: RACE[r].get('src') or 'jra')


def top1(g, c):
    x = g[g[c].notna()]
    return x.sort_values(c, ascending=False).groupby('race').head(1)


def block(name, g):
    P(f'\n[{name}] {g.race.nunique()}レース {g.date.min()}〜{g.date.max()}')
    P(f'  {"":<10}{"AUC":>6}{"1位 勝率":>9}{"3着内":>7}{"人気より":>8}{"単回":>6}{"複回":>6}{"単回(最高除く)":>12}')
    for c, nm in (('h', 'HORSE'), ('s2', '合成'), ('honshi', '本紙◎'), ('mkt', '1番人気')):
        x = g[g[c].notna()]
        if x.race.nunique() < 20:
            P(f'  {nm:<10} データ不足（{x.race.nunique()}R）'); continue
        t = top1(x, c)
        auc = roc_auc_score(x.top3, x[c]) if c != 'honshi' else float('nan')
        ex = (t.tw.sum() - t.tw.max()) / (100 * (len(t) - 1))
        P(f'  {nm:<10}{auc:>6.3f}{t.win.mean():>9.1%}{t.top3.mean():>7.1%}{t.top3.mean() - t.exp.mean():>+8.1%}{t.tw.sum() / (100 * len(t)):>6.0%}{t.fk.sum() / (100 * len(t)):>6.0%}{ex:>12.0%}  ({len(t)}R)')


te = df[(df.date >= VALID_END) & (df.date < LIVE)]
lv = df[df.date >= LIVE]
block('参考：公開前のテスト期間 2026-01-01〜2026-11-20', te)
block('公開後 2026-11-21〜', lv)
P(f'  公開後でデイリーのページがあるレース {lv[lv.has].race.nunique()}/{lv.race.nunique()}')
P('\n[日ごと・公開後] HORSE1位 / 合成1位 / 1番人気 の 3着内率・複回')
for d_, g in lv.groupby('date'):
    o = []
    for c in ('h', 's2', 'mkt'):
        t = top1(g, c)
        o.append(f'{t.top3.mean():.0%}/{t.fk.sum() / (100 * max(1, len(t))):.0%}' if len(t) else '-')
    P(f'  {d_} {g.race.nunique():>3}R  ' + '   '.join(o))
P('\n[場ごと・公開後] 合成1位 3着内・複回 ｜ 1番人気')
lv = lv.copy(); lv['pn'] = lv.race.map(lambda r: RACE[r]['place_name'])
for pn, g in lv.groupby('pn'):
    a, b = top1(g, 's2'), top1(g, 'mkt')
    P(f'  {pn:<4}{g.race.nunique():>4}R  合成 {a.top3.mean():5.1%} 複{a.fk.sum() / (100 * max(1, len(a))):4.0%} ｜ 人気 {b.top3.mean():5.1%} 複{b.fk.sum() / (100 * len(b)):4.0%}')
