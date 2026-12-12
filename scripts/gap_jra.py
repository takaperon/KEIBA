"""GP：市場が知っていて HORSE指数が拾えていない要素を探す（中央、2026-12-12 オーナー「拾いきれてないファクターがある」「進めましょう」）。

候補の要素は、すべてそのレースより前の結果だけから作る（JRA公式の結果データ）。
  乗り替わり（騎手の格の上げ下げ）／休み明け・連闘／前走の不利の目安（上がり上位なのに大敗・人気で大敗・4角から着順への落ち方）／
  2走前好走→前走凡走／厩舎の最近の勢い（直近30日）と騎手×厩舎の組み合わせ／距離・場の初めて
見るもの（テスト期間 2026-01-01〜2026-11-20。検証期間 2025-09〜12 でも同じ向きか）：
  ・その要素がある馬の3着内率 − 人気から見込める3着内率（市場との差）、− HORSE の見込み（HORSEとの差）、複回
  ・HORSE に足すと当たり具合（AUC）が上がるか、市場オッズに足すと上がるか（＝市場も見落としている）
出力は集計値だけ。
"""
import json, os, re, sys, collections, datetime
import numpy as np, pandas as pd, lightgbm as lgb
from sklearn.metrics import roc_auc_score, log_loss
import importlib.util
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sp_ = importlib.util.spec_from_file_location('jm', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'jra_model.py'))
JM = importlib.util.module_from_spec(sp_); sp_.loader.exec_module(JM)
from keiba import nar_features as NF
P = print
LIVE = '20261121'
races = [r for r in JM.load() if r.get('src') != 'netkeiba']
TRAIN_END, VALID_END = JM.TRAIN_END, JM.VALID_END
df, _vt, _wj, cols = JM.frame(races, TRAIN_END)
df = df[df.field >= 5].copy()
df['split'] = np.where(df.date < TRAIN_END, 'train', np.where(df.date < VALID_END, 'valid', np.where(df.date < LIVE, 'test', 'live')))
tr, va = df[df.split == 'train'], df[df.split == 'valid']
m = lgb.train(JM.PARAMS, lgb.Dataset(tr[cols], tr.top3), 3000, valid_sets=[lgb.Dataset(va[cols], va.top3)], callbacks=[lgb.early_stopping(100, verbose=False)])
df['h'] = m.predict(df[cols], num_iteration=m.best_iteration)

