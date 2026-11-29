"""BN-2/BN-3：ばんえい（帯広）の物差しと、ばんえい用の指数（オッズ不使用）。

データ：bandata/races（db.netkeiba、2024-11-15〜）。学習〜2025-08-15／検証〜2025-11-16／テスト 2025-11-17〜（地方と同じ区切り）。
指数の材料はすべて「そのレースより前」の走りだけから作る。オッズ・人気は物差しと比べにだけ使う。
オーナー指定（2026-11-28）：馬体重の増減 × 負担重量（前走からの増減・重量÷馬体重）を必ず見る。
出力は集計値だけ。使い方：python3 scripts/banei.py bandata
"""
import gzip, json, os, sys, re, collections, datetime
import numpy as np, pandas as pd, lightgbm as lgb
from sklearn.metrics import roc_auc_score, log_loss
from sklearn.linear_model import LinearRegression
P = print
D = sys.argv[1]
TRAIN_END, VALID_END = '20250816', '20251117'
races = {}
for fn in sorted(os.listdir(f'{D}/races')):
    with gzip.open(f'{D}/races/{fn}', 'rt') as f:
        for l in f:
            r = json.loads(l)
            races[r['id']] = r
races = sorted(races.values(), key=lambda r: (r['date'], r['rno']))
P(f'ばんえい {len(races)}レース {races[0]["date"]}〜{races[-1]["date"]}')
mo = [r.get('moisture') for r in races]
P(f'  水分量が取れたレース {sum(m is not None for m in mo)}/{len(races)}  分布 ' + (f'最小{np.nanmin([m for m in mo if m is not None]):.1f} 中央{np.nanmedian([m for m in mo if m is not None]):.1f} 最大{np.nanmax([m for m in mo if m is not None]):.1f}' if any(m is not None for m in mo) else ''))


def tsec(s):
    m = re.match(r'(\d+):(\d+(?:\.\d+)?)', s or '')
    return int(m.group(1)) * 60 + float(m.group(2)) if m else None


def dd(a, b):
    return (datetime.date(int(a[:4]), int(a[4:6]), int(a[6:])) - datetime.date(int(b[:4]), int(b[4:6]), int(b[6:]))).days


sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from keiba import banei as BAN
tsec, dd = BAN.tsec, BAN.dd
df, FE = BAN.frame(races, TRAIN_END, VALID_END, P)
df = df[(df.pos.notna() | df.tan.notna()) & (df.field >= 5)]
tr, va, te = df[df.split == 'train'], df[df.split == 'valid'], df[df.split == 'test'].copy()
P(f'\n学習 {tr.race.nunique()}R ／ 検証 {va.race.nunique()}R ／ テスト {te.race.nunique()}R（{te.date.min()}〜{te.date.max()}）')

# ---- BN-2 物差し ----
PAY = {}
for r in races:
    d = {}
    for k in ('単勝', '複勝'):
        for p in (r.get('payouts') or {}).get(k) or []:
            try:
                d[(k, int(p['combo']))] = float(p['yen'])
            except Exception:  # noqa
                pass
    PAY[r['id']] = d
te['tw'] = [PAY[a].get(('単勝', int(b)), 0) if w else 0 for a, b, w in zip(te.race, te.num, te.win)]
te['fk'] = [PAY[a].get(('複勝', int(b)), 0) if t else 0 for a, b, t in zip(te.race, te.num, te.top3)]
x = te[te.mkt.notna()]
P(f'\n[BN-2] 物差し（テスト期間）：人気順の 3着以内AUC {roc_auc_score(x.top3, x.mkt):.3f}・1着AUC {roc_auc_score(x.win, x.mkt):.3f}')
f1 = te[te['pop'] == 1]
P(f'  1番人気 {len(f1)}頭 勝率 {f1.win.mean():.1%} 3着内 {f1.top3.mean():.1%} 単回 {f1.tw.sum() / (100 * len(f1)):.0%} 複回 {f1.fk.sum() / (100 * len(f1)):.0%}')
P(f'  全頭の単回 {te.tw.sum() / (100 * len(te)):.0%} 複回 {te.fk.sum() / (100 * len(te)):.0%}')

# ---- BN-3 指数 ----
PARAMS = dict(objective='binary', learning_rate=0.03, num_leaves=15, min_data_in_leaf=100, feature_fraction=0.8,
              bagging_fraction=0.8, bagging_freq=1, lambda_l2=5.0, verbose=-1, seed=7)


def fit(cs, y='top3'):
    return lgb.train(PARAMS, lgb.Dataset(tr[cs], tr[y]), 3000, valid_sets=[lgb.Dataset(va[cs], va[y])], callbacks=[lgb.early_stopping(150, verbose=False)])


