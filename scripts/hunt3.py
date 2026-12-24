"""HUNT3（2026-12-24 オーナー「回収率100にいかないのはもっと条件を細分化しないから。現状のファクターで足りないなら集めて」）。

1頭ずつの単勝・複勝を、細かい条件で探し直す。新しく足すファクター（どれも「そのレースの前の日まで」の結果だけで作る）：
  騎手・調教師・騎手×調教師・騎手×場の成績、前走（着順・人気・オッズ・着順の割合・1角位置・上がり順位・距離・場・間隔）、
  乗り替わり、馬の通算/同じ場/同じ距離帯の3着内率、父・母父の3着内率、外部指数（かよちん・水分ボンバー）、馬体重の増減、斤量、性齢、枠、発走時刻
R1 条件探し：オッズ帯（必ず入れる）× ファクター1〜3つ。発見 〜2025-11-16 で選び、確認 2025-11-17〜 で一度だけ確かめる
R2 期待値モデル：全部のファクター＋市場の勝率を入れた LightGBM（学習 〜2025-11-16）。買う基準は 2025-11-17〜2026-05-31 で選び、
   2026-06-01〜 に一度だけ当てる
オッズ・人気は確定（締切前には分からない＝参考）。出力は集計値だけ。使い方：python3 scripts/hunt3.py nardata extdata peddata
"""
import gzip, json, os, sys, re, collections, itertools, traceback
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from keiba import nar_features as NF
P = lambda *a: print(*a, flush=True)
NARD, EXTD, PEDD = sys.argv[1], sys.argv[2], sys.argv[3]
D1_END, C_SPLIT = '20251117', '20260601'

races = {}
for fn in sorted(os.listdir(f'{NARD}/races')):
    with gzip.open(f'{NARD}/races/{fn}', 'rt') as f:
        for l in f:
            r = json.loads(l)
            if r['place'] != '65':
                races[r['id']] = r
races = sorted(races.values(), key=lambda r: (r['date'], r.get('post_time') or '', r['place'], r['rno']))


def yen(v):
    try:
        return float(str(v).replace(',', ''))
    except Exception:  # noqa
        return None


def cls_of(name):
    n = (name or '').translate(str.maketrans('０１２３４５６７８９ＡＢＣ', '0123456789ABC'))
    if re.search(r'新馬|デビュー|ファーストステップ|New Beginning|ビギナーズ', n):
        return '新馬'
    lv = NF.class_level(n)
    if lv == 10:
        return '重賞'
    if '2歳' in n:
        return '2歳'
    if '3歳' in n:
        return '3歳'
    if lv is None:
        return '他'
    return 'A' if lv >= 8 else 'B' if lv >= 5 else 'C'


# ---- 外部指数 ----
def dev(vals):
    xs = [v for v in vals.values() if v is not None]
    if len(xs) < 3:
        return {}
    m = sum(xs) / len(xs); sd = (sum((x - m) ** 2 for x in xs) / len(xs)) ** .5 or 1
    return {k: 50 + 10 * (v - m) / sd for k, v in vals.items() if v is not None}


EXT = collections.defaultdict(dict)
for kind in ('sbo', 'kayo'):
    d = f'{EXTD}/{kind}'
    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        with gzip.open(f'{d}/{fn}', 'rt') as f:
            for l in f:
                x = json.loads(l)
                v = {int(k): (vv.get('avg') if isinstance(vv, dict) else vv) for k, vv in x['idx'].items()}
                EXT[(x['date'], x['place'], int(x['rno']))][kind] = dev(v)
ped = json.load(open(f'{PEDD}/ped.json')) if os.path.exists(f'{PEDD}/ped.json') else {}
P(f'外部指数 {len(EXT)}R分、血統 {len(ped)}頭分')

