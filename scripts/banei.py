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


# ---- 走破タイムの基準（学習期間）：水分量・負担重量で説明できる分を除く ----
X, Y = [], []
for r in races:
    if r['date'] >= TRAIN_END or r.get('moisture') is None:
        continue
    for h in r['runners']:
        t = tsec(h.get('time'))
        if t and h.get('kg') and h.get('pos'):
            X.append([r['moisture'], h['kg'], r['moisture'] ** 2]); Y.append(t)
reg = LinearRegression().fit(np.array(X), np.array(Y))
P(f'  走破タイムの基準（学習期間 {len(Y)}走）：水分1%あたり {reg.coef_[0]:+.2f}秒、重量10kgあたり {reg.coef_[1] * 10:+.2f}秒')

hist = collections.defaultdict(list)      # horse_id -> [(date, dict)]
jst = collections.defaultdict(lambda: [0, 0]); tst = collections.defaultdict(lambda: [0, 0])
jday = []  # 騎手・調教師はその日より前だけ
rows = []
by_date = collections.defaultdict(list)
for r in races:
    by_date[r['date']].append(r)
JB = jst; TB = tst
JM = collections.defaultdict(dict); JR = collections.defaultdict(list); RSTR = {}
ELO = collections.defaultdict(lambda: 1500.0); ELN = collections.Counter()
for day in sorted(by_date):
    todays = by_date[day]
    for r in todays:
        rs = [h for h in r['runners'] if h.get('num')]
        n = len(rs)
        fin = [h for h in rs if h.get('pos')]
        fs = []
        for h in rs:
            hid = h.get('horse_id'); past = hist.get(hid, [])
            p5 = past[-5:]
            f = {'race': r['id'], 'date': r['date'], 'num': h['num'], 'pos': h.get('pos'), 'tan': h.get('tan'), 'pop': h.get('pop'),
                 'field': n, 'moist': r.get('moisture'), 'kg': h.get('kg'), 'hw': h.get('hw'), 'hw_diff': h.get('hw_diff'),
                 'age': int(re.sub(r'\D', '', h.get('sexage') or '') or 0) or None, 'sex': {'牡': 0, '牝': 1, 'セ': 2}.get((h.get('sexage') or ' ')[0]),
                 'waku': int(h['waku']) if str(h.get('waku') or '').isdigit() else None, 'nrun': len(past)}
            f['kg_hw'] = f['kg'] / f['hw'] if f['kg'] and f['hw'] else None
            if past:
                L = past[-1][1]
                f['kg_diff'] = (f['kg'] - L['kg']) if f['kg'] and L['kg'] else None
                f['days'] = dd(r['date'], past[-1][0])
                f['moist_diff'] = (f['moist'] - L['moist']) if f['moist'] is not None and L['moist'] is not None else None
                f['last_pp'] = L['pp']; f['last_fig'] = L['fig']; f['last_gap'] = L['gap']; f['last_kg_hw'] = L['kg_hw']
                f['pp5'] = np.mean([x[1]['pp'] for x in p5 if x[1]['pp'] is not None]) if any(x[1]['pp'] is not None for x in p5) else None
                figs = [x[1]['fig'] for x in p5 if x[1]['fig'] is not None]
                f['fig_best'] = max(figs) if figs else None; f['fig_mean'] = np.mean(figs) if figs else None
                f['gap5'] = np.mean([x[1]['gap'] for x in p5 if x[1]['gap'] is not None]) if any(x[1]['gap'] is not None for x in p5) else None
                f['win_r'] = np.mean([x[1]['pos'] == 1 for x in past]); f['top3_r'] = np.mean([bool(x[1]['pos']) and x[1]['pos'] <= 3 for x in past])
                # 今回と同じくらいの水分量（±0.8%）のときの着順
                if f['moist'] is not None:
                    sm = [x[1]['pp'] for x in past if x[1]['moist'] is not None and abs(x[1]['moist'] - f['moist']) <= 0.8 and x[1]['pp'] is not None]
                    f['pp_moist'] = np.mean(sm) if sm else None; f['n_moist'] = len(sm)
                # 重量が今回以上だったときの着順（重さへの強さ）
                if f['kg']:
                    hv = [x[1]['pp'] for x in past if x[1]['kg'] and x[1]['kg'] >= f['kg'] and x[1]['pp'] is not None]
                    f['pp_heavy'] = np.mean(hv) if hv else None
                f['kg_max_won'] = max([x[1]['kg'] for x in past if x[1]['pos'] and x[1]['pos'] <= 3 and x[1]['kg']] or [np.nan])
                f['kg_over_max'] = f['kg'] - f['kg_max_won'] if f['kg'] and f['kg_max_won'] == f['kg_max_won'] else None
            jk, tr_ = h.get('jockey') or '', re.sub(r'^\S*\s', '', h.get('trainer') or '')
            j = JB[jk]; t = TB[tr_]
            f['j_top3'] = (j[1] + 0.27 * 50) / (j[0] + 50); f['t_top3'] = (t[1] + 0.27 * 50) / (t[0] + 50)
            f['jockey'] = jk
            # 騎手×水分量：同じくらいの水分量（±0.8%）での騎手の3着内率 − 騎手全体
            if f['moist'] is not None:
                jm = JM[jk]; b = int(f['moist'] / 0.8)
                tot_ = [jm.get(k, [0, 0]) for k in (b - 1, b, b + 1)]
                n_ = sum(x[0] for x in tot_); k_ = sum(x[1] for x in tot_)
                f['j_moist'] = (k_ + f['j_top3'] * 30) / (n_ + 30) - f['j_top3']
            # 騎手の最近60日
            rc = [x for x in JR[jk] if dd(r['date'], x[0]) <= 60]
            f['j_recent'] = (sum(x[1] for x in rc) + f['j_top3'] * 20) / (len(rc) + 20) - f['j_top3']
            if past:
                # 障害と最後の脚（通過は 第1・第2障害などの計測点。ゴールまでの順位の上げ下げ）
                c = [x[1] for x in p5 if x[1].get('c_last') is not None]
                f['gain_after'] = np.mean([x['c_last'] - x['pp'] for x in c]) if c else None
                c2 = [x[1] for x in p5 if x[1].get('c_first') is not None and x[1].get('c_last') is not None]
                f['obs_move'] = np.mean([x['c_first'] - x['c_last'] for x in c2]) if c2 else None
                f['c_first5'] = np.mean([x['c_first'] for x in c2]) if c2 else None
                l3 = [x[1]['l3z'] for x in p5 if x[1].get('l3z') is not None]
                f['l3z5'] = np.mean(l3) if l3 else None
                st_ = [x[1]['str'] for x in past[-3:] if x[1].get('str') is not None]
                f['last_str'] = np.mean(st_) if st_ else None
            f['elo'] = ELO[hid] if hid else 1500.0; f['elo_n'] = ELN[hid]
            fs.append(f)
        sv = [x['fig_mean'] for x in fs if x.get('fig_mean') is not None]
        rstr = float(np.mean(sv)) if len(sv) >= 3 else None  # 出走メンバーの強さ（クラスの代わり）
        for f in fs:
            f['field_str'] = rstr
            f['str_diff'] = (rstr - f['last_str']) if rstr is not None and f.get('last_str') is not None else None  # 昇級・降級の代わり
            RSTR[r['id']] = rstr
            rows.append(f)
    # 強さのレート（Elo 型）：同じレースの全組み合わせで勝ち負けを数え、日の終わりに更新
    for r in todays:
        fin = [h for h in r['runners'] if h.get('pos') and h.get('horse_id')]
        if len(fin) < 3:
            continue
        dl = collections.Counter()
        for a_ in fin:
            for b_ in fin:
                if a_ is b_:
                    continue
                ea = 1 / (1 + 10 ** ((ELO[b_['horse_id']] - ELO[a_['horse_id']]) / 400))
                dl[a_['horse_id']] += (1.0 if a_['pos'] < b_['pos'] else 0.0) - ea
        for k, v in dl.items():
            ELO[k] += 24 * v / (len(fin) - 1); ELN[k] += 1
    # この日の結果を履歴に足す（次の日から使う）
    for r in todays:
        rs = [h for h in r['runners'] if h.get('num')]
        n = len(rs); fin = [h for h in rs if h.get('pos')]
        wt = min([tsec(h.get('time')) for h in fin if tsec(h.get('time'))] or [None]) if fin else None
        for h in rs:
            t = tsec(h.get('time'))
            fig = None
            if t and r.get('moisture') is not None and h.get('kg'):
                fig = float(reg.predict([[r['moisture'], h['kg'], r['moisture'] ** 2]])[0] - t)
            cs_ = h.get('corners') or []
            l3s = [x.get('last3f') for x in fin if x.get('last3f')]
            rec_x = {'c_first': (cs_[0] - 1) / max(1, n - 1) if cs_ else None, 'c_last': (cs_[-1] - 1) / max(1, n - 1) if cs_ else None,
                     'l3z': ((np.mean(l3s) - h['last3f']) / (np.std(l3s) or 1)) if h.get('last3f') and len(l3s) >= 3 else None, 'str': RSTR.get(r['id'])}
            rec = {**rec_x, 'pos': h.get('pos'), 'pp': (h['pos'] - 1) / max(1, n - 1) if h.get('pos') else 1.0, 'kg': h.get('kg'), 'moist': r.get('moisture'),
                   'fig': fig, 'gap': (t - wt) if t and wt else None, 'kg_hw': h['kg'] / h['hw'] if h.get('kg') and h.get('hw') else None}
            if h.get('horse_id'):
                hist[h['horse_id']].append((r['date'], rec))
            t3 = 1 if h.get('pos') and h['pos'] <= 3 else 0
            jk, tr_ = h.get('jockey') or '', re.sub(r'^\S*\s', '', h.get('trainer') or '')
            JB[jk][0] += 1; JB[jk][1] += t3; TB[tr_][0] += 1; TB[tr_][1] += t3
            if r.get('moisture') is not None:
                b = int(r['moisture'] / 0.8); JM[jk].setdefault(b, [0, 0]); JM[jk][b][0] += 1; JM[jk][b][1] += t3
            JR[jk].append((r['date'], t3))