P('\n[BN-3] ばんえい用の指数（オッズ不使用）テスト期間：3着以内 AUC / logloss ・ 1着 AUC')
base = [c for c in FE if c not in ('kg_x_hwd',)]
NEW = {'j_moist', 'j_recent', 'gain_after', 'obs_move', 'c_first5', 'l3z5', 'field_str', 'str_diff', 'elo', 'elo_n', 'elo_z'} | {c + '_z' for c in ('gain_after', 'obs_move', 'c_first5', 'l3z5', 'j_moist', 'j_recent')}
res = {}
for nm, cs in (('近走の着順だけ', ['field', 'last_pp', 'pp5', 'top3_r', 'win_r', 'nrun']), ('指数（重量×体重なし）', [c for c in base if c not in ('kg_diff', 'kg_diff_z', 'hw_diff') and c not in NEW]),
               ('指数（1回目の要素）', [c for c in FE if c not in NEW]), ('指数（Eloなし）', [c for c in FE if not c.startswith('elo')]), ('Eloだけ', ['elo', 'elo_z', 'elo_n', 'field']), ('指数（全部）', FE)):
    m = fit(cs); p = m.predict(te[cs], num_iteration=m.best_iteration); mw = fit(cs, 'win'); pw = mw.predict(te[cs], num_iteration=mw.best_iteration)
    te['p_' + nm] = p; res[nm] = (m, cs)
    P(f'  {nm:<20} {roc_auc_score(te.top3, p):.3f} / {log_loss(te.top3, p):.4f} ・ {roc_auc_score(te.win, pw):.3f}')
m, cs = res['指数（全部）']
imp = dict(zip(cs, m.feature_importance('gain'))); tot = sum(imp.values())
P('  効いている要素：' + '  '.join(f'{k} {v / tot:.0%}' for k, v in sorted(imp.items(), key=lambda x: -x[1])[:14]))
te['month'] = te.date.str[:6]; w = 0
for mo_, g in te.groupby('month'):
    a, b = roc_auc_score(g.top3, g['p_指数（全部）']), roc_auc_score(g.top3, g.mkt)
    P(f'  {mo_} {g.race.nunique():>3}R 指数 {a:.3f} 人気 {b:.3f}')
y = te.sort_values('p_指数（全部）', ascending=False).groupby('race').head(1)
P(f'  指数1位 {len(y)}頭 勝率 {y.win.mean():.1%} 3着内 {y.top3.mean():.1%} 単回 {y.tw.sum() / (100 * len(y)):.0%} 複回 {y.fk.sum() / (100 * len(y)):.0%} 平均人気 {y["pop"].mean():.1f}')

# ---- オーナー指定：重量の増減 × 体重の増減 ----
P('\n[BN-3a] 重量の増減 × 体重の増減（全期間、前走がある馬）：3着内率 実際 / 人気から見込まれる率（差）・複回')
alld = df[df.kg_diff.notna() & df.hw_diff.notna() & df['pop'].notna()].copy()
exp = df[df.split == 'train'].groupby('pop').top3.mean()
alld['exp'] = alld['pop'].map(exp).fillna(exp.iloc[-1])
alld['fk'] = [PAY[a].get(('複勝', int(b)), 0) if t else 0 for a, b, t in zip(alld.race, alld.num, alld.top3)]
alld['kgb'] = pd.cut(alld.kg_diff, [-999, -11, -1, 0, 10, 20, 999], labels=['重量−11以上減', '−10〜−1', '同じ', '+1〜+10', '+11〜+20', '+21以上増'])
alld['hwb'] = pd.cut(alld.hw_diff, [-999, -11, -1, 0, 10, 999], labels=['体重−11以上', '−10〜−1', '±0', '+1〜+10', '+11以上'])
tab = alld.groupby(['kgb', 'hwb'], observed=True).agg(n=('top3', 'size'), act=('top3', 'mean'), ex=('exp', 'mean'), fk=('fk', 'mean'))
for (a, b), r_ in tab.iterrows():
    if r_.n >= 80:
        P(f'  {a:<10} {b:<9} n={int(r_.n):>5}  {r_.act:5.1%} / {r_.ex:5.1%}（{r_.act - r_.ex:+5.1%}）複回 {r_.fk:4.0f}%')
P('  重量÷馬体重（帯ごと）：' + '  '.join(f'{k} {g.top3.mean() - g.exp.mean():+.1%}(n{len(g)})' for k, g in alld.assign(b=pd.qcut(alld.kg_hw, 5)).groupby('b', observed=True)))
for mb, g0 in alld.assign(mb=pd.cut(alld.moist, [-1, 1.5, 2.5, 3.5, 99], labels=['水分〜1.5', '1.6〜2.5', '2.6〜3.5', '3.6〜'])).groupby('mb', observed=True):
    s = g0.groupby(pd.cut(g0.kg_diff, [-999, -1, 0, 10, 999], labels=['重量減', '同じ', '+1〜10', '+11〜']), observed=True).apply(lambda g: f'{g.top3.mean() - g.exp.mean():+.1%}(n{len(g)})', include_groups=False)
    P(f'  {mb}：' + '  '.join(f'{k} {v}' for k, v in s.items()))