rows = []
for r in races:
    pay = r.get('payouts') or {}
    W, PL = {}, {}
    for kind, D in (('単勝', W), ('複勝', PL)):
        for p in pay.get(kind) or []:
            for n in re.findall(r'\d+', str(p.get('combo'))):
                D[int(n)] = D.get(int(n), 0) + (yen(p.get('yen')) or 0)
    rn = [h for h in r['runners'] if h.get('num') and h.get('tan') and h.get('pop')]
    if len(rn) < 5 or not W or not PL:
        continue
    q = {h['num']: 1 / h['tan'] for h in rn}; sq = sum(q.values())
    e = EXT.get((r['date'], r['place'], r['rno'])) or {}
    pt = r.get('post_time') or ''
    hr = int(pt[:2]) if re.match(r'\d\d:', pt) else np.nan
    l3 = sorted([h['last3f'] for h in r['runners'] if h.get('last3f')])
    fld = len(rn)
    for h in r['runners']:
        if not h.get('num'):
            continue
        sa = h.get('sexage') or ''
        pid = ped.get(h.get('horse_id') or '') or [None, None, None]
        c = h.get('corners') or []
        rows.append(dict(race=r['id'], date=r['date'], month=r['date'][:6], venue=r.get('place_name'), dist=r.get('distance') or 0, going=r.get('going') or '?',
                         cls=cls_of(r.get('race_name')), clv=NF.class_level(r.get('race_name')), field=fld, rno=r['rno'], hour=hr, num=h['num'],
                         waku=int(h['waku']) if str(h.get('waku') or '').isdigit() else np.nan, horse=h.get('horse_id'), jockey=h.get('jockey'),
                         trainer=h.get('trainer'), sex=sa[:1], age=int(sa[1:]) if sa[1:].isdigit() else np.nan, kg=h.get('kg'), hw=h.get('hw'), hwd=h.get('hw_diff'),
                         tan=h.get('tan'), pop=h.get('pop'), pos=h.get('pos'), run=bool(h.get('tan') and h.get('pop')),
                         pm=(q.get(h['num'], 0) / sq) if h.get('tan') and h.get('pop') else np.nan,
                         c1=(c[0] / fld) if c else np.nan, l3r=(l3.index(h['last3f']) + 1) / len(l3) if h.get('last3f') in l3 else np.nan,
                         w=W.get(h['num'], 0.0), pl=PL.get(h['num'], 0.0), kayo=(e.get('kayo') or {}).get(h['num'], np.nan),
                         sbo=(e.get('sbo') or {}).get(h['num'], np.nan), sire=pid[0], dsire=pid[2] if len(pid) > 2 else None))
H = pd.DataFrame(rows)
H['top3'] = ((H.pos >= 1) & (H.pos <= 3)).astype(float); H['win'] = (H.pos == 1).astype(float)
H['dband'] = pd.cut(H.dist, [0, 1000, 1300, 1600, 1900, 9999], labels=['〜1000', '1001-1300', '1301-1600', '1601-1900', '1901〜']).astype(str)
H = H.sort_values(['date', 'race', 'num']).reset_index(drop=True)
P(f'出走 {len(H)}（オッズあり {int(H.run.sum())}）{H.date.min()}〜{H.date.max()}')


# ---- その日より前の成績（縮小推定） ----
def prior(keys, target, k=20, name=None):
    d = H[H.run].groupby(keys + ['date'])[target].agg(['sum', 'count'])
    cum = d.groupby(level=list(range(len(keys)))).cumsum() - d
    m = H.loc[H.run, target].mean()
    rate = (cum['sum'] + m * k) / (cum['count'] + k)
    out = H[keys + ['date']].merge(rate.rename('v').reset_index(), on=keys + ['date'], how='left')['v'].values
    cnt = H[keys + ['date']].merge(cum['count'].rename('c').reset_index(), on=keys + ['date'], how='left')['c'].values
    return out, cnt


for keys, nm in ((['jockey'], 'j'), (['trainer'], 't'), (['jockey', 'trainer'], 'jt'), (['jockey', 'venue'], 'jv'), (['sire'], 's'), (['dsire'], 'ds'),
                 (['horse'], 'h'), (['horse', 'venue'], 'hv'), (['horse', 'dband'], 'hd')):
    H[nm + '3'], H[nm + 'n'] = prior(keys, 'top3', k=30 if nm in ('s', 'ds') else 20)
    if nm in ('j', 't', 'jv'):
        H[nm + '1'], _ = prior(keys, 'win')