df = pd.DataFrame(rows)
df = df[df.pos.notna() | df.tan.notna()]
df['top3'] = ((df.pos >= 1) & (df.pos <= 3)).astype(int); df['win'] = (df.pos == 1).astype(int)
for c in ('kg', 'hw', 'fig_best', 'fig_mean', 'pp5', 'last_fig', 'kg_hw', 'j_top3', 'gap5', 'pp_moist', 'kg_diff', 'gain_after', 'obs_move', 'c_first5', 'l3z5', 'j_moist', 'j_recent', 'elo'):
    g = df.groupby('race')[c]
    df[c + '_z'] = (df[c] - g.transform('mean')) / g.transform('std').replace(0, np.nan)
df['kg_x_hwd'] = df.kg_diff * df.hw_diff  # オーナー指定：重量の増減 × 体重の増減
df['split'] = np.where(df.date < TRAIN_END, 'train', np.where(df.date < VALID_END, 'valid', 'test'))
df['mkt'] = 1 / df.tan
df = df[df.field >= 5]
FE = ['field', 'moist', 'kg', 'hw', 'hw_diff', 'age', 'sex', 'waku', 'nrun', 'kg_hw', 'kg_diff', 'days', 'moist_diff', 'last_pp', 'last_fig', 'last_gap', 'last_kg_hw',
      'pp5', 'fig_best', 'fig_mean', 'gap5', 'win_r', 'top3_r', 'pp_moist', 'n_moist', 'pp_heavy', 'kg_over_max', 'j_top3', 't_top3', 'kg_x_hwd',
      'j_moist', 'j_recent', 'gain_after', 'obs_move', 'c_first5', 'l3z5', 'field_str', 'str_diff', 'elo', 'elo_n'] + [c for c in df.columns if c.endswith('_z')]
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