# ---- 候補の要素（それより前の結果だけ）----
jk = lambda s: re.sub(r'[▲△☆◇★\s　]', '', s or '') or None
J = collections.defaultdict(lambda: [0, 0])        # 騎手：騎乗, 3着内
T = collections.defaultdict(collections.deque)      # 厩舎：(日付, 3着内) 直近
TA = collections.defaultdict(lambda: [0, 0])       # 厩舎：通算
JT = collections.defaultdict(lambda: [0, 0])       # 騎手×厩舎
H = collections.defaultdict(list)                  # 馬：過去走
BASE = [0, 0]
dd = lambda x: datetime.date(int(x[:4]), int(x[4:6]), int(x[6:]))
F = {}
for r in races:
    n = len([h for h in r['runners'] if h.get('pos') or h.get('pos_text')])
    win_t = min([NF.tsec(h.get('time')) for h in r['runners'] if h.get('pos') and NF.tsec(h.get('time'))] or [None]) if r['runners'] else None
    l3 = sorted([h['last3f'] for h in r['runners'] if h.get('last3f') and h.get('pos')])
    br = BASE[1] / BASE[0] if BASE[0] else 0.3
    rate = lambda s, k=30: (s[1] + k * br) / (s[0] + k)
    for h in r['runners']:
        hid, j, t = h.get('horse_id'), jk(h.get('jockey')), NF.trainer_key(h.get('trainer'))
        f = {}
        f['jk_rate'] = rate(J[j])
        P_ = H[hid]
        if P_:
            L = P_[-1]
            f['days'] = (dd(r['date']) - dd(L['date'])).days
            f['jk_change'] = int(L['jk'] != j)
            f['jk_up'] = rate(J[j]) - rate(J[L['jk']]) if L['jk'] != j else 0.0
            f['prev_pos_pct'] = L['pos'] / L['n'] if L['pos'] else 1.0
            f['prev_pop_gap'] = ((L['pos'] or L['n']) - L['pop']) / L['n'] if L['pop'] else None  # +＝人気より負けた
            f['prev_l3_rank'] = L['l3r']
            f['prev_l3_top_lose'] = int(L['l3r'] is not None and L['l3r'] <= 3 and (L['pos'] or 99) >= 6)
            f['prev_fade'] = (L['pos'] or L['n']) / L['n'] - L['c4'] / L['n'] if L['c4'] else None  # +＝4角より着順が落ちた
            f['prev_beaten'] = L['beaten']
            f['prev_same_place'] = int(L['place'] == r['place'])
            f['dist_first'] = int(all(abs(x['dist'] - (r.get('distance') or 0)) > 100 for x in P_))
            f['place_first'] = int(all(x['place'] != r['place'] for x in P_))
            if len(P_) >= 2:
                L2 = P_[-2]
                f['rebound'] = int((L2['pos'] or 99) <= 3 and (L['pos'] or 99) >= 6)
            f['jk_same_as_best'] = int(any(x['jk'] == j and (x['pos'] or 99) <= 3 for x in P_))
        else:
            f['days'] = None; f['jk_change'] = None
        dq = T[t]
        while dq and (dd(r['date']) - dd(dq[0][0])).days > 30:
            dq.popleft()
        f['tr_30'] = (sum(x[1] for x in dq) + 10 * br) / (len(dq) + 10)
        f['tr_30_gap'] = f['tr_30'] - rate(TA[t])
        f['jt_rate'] = rate(JT[(j, t)], 20)
        f['jt_n'] = JT[(j, t)][0]
        F[(r['id'], h.get('num'))] = f
    # 結果を足す（このレースの後）
    for h in r['runners']:
        if not (h.get('pos') or h.get('pos_text')) or h.get('pos_text') == '取':
            continue
        t3 = int(bool(h.get('pos')) and h['pos'] <= 3)
        j, t = jk(h.get('jockey')), NF.trainer_key(h.get('trainer'))
        for s in (J[j], TA[t], JT[(j, t)]):
            s[0] += 1; s[1] += t3
        T[t].append((r['date'], t3)); BASE[0] += 1; BASE[1] += t3
        tt = NF.tsec(h.get('time'))
        c = h.get('corners') or []
        H[h.get('horse_id')].append({'date': r['date'], 'jk': j, 'pos': h.get('pos'), 'n': max(n, 1), 'pop': h.get('pop'),
                                      'c4': c[-1] if c else None, 'l3r': (l3.index(h['last3f']) + 1) if h.get('last3f') in l3 else None,
                                      'beaten': (tt - win_t) if (tt and win_t) else None, 'place': r['place'], 'dist': r.get('distance') or 0})
NEW = ['jk_rate', 'days', 'jk_change', 'jk_up', 'prev_pos_pct', 'prev_pop_gap', 'prev_l3_rank', 'prev_l3_top_lose', 'prev_fade', 'prev_beaten',
       'prev_same_place', 'dist_first', 'place_first', 'rebound', 'jk_same_as_best', 'tr_30', 'tr_30_gap', 'jt_rate', 'jt_n']
for c in NEW:
    df['g_' + c] = pd.to_numeric(pd.Series([F.get((a, b), {}).get(c) for a, b in zip(df.race, df.num)], index=df.index), errors='coerce')
G = ['g_' + c for c in NEW]

# ---- 払戻・人気から見込める3着内率 ----
RACE = {r['id']: r for r in races}


def fuku(rid):
    d = {}
    for p in (RACE[rid].get('payouts') or {}).get('複勝') or []:
        c = tuple(int(x) for x in re.findall(r'\d+', str(p.get('combo'))))
        if len(c) == 1 and p.get('yen'):
            d[c[0]] = float(p['yen'])
    return d


df = df[df.tan.notna() & df.pos.notna()].copy()
FK = {rid: fuku(rid) for rid in df.race.unique()}
df['fk'] = [FK[a].get(int(b), 0) if t else 0 for a, b, t in zip(df.race, df.num, df.top3)]
df['pr'] = df.groupby('race').tan.rank(method='first').clip(upper=14)
EXP = df[df.split == 'train'].groupby('pr').top3.mean()
df['exp'] = df.pr.map(EXP)
df['mkt'] = 1 / df.tan; df['mkt'] = df.mkt / df.groupby('race').mkt.transform('sum')
df['lmkt'] = np.log(df.mkt)