# 騎手・調教師の「人気から見込まれる3着内率との差」（腕の目安。市場を超える分）
H['exp3'] = np.nan
mk = H.run
H.loc[mk, 'exp3'] = H.loc[mk].groupby(pd.cut(H.loc[mk, 'pm'], [0, .02, .04, .07, .1, .15, .2, .3, .45, 1.01])).top3.transform('mean')
H['res3'] = H.top3 - H.exp3
for keys, nm in ((['jockey'], 'jr'), (['trainer'], 'tr'), (['jockey', 'trainer'], 'jtr')):
    d = H[H.run].groupby(keys + ['date']).res3.agg(['sum', 'count'])
    cum = d.groupby(level=list(range(len(keys)))).cumsum() - d
    rate = cum['sum'] / (cum['count'] + 30)
    H[nm] = H[keys + ['date']].merge(rate.rename('v').reset_index(), on=keys + ['date'], how='left')['v'].values
# 前走
g = H.groupby('horse')
for c in ('date', 'pos', 'pop', 'tan', 'field', 'dist', 'venue', 'jockey', 'c1', 'l3r', 'clv', 'trainer'):
    H['p_' + c] = g[c].shift(1)
H.loc[H.horse.isna(), [c for c in H.columns if c.startswith('p_')]] = np.nan
H['days'] = (pd.to_datetime(H.date) - pd.to_datetime(H.p_date)).dt.days
H['p_rel'] = H.p_pos / H.p_field
H['ddiff'] = H.dist - H.p_dist
H['jchg'] = np.where(H.p_jockey.isna(), np.nan, (H.jockey != H.p_jockey).astype(float))
H['tchg'] = np.where(H.p_trainer.isna(), np.nan, (H.trainer != H.p_trainer).astype(float))
H['vchg'] = np.where(H.p_venue.isna(), np.nan, (H.venue != H.p_venue).astype(float))
H['cdiff'] = H.clv - H.p_clv
H['p_gap'] = H.p_pos - H.p_pop      # 前走 人気より何着下だったか
H['nruns'] = g.cumcount()
R = H[H.run & H.tan.notna()].copy()
R['per'] = np.where(R.date < D1_END, '発見', '確認')
P(f'買える出走 {len(R)}頭（発見 {int((R.per == "発見").sum())}・確認 {int((R.per == "確認").sum())}）')

# ================= R1 条件探し =================
OB = [(1, 1.5), (1.5, 2), (2, 3), (3, 5), (5, 7), (7, 10), (10, 15), (15, 20), (20, 30), (30, 50), (50, 100)]
R['ob'] = pd.cut(R.tan, [a for a, _ in OB] + [100], right=False, labels=[f'{a:g}-{b:g}倍' for a, b in OB]).astype(str)


def qcut3(s, labs):
    try:
        return pd.qcut(s, 3, labels=labs, duplicates='drop').astype(str).replace('nan', 'なし')
    except Exception:  # noqa
        return pd.Series('なし', index=s.index)


