"""ばんえい（帯広）の指数の材料（BN-3）。scripts/banei.py（検証）と scripts/app_data.py（アプリ）で同じものを使う。
frame(races, until) → (df, FE)。走破タイムの基準は until より前だけで作る。材料はすべて「そのレースより前」の走りから。"""
import collections, datetime, re
import numpy as np, pandas as pd
from sklearn.linear_model import LinearRegression


def tsec(s):
    m = re.match(r'(\d+):(\d+(?:\.\d+)?)', s or '')
    return int(m.group(1)) * 60 + float(m.group(2)) if m else None


def dd(a, b):
    return (datetime.date(int(a[:4]), int(a[4:6]), int(a[6:])) - datetime.date(int(b[:4]), int(b[4:6]), int(b[6:]))).days


def frame(races, TRAIN_END, VALID_END='99999999', P=lambda *a: None):
    races = sorted(races, key=lambda r: (r['date'], r['rno']))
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
    P(f'  走破タイムの基準（学習期間 {len(Y)}走）：水分1%あたり（水分1.0%→2.0%で）{reg.coef_[0] + reg.coef_[2] * 3.0:+.2f}秒、（2.0%→3.0%で）{reg.coef_[0] + reg.coef_[2] * 5.0:+.2f}秒、重量10kgあたり {reg.coef_[1] * 10:+.2f}秒')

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
    df['top3'] = ((df.pos >= 1) & (df.pos <= 3)).astype(int); df['win'] = (df.pos == 1).astype(int)
    for c in ('kg', 'hw', 'fig_best', 'fig_mean', 'pp5', 'last_fig', 'kg_hw', 'j_top3', 'gap5', 'pp_moist', 'kg_diff', 'gain_after', 'obs_move', 'c_first5', 'l3z5', 'j_moist', 'j_recent', 'elo'):
        g = df.groupby('race')[c]
        df[c + '_z'] = (df[c] - g.transform('mean')) / g.transform('std').replace(0, np.nan)
    df['kg_x_hwd'] = df.kg_diff * df.hw_diff  # オーナー指定：重量の増減 × 体重の増減
    df['split'] = np.where(df.date < TRAIN_END, 'train', np.where(df.date < VALID_END, 'valid', 'test'))
    df['mkt'] = 1 / df.tan
    FE = ['field', 'moist', 'kg', 'hw', 'hw_diff', 'age', 'sex', 'waku', 'nrun', 'kg_hw', 'kg_diff', 'days', 'moist_diff', 'last_pp', 'last_fig', 'last_gap', 'last_kg_hw',
          'pp5', 'fig_best', 'fig_mean', 'gap5', 'win_r', 'top3_r', 'pp_moist', 'n_moist', 'pp_heavy', 'kg_over_max', 'j_top3', 't_top3', 'kg_x_hwd',
          'j_moist', 'j_recent', 'gain_after', 'obs_move', 'c_first5', 'l3z5', 'field_str', 'str_diff', 'elo', 'elo_n'] + [c for c in df.columns if c.endswith('_z')]
    return df, FE