te, vv = df[df.split == 'test'], df[df.split == 'valid']
P(f'テスト期間 {te.race.nunique()}R・検証期間 {vv.race.nunique()}R')


def line(lab, x, xv):
    if len(x) < 150:
        return
    P(f'  {lab:<30}{len(x):>6}頭 3着内 {x.top3.mean():5.1%}  市場との差 {x.top3.mean() - x.exp.mean():+5.1%}  HORSEとの差 {x.top3.mean() - x.h.mean():+5.1%}  '
      f'複回 {x.fk.sum() / (100 * len(x)):4.0%}  ｜検証期間 {len(xv):>5}頭 市場との差 {xv.top3.mean() - xv.exp.mean():+5.1%} HORSEとの差 {xv.top3.mean() - xv.h.mean():+5.1%}')


P('\n[GP-1] 要素ごと（テスト期間｜検証期間）。市場との差＞0 なら人気より来る、HORSEとの差＞0 なら HORSE が低く見すぎ')
CONDS = [
    ('乗り替わりなし', lambda d: d.g_jk_change == 0),
    ('乗り替わり・騎手の格が上がる(+5pt超)', lambda d: (d.g_jk_change == 1) & (d.g_jk_up > 0.05)),
    ('乗り替わり・ほぼ同格', lambda d: (d.g_jk_change == 1) & (d.g_jk_up.abs() <= 0.05)),
    ('乗り替わり・騎手の格が下がる(-5pt超)', lambda d: (d.g_jk_change == 1) & (d.g_jk_up < -0.05)),
    ('前に3着内に乗せた騎手が戻る', lambda d: (d.g_jk_change == 1) & (d.g_jk_same_as_best == 1)),
    ('連闘（7日以内）', lambda d: d.g_days <= 7),
    ('中1〜2週', lambda d: d.g_days.between(8, 21)),
    ('中3〜8週', lambda d: d.g_days.between(22, 63)),
    ('休み明け 9〜25週', lambda d: d.g_days.between(64, 180)),
    ('半年以上の休み明け', lambda d: d.g_days > 180),
    ('前走 上がり3位内なのに6着以下', lambda d: d.g_prev_l3_top_lose == 1),
    ('前走 4角から大きく着順を落とした', lambda d: d.g_prev_fade > 0.3),
    ('前走 人気より大きく負けた', lambda d: d.g_prev_pop_gap > 0.4),
    ('前走 人気より大きく好走', lambda d: d.g_prev_pop_gap < -0.3),
    ('前走 勝ち馬から1秒以上', lambda d: d.g_prev_beaten >= 1.0),
    ('前走 勝ち馬から0.3秒以内（負け）', lambda d: (d.g_prev_beaten <= 0.3) & (d.g_prev_pos_pct > 1 / 18)),
    ('2走前3着内→前走6着以下', lambda d: d.g_rebound == 1),
    ('距離が初めて（±100m）', lambda d: d.g_dist_first == 1),
    ('その場が初めて', lambda d: d.g_place_first == 1),
    ('厩舎の直近30日が好調(+5pt)', lambda d: d.g_tr_30_gap > 0.05),
    ('厩舎の直近30日が不調(-5pt)', lambda d: d.g_tr_30_gap < -0.05),
    ('騎手×厩舎のよく組む組(30回以上)で3着内35%超', lambda d: (d.g_jt_n >= 30) & (d.g_jt_rate > 0.35)),
    ('騎手の3着内率 上位(35%超)', lambda d: d.g_jk_rate > 0.35),
    ('騎手の3着内率 下位(15%未満)', lambda d: d.g_jk_rate < 0.15),
]
for lab, f in CONDS:
    line(lab, te[f(te).fillna(False)], vv[f(vv).fillna(False)])

# ---- 足したら当たり具合が上がるか ----
P('\n[GP-2] 足したときの当たり具合（3着以内、テスト期間 AUC / logloss）')
trd = df[df.split == 'train']


def fit(cs):
    mm = lgb.train(JM.PARAMS, lgb.Dataset(trd[cs], trd.top3), 3000, valid_sets=[lgb.Dataset(vv[cs], vv.top3)], callbacks=[lgb.early_stopping(100, verbose=False)])
    p = mm.predict(te[cs], num_iteration=mm.best_iteration)
    return mm, p