F = {
    '場': R.venue, '距離': R.dband, '馬場': R.going, 'クラス': R.cls,
    '頭数': pd.cut(R.field, [0, 8, 10, 99], labels=['〜8頭', '9-10頭', '11頭〜']).astype(str),
    '枠': pd.cut(R.waku, [0, 3, 6, 9], labels=['1-3枠', '4-6枠', '7-8枠']).astype(str),
    '前走着順': pd.cut(R.p_pos, [0, 1, 3, 6, 99], labels=['前走1着', '前走2-3着', '前走4-6着', '前走7着〜']).astype(str).replace('nan', '前走なし'),
    '前走人気との差': pd.cut(R.p_gap, [-99, -3, 2, 99], labels=['前走 人気より3着以上上', '前走 人気どおり', '前走 人気より3着以上下']).astype(str).replace('nan', '前走なし'),
    '間隔': pd.cut(R.days, [0, 14, 35, 90, 9999], labels=['中2週以内', '中3-5週', '1-3か月', '3か月〜']).astype(str).replace('nan', '前走なし'),
    '距離変化': pd.cut(R.ddiff, [-9999, -101, 100, 9999], labels=['距離短縮', '同距離', '距離延長']).astype(str).replace('nan', '前走なし'),
    '乗り替わり': R.jchg.map({1.0: '乗り替わり', 0.0: '同じ騎手'}).fillna('前走なし'),
    '場替わり': R.vchg.map({1.0: '場替わり', 0.0: '同じ場'}).fillna('前走なし'),
    'クラス変化': pd.cut(R.cdiff, [-99, -1, 0, 99], labels=['クラス下げ', '同クラス', 'クラス上げ']).astype(str).replace('nan', '不明'),
    '騎手の腕': qcut3(R.jr, ['騎手 下位', '騎手 中位', '騎手 上位']),
    '調教師の腕': qcut3(R.tr, ['厩舎 下位', '厩舎 中位', '厩舎 上位']),
    '騎手×厩舎': qcut3(R.jtr, ['騎手×厩舎 下位', '騎手×厩舎 中位', '騎手×厩舎 上位']),
    '前走1角': pd.cut(R.p_c1, [0, .34, .67, 1.01], labels=['前走 前', '前走 中', '前走 後ろ']).astype(str).replace('nan', '不明'),
    '前走上がり': pd.cut(R.p_l3r, [0, .34, .67, 1.01], labels=['前走上がり 上位', '前走上がり 中', '前走上がり 下位']).astype(str).replace('nan', '不明'),
    '馬体重': pd.cut(R.hwd, [-99, -6, 5, 99], labels=['体重−6以下', '体重±5', '体重+6以上']).astype(str).replace('nan', '不明'),
    '性': R.sex, '年齢': pd.cut(R.age, [0, 2, 3, 5, 99], labels=['2歳', '3歳', '4-5歳', '6歳〜']).astype(str),
    '同じ場の実績': pd.cut(R.hvn, [-1, 0, 99999], labels=['この場は初', 'この場の経験あり']).astype(str),
    '馬の3着内率': qcut3(R.h3, ['馬 下位', '馬 中位', '馬 上位']),
    '父': qcut3(R.s3, ['父 下位', '父 中位', '父 上位']),
    'かよちん': qcut3(R.kayo, ['かよ 下位', 'かよ 中位', 'かよ 上位']),
    '時刻': pd.cut(R.hour, [0, 13, 16, 24], labels=['〜12時台', '13-15時台', '16時〜']).astype(str),
}
for k, v in F.items():
    R['f_' + k] = v.values
FN = list(F)


def agg(keys):
    x = R.groupby(keys + ['per'], observed=True).agg(n=('w', 'size'), w=('w', 'sum'), wmax=('w', 'max'), hw=('win', 'sum'), pl=('pl', 'sum'),
                                                    plmax=('pl', 'max'), h3=('top3', 'sum'))
    return x


def scan(depth, minA=120):
    out = []
    for combo in itertools.combinations(FN, depth - 1):
        keys = ['ob'] + ['f_' + c for c in combo]
        x = agg(keys).unstack('per')
        x.columns = [f'{a}_{b}' for a, b in x.columns]
        x = x[x.get('n_発見', 0) >= minA]
        if not len(x):
            continue
        for kind, s, mx, hits in (('単勝', 'w', 'wmax', 'hw'), ('複勝', 'pl', 'plmax', 'h3')):
            A = pd.DataFrame({'nA': x['n_発見'], 'hA': x[f'{hits}_発見'], 'rA': x[f'{s}_発見'] / (100 * x['n_発見']),
                              'xA': (x[f'{s}_発見'] - x[f'{mx}_発見']) / (100 * x['n_発見']),
                              'nB': x.get('n_確認'), 'hB': x.get(f'{hits}_確認'), 'rB': x.get(f'{s}_確認') / (100 * x.get('n_確認')),
                              'xB': (x.get(f'{s}_確認') - x.get(f'{mx}_確認')) / (100 * x.get('n_確認'))})
            A['kind'] = kind; A['cond'] = [' × '.join(k) if isinstance(k, tuple) else k for k in A.index]; A['depth'] = depth
            A['keys'] = [tuple(keys)] * len(A); A['vals'] = list(A.index)
            out.append(A.reset_index(drop=True))
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def months(sub, col):
    mo = sub.groupby('month')[col].agg(['sum', 'size'])
    return int((mo['sum'] >= 100 * mo['size']).sum()), len(mo)