# 偏りの確認：同じ組み合わせが前半（学習＋検証）と後半（テスト）で同じ向きか
P('\n[BN-3b] 前半（〜2025-11-16）と後半（テスト）で同じ向きか（3着内率の差：実際−人気からの見込み）')
alld['half'] = np.where(alld.split == 'test', '後半', '前半')
alld['grp'] = np.select([(alld.kg_diff > 10) & (alld.hw_diff < -10), (alld.kg_diff > 0) & (alld.hw_diff < 0), (alld.kg_diff < 0) & (alld.hw_diff > 0),
                         (alld.kg_diff == 0) & (alld.hw_diff <= -11), (alld.kg_diff > 0) & (alld.hw_diff > 10)],
                        ['重量+11以上・体重−11以上', '重量増・体重減', '重量減・体重増', '重量同じ・体重−11以上', '重量増・体重+11以上'], 'その他')
for gname, g in alld.groupby('grp'):
    s = '  '.join(f'{h} {x.top3.mean() - x.exp.mean():+.1%}(n{len(x)}, 複回{x.fk.mean():.0f}%)' for h, x in g.groupby('half'))
    P(f'  {gname:<20} {s}')

# ---- BN-5 外部指数（水分ボンバー・かよちん）にばんえいがあるか ----
E_ = 'extdata'
for k in ('sbo', 'kayo'):
    d_ = f'{E_}/{k}'; n65 = nall = 0
    for fn in (sorted(os.listdir(d_)) if os.path.isdir(d_) else []):
        with gzip.open(f'{d_}/{fn}', 'rt') as f:
            for l in f:
                x = json.loads(l); nall += 1; n65 += str(x.get('place')) == '65'
    P(f'[BN-5] {k}：全 {nall}レース中 ばんえい {n65}レース')

# ---- BN-5 かよちん（ばんえい）＋指数の合成 ----
KY = {}
d_ = 'extban/kayo'
for fn in (sorted(os.listdir(d_)) if os.path.isdir(d_) else []):
    with gzip.open(f'{d_}/{fn}', 'rt') as f:
        for l in f:
            x = json.loads(l)
            v = {int(k): float(vv) for k, vv in x['idx'].items()}
            if len(v) >= 3:
                m_, s_ = np.mean(list(v.values())), np.std(list(v.values())) or 1
                for k, vv in v.items():
                    KY[(x['date'], int(x['rno']), k)] = (vv - m_) / s_
RN = {r['id']: r['rno'] for r in races}
for d0 in (df, te):
    d0['ky'] = [KY.get((a, RN[b], int(c)), np.nan) for a, b, c in zip(d0.date, d0.race, d0.num)]
tr, va = df[df.split == 'train'], df[df.split == 'valid']
P(f'\n[BN-5] かよちん（ばんえい）：指数のある馬 学習 {tr.ky.notna().mean():.0%} 検証 {va.ky.notna().mean():.0%} テスト {te.ky.notna().mean():.0%}')
x = te[te.ky.notna()]
if len(x) > 500:
    P(f'  テスト（かよちんのある馬）3着以内AUC：かよちん {roc_auc_score(x.top3, x.ky):.3f}  指数 {roc_auc_score(x.top3, x["p_指数（全部）"]):.3f}  人気 {roc_auc_score(x.top3, x.mkt.fillna(0)):.3f}')
    df['ky_have'] = df.ky.notna().astype(int); te['ky_have'] = te.ky.notna().astype(int)
    tr, va = df[df.split == 'train'], df[df.split == 'valid']
    c2 = FE + ['ky', 'ky_have']
    m2 = fit(c2); te['p_s2'] = m2.predict(te[c2], num_iteration=m2.best_iteration)
    x = te[te.ky.notna()]
    P(f'  合成（指数＋かよちん）：全体 {roc_auc_score(te.top3, te.p_s2):.3f}（指数 {roc_auc_score(te.top3, te["p_指数（全部）"]):.3f}）  かよちんのある馬 {roc_auc_score(x.top3, x.p_s2):.3f}')
    w = sum(roc_auc_score(g.top3, g.p_s2) > roc_auc_score(g.top3, g['p_指数（全部）']) for _, g in te.groupby('month'))
    P(f'  合成が指数より良い月 {w}/{te.month.nunique()}')
    y = te.sort_values('p_s2', ascending=False).groupby('race').head(1)
    P(f'  合成1位 {len(y)}頭 勝率 {y.win.mean():.1%} 3着内 {y.top3.mean():.1%} 単回 {y.tw.sum() / (100 * len(y)):.0%} 複回 {y.fk.sum() / (100 * len(y)):.0%} 平均人気 {y["pop"].mean():.1f}')