res = {}
for nm, cs in (('HORSE（今）', cols), ('HORSE＋候補の要素', cols + G), ('市場だけ', ['lmkt', 'field']), ('市場＋候補の要素', ['lmkt', 'field'] + G),
               ('市場＋HORSE', ['lmkt'] + cols), ('市場＋HORSE＋候補の要素', ['lmkt'] + cols + G)):
    mm, p = fit(cs); res[nm] = (mm, p, cs)
    P(f'  {nm:<22} AUC {roc_auc_score(te.top3, p):.4f}  logloss {log_loss(te.top3, np.clip(p, 1e-6, 1 - 1e-6)):.4f}')
for nm in ('HORSE＋候補の要素', '市場＋候補の要素'):
    mm, p, cs = res[nm]
    imp = dict(zip(cs, mm.feature_importance('gain'))); tot = sum(imp.values())
    P(f'  {nm} の重み（候補の要素）：' + '  '.join(f'{k[2:]} {v / tot:.1%}' for k, v in sorted(((k, v) for k, v in imp.items() if k in G), key=lambda x: -x[1])[:10]))
# 月ごとに市場＋候補が市場だけより良いか
te = te.copy(); te['p0'] = res['市場だけ'][1]; te['p1'] = res['市場＋候補の要素'][1]; te['p2'] = res['市場＋HORSE'][1]; te['p3'] = res['市場＋HORSE＋候補の要素'][1]
te['mo'] = te.date.str[:6]
w1 = sum(log_loss(g.top3, g.p1, labels=[0, 1]) < log_loss(g.top3, g.p0, labels=[0, 1]) for _, g in te.groupby('mo'))
w3 = sum(log_loss(g.top3, g.p3, labels=[0, 1]) < log_loss(g.top3, g.p2, labels=[0, 1]) for _, g in te.groupby('mo'))
P(f'  月ごと：市場＋候補 が 市場だけ より良い月 {w1}/{te.mo.nunique()}、市場＋HORSE＋候補 が 市場＋HORSE より良い月 {w3}/{te.mo.nunique()}')
# 回収：市場＋HORSE＋候補 の見込みが市場の見込みより大きく高い馬
P('\n[GP-3] 市場の見込みより高く見た馬の複勝（テスト期間、参考：確定オッズを使うので締切前の判断そのものではない）')
for col, nm in (('p2', '市場＋HORSE'), ('p3', '市場＋HORSE＋候補')):
    r_ = te[col] / te.p0
    for th in (1.1, 1.2, 1.3):
        x = te[r_ >= th]
        if len(x) >= 200:
            P(f'  {nm} が市場だけの{th:.1f}倍以上：{len(x)}頭 3着内 {x.top3.mean():.1%}（市場の見込み {x.p0.mean():.1%}） 複回 {x.fk.sum() / (100 * len(x)):.0%}')

# 騎手×厩舎の組（GP-1 で両期間とも市場より来た）の回収と、月ごとの安定
P('\n[GP-4] 騎手×厩舎のよく組む組（30回以上・3着内35%超）の月ごと（テスト期間）：3着内 − 市場の見込み、複回')
x = te[(te.g_jt_n >= 30) & (te.g_jt_rate > 0.35)].copy(); x['mo'] = x.date.str[:6]
pos = 0
for mo, g in x.groupby('mo'):
    d_ = g.top3.mean() - g.exp.mean(); pos += d_ > 0
    P(f'  {mo} {len(g):>4}頭 {d_:+5.1%} 複回 {g.fk.sum() / (100 * len(g)):.0%}')
P(f'  市場より来た月 {pos}/{x.mo.nunique()}。最高払戻を除いた複回 {(x.fk.sum() - x.fk.max()) / (100 * (len(x) - 1)):.0%}')
for lo, hi, lab in ((1, 3, '1〜3番人気'), (4, 6, '4〜6番人気'), (7, 99, '7番人気以下')):
    g = x[x.pr.between(lo, hi)]
    if len(g) >= 50:
        P(f'  {lab} {len(g)}頭 3着内 {g.top3.mean():.1%}（市場 {g.exp.mean():.1%}） 複回 {g.fk.sum() / (100 * len(g)):.0%}')