def show(row):
    sub = R
    for k, v in zip(row['keys'], row['vals'] if isinstance(row['vals'], tuple) else (row['vals'],)):
        sub = sub[sub[k] == v]
    col = 'w' if row['kind'] == '単勝' else 'pl'
    a, b = sub[sub.per == '発見'], sub[sub.per == '確認']
    oa, ma = months(a, col); ob, mb = months(b, col)
    top = sub.nlargest(3, col)
    rng = np.random.default_rng(1); gr = b.groupby('race')[col].agg(['sum', 'size'])
    bs = [gr['sum'].values[i].sum() / (100 * gr['size'].values[i].sum()) for i in (rng.integers(0, len(gr), len(gr)) for _ in range(500))] if len(gr) > 5 else [np.nan]
    P(f'  ◆ {row["cond"]}・{row["kind"]}')
    P(f'     発見 {len(a)}頭 的中{int((a[col] > 0).sum())} 回収{row["rA"]:.0%}（最高1本除く{row["xA"]:.0%}）{oa}/{ma}月 → '
      f'確認 {len(b)}頭 的中{int((b[col] > 0).sum())} 回収{row["rB"]:.0%}（最高1本除く{row["xB"]:.0%}、95%の幅 {np.nanpercentile(bs, 2.5):.0%}〜{np.nanpercentile(bs, 97.5):.0%}）{ob}/{mb}月')
    P('     大きい払戻 ' + ' / '.join(f'{d} {v_} {int(p)}円' for d, v_, p in zip(top.date, top.venue, top[col])) + f'（払戻合計 {int(sub[col].sum())}円）')
    P('     場の内訳 ' + ' '.join(f'{v_}:{len(g_)}頭{g_[col].sum() / (100 * len(g_)):.0%}' for v_, g_ in sub.groupby('venue') if len(g_) >= 10))


try:
    P('\n==================== R1 オッズ帯 × ファクター（最大3つ） ====================')
    S = pd.concat([scan(d, 120 if d < 4 else 100) for d in (1, 2, 3, 4)], ignore_index=True)
    for kind in ('単勝', '複勝'):
        s = S[(S.kind == kind) & (S.nB >= 60)]
        P(f'\n[R1-1] {kind}：調べた条件 {len(S[S.kind == kind])}通り（発見 120頭以上）、確認も60頭以上 {len(s)}通り')
        P(f'  発見と確認の回収率の相関 {np.corrcoef(s.rA, s.rB)[0, 1]:+.2f}。確認期間で100%超え：全体 {(s.rB >= 1).mean():.1%}')
        for lo, hi in ((0, .8), (.8, .9), (.9, 1), (1, 1.1), (1.1, 1.3), (1.3, 99)):
            x = s[(s.rA >= lo) & (s.rA < hi)]
            if len(x):
                P(f'  発見 {lo:.0%}〜{min(hi, 9.99):.0%}：{len(x):>6}通り → 確認の平均 {x.rB.mean():5.1%}・100%超え {(x.rB >= 1).mean():5.1%}')
        for dpt in (1, 2, 3, 4):
            x = s[s.depth == dpt]; sel = x[(x.rA >= 1.05) & (x.xA >= 1.0) & (x.hA >= (10 if kind == '単勝' else 30))]
            P(f'  条件の数 {dpt - 1}つ（オッズ帯込みで{dpt}）：{len(x)}通り、発見で選んだ {len(sel)}通り → 確認の平均 {sel.rB.mean() if len(sel) else np.nan:.1%}、'
              f'100%超え {int((sel.rB >= 1).sum())}・最高1本除いても {int(((sel.rB >= 1) & (sel.xB >= 1)).sum())}')
        sel = s[(s.rA >= 1.05) & (s.xA >= 1.0) & (s.hA >= (10 if kind == '単勝' else 30)) & (s.rB >= 1.0) & (s.xB >= 1.0)]
        sel = sel.assign(mn=np.minimum(sel.rA, sel.rB) * np.sqrt(np.minimum(sel.nA, sel.nB))).sort_values('mn', ascending=False)
        P(f'\n[R1-2] {kind}：両期間で100%超え（最高1本除いても）{len(sel)}通り。件数と回収の両方が大きい順に')
        for _, r_ in sel.head(15).iterrows():
            P(f'  {r_.cond:<70} 発見 {r_.rA:4.0%}({int(r_.nA)}頭) 確認 {r_.rB:4.0%}({int(r_.nB)}頭 最高除く{r_.xB:4.0%})')
        for _, r_ in sel.head(6).iterrows():
            show(r_)
