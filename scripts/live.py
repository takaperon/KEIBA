"""LV：アプリを使い始めてから（2026-11-17〜）の地方の成績（2026-12-11 オーナー「データもとれてきたと思うから一回どんな感じの成績か出して」）。

指数のモデルはアプリ公開前のデータ（〜2025-11-16 の学習・検証）だけで作り、公開後の期間は一度も設計に使っていない期間として見る。
比べるもの：HORSE（オッズ不使用）、合成（HORSE＋外部指数）、かよちん単独、1番人気（確定オッズ＝締切前には分からない参考）。
新馬戦（出走馬の8割以上が初出走）も分けて出す（オーナー 2026-12-11「新馬戦は何で判断してる？」）。
出力は集計値だけ。使い方：python3 scripts/live.py nar nardata extdata
"""
import gzip, json, os, sys, re, collections
import numpy as np, pandas as pd, lightgbm as lgb
from sklearn.metrics import roc_auc_score
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from keiba import ped_mark as PMK
LIVE = '20261117'
ped = json.load(open('peddata/ped.json')) if os.path.exists('peddata/ped.json') else {}
PARAMS = dict(objective='binary', learning_rate=0.05, num_leaves=31, min_data_in_leaf=200, feature_fraction=0.8,
              bagging_fraction=0.8, bagging_freq=1, lambda_l2=5.0, verbose=-1, seed=7)
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '_nar_frame.py')).read())
P(f'データ {df.date.min()}〜{df.date.max()}')
tr, va = df[df.split == 'train'], df[df.split == 'valid']
m = lgb.train(PARAMS, lgb.Dataset(tr[cols], tr.top3), 3000, valid_sets=[lgb.Dataset(va[cols], va.top3)], callbacks=[lgb.early_stopping(100, verbose=False)])
df['h'] = m.predict(df[cols], num_iteration=m.best_iteration)
c2 = cols + ['ext_w', 'ext_have']
m2 = lgb.train(PARAMS, lgb.Dataset(tr[c2], tr.top3), 3000, valid_sets=[lgb.Dataset(va[c2], va.top3)], callbacks=[lgb.early_stopping(100, verbose=False)])
df['s2'] = np.where(df.ext_have == 1, m2.predict(df[c2], num_iteration=m2.best_iteration), np.nan)
df['mkt'] = 1 / df.tan
# 血統◎（アプリと同じ：その日より前のデータで作る。ここでは公開日より前で固定）
if ped:
    good = PMK.build(races, ped, LIVE)
    hid = {(r['id'], h.get('num')): h.get('horse_id') for r in races for h in r['runners']}
    pmv = []
    for a, b in zip(df.race, df.num):
        p = ped.get(hid.get((a, b)) or ''); r = RACE[a]
        pmv.append(PMK.mark(good, r['place'], r.get('surface'), r.get('distance'), r.get('going'), p[0], p[2], r.get('place_name'))[0] if p else 0)
    df['pm'] = pmv
else:
    df['pm'] = 0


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
df['pop1'] = df.groupby('race').tan.rank(method='first') == 1
# 人気ごとの3着内率（公開前の1年）→ 期待値との差
pre = df[(df.date >= VALID_END) & (df.date < LIVE)].copy()
pre['pr'] = pre.groupby('race').tan.rank(method='first').clip(upper=12)
EXP = pre.groupby('pr').top3.mean()
df['pr'] = df.groupby('race').tan.rank(method='first').clip(upper=12)
df['exp'] = df.pr.map(EXP)
nshin = df.groupby('race').n_runs.transform(lambda s: (s.fillna(0) == 0).mean())
df['shinba'] = nshin >= 0.8
PN = {r['id']: (r.get('place_name') or r['place']) for r in races}
df['pn'] = df.race.map(PN)


def top1(g, c):
    x = g[g[c].notna()]
    return x.sort_values(c, ascending=False).groupby('race').head(1)


def block(name, g):
    P(f'\n[{name}] {g.race.nunique()}レース {g.date.min()}〜{g.date.max()}')
    P(f'  {"":<10}{"AUC":>6}{"1位 勝率":>9}{"3着内":>7}{"人気より":>8}{"単回":>6}{"複回":>6}{"複回(最高除く)":>12}')
    for c, nm in (('h', 'HORSE'), ('s2', '合成'), ('ky', 'かよちん'), ('mkt', '1番人気')):
        x = g[g[c].notna()]
        if x.race.nunique() < 20:
            P(f'  {nm:<10} データ不足（{x.race.nunique()}R）'); continue
        t = top1(x, c)
        auc = roc_auc_score(x.top3, x[c]) if x.top3.nunique() > 1 else float('nan')
        ex = (t.fk.sum() - t.fk.max()) / (100 * (len(t) - 1))
        P(f'  {nm:<10}{auc:>6.3f}{t.win.mean():>9.1%}{t.top3.mean():>7.1%}{t.top3.mean() - t.exp.mean():>+8.1%}{t.tw.sum() / (100 * len(t)):>6.0%}{t.fk.sum() / (100 * len(t)):>6.0%}{ex:>12.0%}  ({len(t)}R)')


te = df[(df.date >= VALID_END) & (df.date < LIVE)]
lv = df[df.date >= LIVE]
block('参考：公開前のテスト期間 2025-11-17〜2026-11-16', te)
block('アプリ公開後 2026-11-17〜', lv)
# 週ごと（合成1位）
P('\n[週ごと] 合成1位の 3着内率 / 複回（1番人気の 3着内率 / 複回）')
lv = lv.copy(); lv['wk'] = pd.to_datetime(lv.date).dt.to_period('W-SUN').astype(str)
for wk, g in lv.groupby('wk'):
    a, b = top1(g, 's2'), top1(g, 'mkt')
    P(f'  {wk}  {g.race.nunique():>4}R  合成 {a.top3.mean():.1%} / {a.fk.sum() / (100 * max(1, len(a))):.0%}   人気 {b.top3.mean():.1%} / {b.fk.sum() / (100 * len(b)):.0%}')
# 場ごと
P('\n[場ごと・公開後] 合成1位 3着内率 人気より 複回 ｜ 1番人気 3着内率 複回')
for pn, g in lv.groupby('pn'):
    a, b = top1(g, 's2'), top1(g, 'mkt')
    if len(a) < 15:
        continue
    P(f'  {pn:<5}{g.race.nunique():>4}R  合成 {a.top3.mean():5.1%} {a.top3.mean() - a.exp.mean():+5.1%} 複{a.fk.sum() / (100 * len(a)):4.0%} ｜ 人気 {b.top3.mean():5.1%} 複{b.fk.sum() / (100 * len(b)):4.0%}')
# 新馬戦
block('新馬戦・公開前のテスト期間', te[te.shinba])
block('新馬戦・公開後', lv[lv.shinba])
# 血統◎
for nm, g in (('公開前のテスト期間', te), ('公開後', lv)):
    x = g[g.pm == 2]
    if len(x):
        P(f'\n[血統◎・{nm}] {len(x)}頭 3着内 {x.top3.mean():.1%}（同じ人気の平均 {x.exp.mean():.1%}、差 {x.top3.mean() - x.exp.mean():+.1%}） 複回 {x.fk.sum() / (100 * len(x)):.0%}')