except Exception:  # noqa
    traceback.print_exc()

# ================= R2 期待値モデル =================
try:
    P('\n==================== R2 全部のファクター＋市場の勝率（LightGBM） ====================')
    import lightgbm as lgb
    X = ['pm', 'tan', 'field', 'dist', 'rno', 'hour', 'waku', 'num', 'kg', 'hw', 'hwd', 'age', 'clv', 'j3', 'j1', 'jn', 't3', 't1', 'tn', 'jt3', 'jtn', 'jv3', 'jv1',
         'jr', 'tr', 'jtr', 's3', 'sn', 'ds3', 'h3', 'hn', 'hv3', 'hvn', 'hd3', 'p_pos', 'p_pop', 'p_tan', 'p_rel', 'p_gap', 'p_c1', 'p_l3r', 'days', 'ddiff',
         'jchg', 'tchg', 'vchg', 'cdiff', 'nruns', 'kayo', 'sbo']
    for c in ('venue', 'going', 'cls', 'sex'):
        R[c + '_c'] = R[c].astype('category'); X.append(c + '_c')
    R['lpm'] = np.log(R.pm.clip(1e-4)); X.append('lpm')
    R['sp'] = np.where(R.date < D1_END, 'tr', np.where(R.date < C_SPLIT, 'va', 'te'))
    PR = dict(objective='binary', learning_rate=0.03, num_leaves=31, min_data_in_leaf=300, feature_fraction=0.7, bagging_fraction=0.8, bagging_freq=1,
              lambda_l2=10.0, verbose=-1, seed=7)
    tr = R[R.sp == 'tr']; cut = tr.date.quantile(.85) if False else sorted(tr.date.unique())[int(len(tr.date.unique()) * .85)]
    a_, b_ = tr[tr.date < cut], tr[tr.date >= cut]
    for tgt, nm in (('win', '勝'), ('top3', '3着内')):
        m0 = lgb.train(PR, lgb.Dataset(a_[['lpm']], a_[tgt]), 2000, valid_sets=[lgb.Dataset(b_[['lpm']], b_[tgt])], callbacks=[lgb.early_stopping(100, verbose=False)])
        m = lgb.train(PR, lgb.Dataset(a_[X], a_[tgt]), 3000, valid_sets=[lgb.Dataset(b_[X], b_[tgt])], callbacks=[lgb.early_stopping(100, verbose=False)])
        R['q_' + tgt] = m.predict(R[X], num_iteration=m.best_iteration)
        R['q0_' + tgt] = m0.predict(R[['lpm']], num_iteration=m0.best_iteration)
        from sklearn.metrics import log_loss, roc_auc_score
        for sp in ('va', 'te'):
            z = R[R.sp == sp]
            P(f'  {nm} {sp}: logloss 市場だけ {log_loss(z[tgt], z["q0_" + tgt]):.4f} → 全部 {log_loss(z[tgt], z["q_" + tgt]):.4f}、AUC {roc_auc_score(z[tgt], z["q0_" + tgt]):.4f} → {roc_auc_score(z[tgt], z["q_" + tgt]):.4f}')
        imp = pd.Series(m.feature_importance('gain'), index=X).sort_values(ascending=False)
        P(f'  {nm} よく使われたファクター：' + '、'.join(f'{k} {v / imp.sum():.0%}' for k, v in imp.head(12).items()))
    s_ = R.groupby('race').q_win.transform('sum'); R['pw'] = R.q_win / s_
    R['ev'] = R.pw * R.tan
    R['r3'] = R.q_top3 / R.q0_top3          # 市場から見込まれる3着内率に対する倍率
    va, te = R[R.sp == 'va'], R[R.sp == 'te']
    P('\n[R2-1] 単勝：EV（モデル勝率×確定オッズ）の下限 × オッズ上限。選ぶのは va（2025-11-17〜2026-05-31）、確かめるのは te（2026-06-01〜）')
    best = []
    for e in (1.0, 1.1, 1.2, 1.3, 1.5, 1.8):
        for o in (5, 10, 20, 50, 999):
            for nm_, z in (('va', va), ('te', te)):
                pass
            a = va[(va.ev >= e) & (va.tan <= o)]; b = te[(te.ev >= e) & (te.tan <= o)]
            if len(a) >= 200:
                best.append((a.w.sum() / (100 * len(a)), e, o, len(a), b.w.sum() / (100 * max(1, len(b))), len(b), int((b.w > 0).sum())))
    for x in sorted(best, reverse=True)[:12]:
        P(f'  EV≥{x[1]}・{x[2]}倍以下：va {x[0]:.0%}（{x[3]}頭）→ te {x[4]:.0%}（{x[5]}頭 的中{x[6]}）')
    P('\n[R2-2] 複勝：市場の見込みに対するモデルの3着内率の倍率で選ぶ')
    best = []
    for e in (1.1, 1.2, 1.3, 1.5, 2.0):
        for o in (3, 5, 10, 20, 999):
            a = va[(va.r3 >= e) & (va.tan <= o)]; b = te[(te.r3 >= e) & (te.tan <= o)]
            if len(a) >= 200:
                best.append((a.pl.sum() / (100 * len(a)), e, o, len(a), b.pl.sum() / (100 * max(1, len(b))), len(b), int((b.pl > 0).sum())))
    for x in sorted(best, reverse=True)[:12]:
        P(f'  倍率≥{x[1]}・{x[2]}倍以下：va {x[0]:.0%}（{x[3]}頭）→ te {x[4]:.0%}（{x[5]}頭 的中{x[6]}）')
    # va で一番良かった基準の月ごと・場ごと
    for kind, col, crit in (('単勝', 'w', 'ev'), ('複勝', 'pl', 'r3')):
        grid = [(e, o) for e in ((1.0, 1.1, 1.2, 1.3, 1.5, 1.8) if crit == 'ev' else (1.1, 1.2, 1.3, 1.5, 2.0)) for o in ((5, 10, 20, 50, 999) if crit == 'ev' else (3, 5, 10, 20, 999))]
        sc = [(va[(va[crit] >= e) & (va.tan <= o)][col].sum() / (100 * len(va[(va[crit] >= e) & (va.tan <= o)])), e, o) for e, o in grid if len(va[(va[crit] >= e) & (va.tan <= o)]) >= 200]
        if not sc:
            continue
        _, e, o = max(sc)
        b = te[(te[crit] >= e) & (te.tan <= o)]
        P(f'\n[R2-3] {kind} va で一番の基準（{crit}≥{e}・{o}倍以下）の te：{len(b)}頭 回収 {b[col].sum() / (100 * max(1, len(b))):.0%}')
        P('  月ごと ' + ' '.join(f'{m_[2:]}:{g_[col].sum() / (100 * len(g_)):.0%}({len(g_)})' for m_, g_ in b.groupby('month')))
        P('  場ごと ' + ' '.join(f'{v_}:{g_[col].sum() / (100 * len(g_)):.0%}({len(g_)})' for v_, g_ in b.groupby('venue') if len(g_) >= 20))
except Exception:  # noqa
    traceback.print_exc()
P('\n終わり')
