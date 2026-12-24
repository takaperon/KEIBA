"""HUNT（2026-12-24 オーナー「地方競馬の実績確認と回収率100を越える方法(単月でもいい)を見つけ出して。全レースやると無理だと思うので条件設定して」）。

出力は集計値だけ（馬名・騎手名は出さない）。分析専用（アプリ・main には使わない）。
  A 実績：月ごとのベタ買い・人気順の券種別、HORSE/合成1位の券種別
  B 条件探し（モデルなし）：レース条件（場・距離・クラス・頭数・馬場・R・1番人気の強さ）×買い方（人気順）。
    発見期間 2024-11-15〜2025-11-16 で 100%超えた組み合わせだけ選び、確認期間 2025-11-17〜 で一度だけ確かめる
  C 条件探し（指数あり）：HORSE・合成の順位や人気とのずれ × レース条件。指数がモデルの外になる 2025-11-17〜 を
    発見 〜2026-05-31 ／ 確認 2026-06-01〜 に分ける
  D 締切前オッズ（2026-11-17〜）：60分前→2分前の動きと回収率、2分前の人気と確定人気の一致率
人気順・オッズ帯は確定オッズ（締切前には分からない）。D で締切前とのずれを測る。
使い方：python3 scripts/hunt.py nar nardata extdata oddsdata
"""
import gzip, json, os, sys, re, collections, itertools, traceback
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from keiba import nar_features as NF
P = lambda *a: print(*a, flush=True)
NARD, EXTD, ODD = sys.argv[2], sys.argv[3], sys.argv[4]
D1_END, LIVE = '20251117', '20261117'          # B：発見＜D1_END≦確認
C_SPLIT = '20260601'                            # C：D1_END≦発見＜C_SPLIT≦確認

# ---------------- 読み込み ----------------
races = {}
for fn in sorted(os.listdir(f'{NARD}/races')):
    with gzip.open(f'{NARD}/races/{fn}', 'rt') as f:
        for l in f:
            r = json.loads(l)
            if r['place'] != '65':
                races[r['id']] = r
races = sorted(races.values(), key=lambda r: (r['date'], r.get('post_time') or '', r['place'], r['rno']))
P(f'データ {races[0]["date"]}〜{races[-1]["date"]} {len(races)}レース（ばんえい除く）')

KIND = {'単勝': '単勝', '複勝': '複勝', 'ワイド': 'ワイド', '馬連': '馬連', '馬単': '馬単', '3連複': '3連複', '三連複': '3連複', '3連単': '3連単', '三連単': '3連単'}
ORD = {'馬単', '3連単'}


def nums(s):
    return tuple(int(x) for x in re.findall(r'\d+', str(s)))


def paydict(r):
    d = collections.defaultdict(dict)
    for k, v in (r.get('payouts') or {}).items():
        kk = KIND.get(k)
        if not kk:
            continue
        for p in v or []:
            c = nums(p.get('combo'))
            try:
                y = float(str(p.get('yen')).replace(',', ''))
            except Exception:  # noqa
                continue
            if c and y:
                key = c if kk in ORD else tuple(sorted(c))
                d[kk][key] = d[kk].get(key, 0) + y
    return d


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


def dist_band(d):
    if not d:
        return '?'
    return '〜1000' if d <= 1000 else '1001-1300' if d <= 1300 else '1301-1600' if d <= 1600 else '1601-1900' if d <= 1900 else '1901〜'


def fav_band(o):
    if o is None:
        return '?'
    return '1倍台前半(〜1.4)' if o < 1.5 else '1.5-1.9' if o < 2 else '2.0-2.9' if o < 3 else '3倍以上'


def tickets(name, a):
    """a：順位どおりの馬番。(券種, [組]) か None"""
    if len(a) < 6:
        return None
    m = re.fullmatch(r'(単勝|複勝)(\d)', name)
    if m:
        k = int(m.group(2)) - 1
        return m.group(1), [(a[k],)]
    T = {
        'ワイド1-2': ('ワイド', [(a[0], a[1])]), 'ワイド1-3': ('ワイド', [(a[0], a[2])]), 'ワイド2-3': ('ワイド', [(a[1], a[2])]),
        'ワイド1軸-2〜4': ('ワイド', [(a[0], x) for x in a[1:4]]), 'ワイド2軸-3〜5': ('ワイド', [(a[1], x) for x in a[2:5]]),
        'ワイドBOX2〜4': ('ワイド', list(itertools.combinations(a[1:4], 2))),
        '馬連1-2': ('馬連', [(a[0], a[1])]), '馬連1軸-2〜4': ('馬連', [(a[0], x) for x in a[1:4]]), '馬連2-3': ('馬連', [(a[1], a[2])]),
        '馬単1→2': ('馬単', [(a[0], a[1])]), '馬単2→1': ('馬単', [(a[1], a[0])]),
        '3連複1-2-3': ('3連複', [tuple(a[:3])]), '3連複1軸-2〜5': ('3連複', [(a[0],) + c for c in itertools.combinations(a[1:5], 2)]),
        '3連複BOX1〜4': ('3連複', list(itertools.combinations(a[:4], 3))), '3連複2-3軸-4〜7': ('3連複', [(a[1], a[2], x) for x in a[3:7]]),
        '3連単1→2→3': ('3連単', [tuple(a[:3])]), '3連単1→2,3→2,3': ('3連単', [(a[0], a[1], a[2]), (a[0], a[2], a[1])]),
        '3連単1→2〜4→2〜4': ('3連単', [(a[0],) + c for c in itertools.permutations(a[1:4], 2)]),
        '3連単2,3→1→2,3': ('3連単', [(a[1], a[0], a[2]), (a[2], a[0], a[1])]),
    }
    return T.get(name)


BETS = [f'単勝{k}' for k in range(1, 7)] + [f'複勝{k}' for k in range(1, 7)] + [
    'ワイド1-2', 'ワイド1-3', 'ワイド2-3', 'ワイド1軸-2〜4', 'ワイド2軸-3〜5', 'ワイドBOX2〜4', '馬連1-2', '馬連2-3', '馬連1軸-2〜4', '馬単1→2', '馬単2→1',
    '3連複1-2-3', '3連複1軸-2〜5', '3連複BOX1〜4', '3連複2-3軸-4〜7', '3連単1→2→3', '3連単1→2,3→2,3', '3連単1→2〜4→2〜4', '3連単2,3→1→2,3']


def payout(pd_, name, a):
    t = tickets(name, a)
    if not t:
        return None
    kind, cs = t
    if not pd_.get(kind):
        return None
    return len(cs) * 100, sum(pd_[kind].get(c if kind in ORD else tuple(sorted(c)), 0) for c in cs)


OBANDS = [(1, 1.5), (1.5, 2), (2, 3), (3, 5), (5, 7), (7, 10), (10, 15), (15, 20), (20, 30), (30, 50), (50, 100)]
RACE, PAY = {}, {}
rows = []
for r in races:
    rn = [h for h in r['runners'] if h.get('num') and h.get('pop') and h.get('tan')]
    pd_ = paydict(r)
    if len(rn) < 6 or not pd_.get('単勝') or not pd_.get('複勝'):
        continue
    RACE[r['id']] = r; PAY[r['id']] = pd_
    order = [h['num'] for h in sorted(rn, key=lambda h: (h['pop'], h['tan'], h['num']))]
    fav = min(h['tan'] for h in rn)
    fld = len(rn)
    row = dict(race=r['id'], date=r['date'], month=r['date'][:6], venue=r.get('place_name') or r['place'], dist=dist_band(r.get('distance')),
               cls=cls_of(r.get('race_name')), field='〜8頭' if fld <= 8 else '9-10頭' if fld <= 10 else '11頭〜', going=r.get('going') or '?',
               rgrp='1-4R' if r['rno'] <= 4 else '5-8R' if r['rno'] <= 8 else '9R〜', fav=fav_band(fav))
    for b in BETS:
        x = payout(pd_, b, order)
        row['c_' + b], row['p_' + b] = (x if x else (np.nan, np.nan))
    for lo, hi in OBANDS:
        sel = [h['num'] for h in rn if lo <= h['tan'] < hi]
        for kind in ('単勝', '複勝'):
            b = f'{kind} {lo:g}-{hi:g}倍の馬全部'
            row['c_' + b] = 100 * len(sel) if sel else np.nan
            row['p_' + b] = sum(pd_[kind].get((n,), 0) for n in sel) if sel else np.nan
    rows.append(row)
R = pd.DataFrame(rows)
R['per'] = np.where(R.date < D1_END, 'D', 'C')
P(f'払戻のそろったレース {len(R)}（発見 {int((R.per == "D").sum())}・確認 {int((R.per == "C").sum())}）')


def summ(sub, b):
    c, p = sub['c_' + b], sub['p_' + b]
    ok = c.notna()
    c, p = c[ok], p[ok]
    if not len(c):
        return None
    cost, pay = c.sum(), p.sum()
    mx = p.max()
    srt = np.sort(p.values)[::-1]; k = max(1, int(len(srt) * 0.01))
    mo = sub[ok].assign(c=c, p=p).groupby('month')[['c', 'p']].sum()
    return dict(n=len(c), roi=pay / cost, ex1=(pay - mx) / cost, ex1p=(pay - srt[:k].sum()) / cost, hit=(p > 0).mean(),
                over=int((mo.p >= mo.c).sum()), months=len(mo), maxshare=mx / pay if pay else 0)


def boot(sub, b, it=500):
    c, p = sub['c_' + b].values, sub['p_' + b].values
    ok = ~np.isnan(c); c, p = c[ok], p[ok]
    if len(c) < 5:
        return (np.nan, np.nan)
    rng = np.random.default_rng(1); bs = []
    for _ in range(it):
        i = rng.integers(0, len(c), len(c)); bs.append(p[i].sum() / c[i].sum())
    return np.percentile(bs, 2.5), np.percentile(bs, 97.5)


def fmt(s):
    if not s:
        return '該当なし'
    return (f'{s["n"]:>5}R 的中{s["hit"]:5.1%} 回収{s["roi"]:5.0%}（最高1本除く{s["ex1"]:4.0%}・上位1%除く{s["ex1p"]:4.0%}）'
            f' 100%超えた月 {s["over"]}/{s["months"]}')


# ================= A 実績 =================
P('\n==================== A 実績（人気順・確定オッズで買った場合） ====================')
P('[A1] 期間全体と前後半（単勝k・複勝k＝k番人気。「○-○倍の馬全部」＝確定単勝オッズがその帯の馬を全部）')
for b in [c[2:] for c in R.columns if c.startswith('c_')]:
    a = summ(R, b); d = summ(R[R.per == 'D'], b); c = summ(R[R.per == 'C'], b)
    P(f'  {b:<16} 全体 {fmt(a)}｜発見 ' + (f'{d["roi"]:4.0%}' if d else '-') + '｜確認 ' + (f'{c["roi"]:4.0%}' if c else '-'))
P('\n[A2] 月ごと（ベタ買い：全頭の単勝・複勝、人気順の主な券種）')
AH = []
for r in races:
    if r['id'] not in RACE:
        continue
    pd_ = PAY[r['id']]
    for h in r['runners']:
        if h.get('num') and h.get('tan'):
            AH.append((r['date'][:6], pd_['単勝'].get((h['num'],), 0), pd_['複勝'].get((h['num'],), 0)))
AH = pd.DataFrame(AH, columns=['month', 'w', 'p']).groupby('month').agg(n=('w', 'size'), w=('w', 'sum'), p=('p', 'sum'))
MB = ['単勝1', '複勝1', 'ワイド1-2', '馬連1-2', '3連複1-2-3', '3連単1→2→3']
P('  月      全頭単 全頭複 ' + ' '.join(f'{b:>9}' for b in MB))
for m, g in R.groupby('month'):
    cells = []
    for b in MB:
        s = summ(g, b); cells.append(f'{s["roi"]:>9.0%}' if s else f'{"-":>9}')
    a = AH.loc[m]
    P(f'  {m}  {a.w / (100 * a.n):5.0%}  {a.p / (100 * a.n):5.0%} ' + ' '.join(cells))

# ================= B 条件探し（モデルなし） =================
DIMS = ['venue', 'dist', 'cls', 'field', 'going', 'rgrp', 'fav']
JP = dict(venue='場', dist='距離', cls='クラス', field='頭数', going='馬場', rgrp='R', fav='1番人気の単勝')


def scan(T, keyper, a_per, b_per, minA, minB, label):
    """T：レース表。keyper の期間 a_per で選び b_per で確かめる。全セル×全券種の表を返す"""
    out = []
    groups = [((), None)] + [((d,), d) for d in DIMS] + [((d1, d2), None) for d1, d2 in itertools.combinations(DIMS, 2)]
    for dims, _ in groups:
        it = [((), T)] if not dims else T.groupby(list(dims))
        for key, g in it:
            key = key if isinstance(key, tuple) else (key,)
            gA, gB = g[g[keyper] == a_per], g[g[keyper] == b_per]
            if len(gA) < minA:
                continue
            for b in [c[2:] for c in T.columns if c.startswith('c_')]:
                sA = summ(gA, b)
                if not sA or sA['n'] < minA:
                    continue
                sB = summ(gB, b) if len(gB) else None
                out.append(dict(cond=' × '.join(f'{JP[d]}={k}' for d, k in zip(dims, key)) or '全レース', dims=dims, key=key, bet=b,
                                nA=sA['n'], roiA=sA['roi'], ex1A=sA['ex1'], overA=sA['over'], mA=sA['months'],
                                nB=sB['n'] if sB else 0, roiB=sB['roi'] if sB else np.nan, ex1B=sB['ex1'] if sB else np.nan,
                                ex1pB=sB['ex1p'] if sB else np.nan, overB=sB['over'] if sB else 0, mB=sB['months'] if sB else 0,
                                hitB=sB['hit'] if sB else np.nan))
    S = pd.DataFrame(out)
    both = S[S.nB >= minB]
    P(f'\n[{label}-1] 調べた組み合わせ（条件×買い方）{len(S)}通り（発見期間 {minA}R以上）。確認期間も {minB}R以上：{len(both)}通り')
    if len(both) > 10:
        P(f'  発見と確認の回収率の相関 {np.corrcoef(both.roiA, both.roiB)[0, 1]:+.2f}（順位相関 {both.roiA.rank().corr(both.roiB.rank()):+.2f}）')
        P(f'  確認期間で100%超え：全体 {(both.roiB >= 1).mean():.1%}（{int((both.roiB >= 1).sum())}通り）')
        for lo, hi in ((0, .8), (.8, .9), (.9, 1.0), (1.0, 1.1), (1.1, 1.3), (1.3, 99)):
            x = both[(both.roiA >= lo) & (both.roiA < hi)]
            if len(x):
                P(f'  発見 {lo:.0%}〜{min(hi, 9.99):.0%}：{len(x):>5}通り → 確認の平均 {x.roiB.mean():5.1%}・100%超え {(x.roiB >= 1).mean():5.1%}')
    sel = both[(both.roiA >= 1.0) & (both.ex1A >= 1.0) & (both.overA >= both.mA / 2)]
    P(f'\n[{label}-2] 発見期間で選ぶ：回収100%以上・最高1本除いても100%以上・半分以上の月で100%超え → {len(sel)}通り')
    if len(sel):
        P(f'  その確認期間：平均 {sel.roiB.mean():.1%}、100%超え {int((sel.roiB >= 1).sum())}通り、最高1本除いても100%超え {int(((sel.roiB >= 1) & (sel.ex1B >= 1)).sum())}通り')
        for _, x in sel.sort_values('roiB', ascending=False).head(40).iterrows():
            P(f'  {x.cond:<44} {x.bet:<16} 発見 {x.roiA:4.0%}({x.nA:>4}R {x.overA}/{x.mA}月) → 確認 {x.roiB:4.0%}({x.nB:>4}R 最高除く{x.ex1B:4.0%} 上位1%除く{x.ex1pB:4.0%} {x.overB}/{x.mB}月)')
    rev = both[(both.roiB >= 1.0) & (both.ex1B >= 1.0)]
    P(f'\n[{label}-3] 逆向き（確認期間で100%以上・最高1本除いても100%以上）{len(rev)}通り → そのうち発見期間でも100%以上 {int((rev.roiA >= 1).sum())}通り')
    for _, x in rev.sort_values('nB', ascending=False).head(25).iterrows():
        P(f'  {x.cond:<44} {x.bet:<16} 確認 {x.roiB:4.0%}({x.nB:>4}R {x.overB}/{x.mB}月) ／ 発見 {x.roiA:4.0%}({x.nA:>4}R)')
    return S, sel


def detail(T, cond_dims, cond_key, b, label):
    g = T
    for d, k in zip(cond_dims, cond_key):
        g = g[g[d] == k]
    g = g[g['c_' + b].notna()]
    P(f'\n  ◆ {label}：' + (' × '.join(f'{JP[d]}={k}' for d, k in zip(cond_dims, cond_key)) or '全レース') + f'・{b}')
    for per, nm in (('D', '発見'), ('C', '確認')):
        gg = g[g.per == per] if 'per' in g and per in set(g.per) else g.iloc[0:0]
        if len(gg):
            lo, hi = boot(gg, b)
            P(f'    {nm} {fmt(summ(gg, b))} 95%の幅 {lo:.0%}〜{hi:.0%}')
    mo = g.groupby('month').agg(c=('c_' + b, 'sum'), p=('p_' + b, 'sum'), n=('race', 'size'))
    P('    月ごと ' + ' '.join(f'{m[2:]}:{v.p / v.c:.0%}({int(v.n)}R)' for m, v in mo.iterrows()))
    top = g.nlargest(5, 'p_' + b)
    P('    払戻の大きい順 ' + ' / '.join(f'{d} {vn} {int(pp)}円' for d, vn, pp in zip(top.date, top.venue, top['p_' + b])) +
      f'（払戻合計 {int(g["p_" + b].sum())}円）')

try:
    P('\n==================== B 条件探し（モデルなし・人気順の買い方） ====================')
    P(f'発見期間 〜{D1_END} より前 ／ 確認期間 {D1_END}〜。条件は1つか2つの組み合わせ。')
    SB, selB = scan(R, 'per', 'D', 'C', 150, 100, 'B')
    cand = selB[(selB.roiB >= 1.0) & (selB.ex1B >= 1.0)].sort_values('nB', ascending=False).head(8)
    for _, x in cand.iterrows():
        detail(R, x.dims, x.key, x.bet, '両期間で100%超え')
    # 100%に一番近いもの（確認期間で n が大きいもの）
    near = SB[(SB.nB >= 300)].assign(mn=lambda d: np.minimum(d.roiA, d.roiB)).sort_values('mn', ascending=False).head(15)
    P('\n[B-4] 両期間の低い方が高い順（確認300R以上）')
    for _, x in near.iterrows():
        P(f'  {x.cond:<44} {x.bet:<16} 発見 {x.roiA:4.0%}({x.nA}R) 確認 {x.roiB:4.0%}({x.nB}R 最高除く{x.ex1B:4.0%} {x.overB}/{x.mB}月)')
    for _, x in near.head(3).iterrows():
        detail(R, x.dims, x.key, x.bet, '一番近い')
except Exception:  # noqa
    traceback.print_exc()

# ================= D 締切前オッズ =================
try:
    P('\n==================== D 締切前オッズ（2026-11-17〜） ====================')
    SN = {}
    d_ = f'{ODD}/odds'
    for fn in sorted(os.listdir(d_)) if os.path.isdir(d_) else []:
        with gzip.open(f'{d_}/{fn}', 'rt') as f:
            for l in f:
                x = json.loads(l)
                SN[(x['race_id'], x['mark'])] = x.get('win') or {}

    def ov(rid, mk, num):
        w = SN.get((rid, mk)) or {}
        v = w.get(f'{int(num):02d}') or w.get(str(int(num)))
        try:
            o = float(v[0])
        except Exception:  # noqa
            return None, None
        try:
            pp = int(v[1])
        except Exception:  # noqa
            pp = None
        return (o, pp) if o > 0 else (None, None)
    H = []
    for rid, r in RACE.items():
        if r['date'] < LIVE or (rid, 2) not in SN:
            continue
        pd_ = PAY[rid]
        for h in r['runners']:
            if not (h.get('num') and h.get('tan') and h.get('pop')):
                continue
            n = h['num']
            o60, _ = ov(rid, 60, n); o30, _ = ov(rid, 30, n); o10, _ = ov(rid, 10, n); o2, p2 = ov(rid, 2, n)
            H.append(dict(race=rid, date=r['date'], venue=r.get('place_name'), num=n, pop=h['pop'], tan=h['tan'], o60=o60, o30=o30, o10=o10, o2=o2, p2=p2,
                          w=pd_['単勝'].get((n,), 0), pl=pd_['複勝'].get((n,), 0)))
    H = pd.DataFrame(H)
    nr = H.race.nunique() if len(H) else 0
    P(f'2分前の記録があるレース {nr}（{H.date.min() if nr else "-"}〜{H.date.max() if nr else "-"}）、60分前もある馬 {int(H.o60.notna().sum()) if nr else 0}/{len(H)}')
    if nr:
        x = H[H.o2.notna()]
        P(f'  確定÷2分前（中央値）{np.median(x.tan / x.o2):.3f}、確定の方が低い馬 {(x.tan < x.o2).mean():.0%}')
        # 人気の一致
        agree = collections.Counter(); tot = 0
        for rid, g in x.groupby('race'):
            if g.p2.isna().any():
                continue
            a = list(g.sort_values(['pop', 'tan']).num); b2 = list(g.sort_values(['p2', 'o2']).num)
            tot += 1
            agree['1番人気'] += a[0] == b2[0]; agree['1-2番人気の2頭'] += set(a[:2]) == set(b2[:2])
            agree['1-2-3番人気の3頭'] += set(a[:3]) == set(b2[:3]); agree['1→2→3の順'] += a[:3] == b2[:3]
        P('  2分前の人気と確定人気が同じ割合：' + '、'.join(f'{k} {v / tot:.0%}' for k, v in agree.items()) + f'（{tot}R）')
        x = H[H.o2.notna() & H.o60.notna()].copy()
        x['mv'] = x.o2 / x.o60
        mid = sorted(x.date.unique())[len(x.date.unique()) // 2]
        x['half'] = np.where(x.date < mid, '前半', '後半')
        P(f'\n[D1] 60分前→2分前のオッズの動き × 2分前のオッズ帯（単勝・複勝の回収、払戻は確定。前半〜{mid}より前／後半）')
        x['mb'] = pd.cut(x.mv, [0, .6, .75, .9, 1.1, 1.3, 99], labels=['4割以上下落', '25-40%下落', '10-25%下落', '±10%', '10-30%上昇', '30%以上上昇'])
        x['ob'] = pd.cut(x.o2, [0, 3, 6, 15, 40, 99999], labels=['〜3倍', '3-6倍', '6-15倍', '15-40倍', '40倍〜'])
        for (mb, ob), g in x.groupby(['mb', 'ob'], observed=True):
            if len(g) < 30:
                continue
            h1, h2 = g[g.half == '前半'], g[g.half == '後半']
            f = lambda d, c: f'{d[c].sum() / (100 * len(d)):4.0%}' if len(d) else '  - '
            P(f'  {mb:<10} {ob:<7} {len(g):>4}頭 単{f(g, "w")} 複{f(g, "pl")}｜前半 単{f(h1, "w")} 複{f(h1, "pl")}（{len(h1)}）後半 単{f(h2, "w")} 複{f(h2, "pl")}（{len(h2)}）')
        x2 = H[H.o2.notna() & H.o10.notna()].copy(); x2['mv'] = x2.o2 / x2.o10
        P('\n[D2] 10分前→2分前（アプリの色分けと同じ）')
        for lab, m_ in (('30%以上下落', x2.mv <= .7), ('15-30%下落', (x2.mv > .7) & (x2.mv <= .85)), ('±15%', (x2.mv > .85) & (x2.mv < 1.15)), ('15%以上上昇', x2.mv >= 1.15)):
            g = x2[m_]
            if len(g):
                P(f'  {lab:<10} {len(g):>5}頭 3着内（複勝的中）{(g.pl > 0).mean():5.1%} 単{g.w.sum() / (100 * len(g)):4.0%} 複{g.pl.sum() / (100 * len(g)):4.0%}')
except Exception:  # noqa
    traceback.print_exc()

# ================= C 条件探し（指数あり） =================
try:
    P('\n==================== C 指数（HORSE・合成）の実績と条件探し ====================')
    import lightgbm as lgb
    ns = dict(sys=sys, os=os, gzip=gzip, json=json, collections=collections, re=re, __file__=os.path.join(HERE, '_nar_frame.py'))
    sys.argv = [sys.argv[0], 'nar', NARD, EXTD]
    exec(open(os.path.join(HERE, '_nar_frame.py')).read(), ns)
    df, cols = ns['df'], ns['cols']
    PARAMS = dict(objective='binary', learning_rate=0.05, num_leaves=31, min_data_in_leaf=200, feature_fraction=0.8,
                  bagging_fraction=0.8, bagging_freq=1, lambda_l2=5.0, verbose=-1, seed=7)
    tr, va = df[df.split == 'train'], df[df.split == 'valid']
    m = lgb.train(PARAMS, lgb.Dataset(tr[cols], tr.top3), 3000, valid_sets=[lgb.Dataset(va[cols], va.top3)], callbacks=[lgb.early_stopping(100, verbose=False)])
    df['h'] = m.predict(df[cols], num_iteration=m.best_iteration)
    c2 = cols + ['ext_w', 'ext_have']
    m2 = lgb.train(PARAMS, lgb.Dataset(tr[c2], tr.top3), 3000, valid_sets=[lgb.Dataset(va[c2], va.top3)], callbacks=[lgb.early_stopping(100, verbose=False)])
    df['s2'] = np.where(df.ext_have == 1, m2.predict(df[c2], num_iteration=m2.best_iteration), np.nan)
    te = df[df.date >= D1_END]
    P(f'指数は 2025-11-16 までのデータで作成。対象 {te.date.min()}〜{te.date.max()} {te.race.nunique()}R')

    def mbets(a, pop):
        """a：指数順。pop：馬番→人気"""
        out = {}
        for b in ['単勝1', '複勝1', '単勝2', '複勝2', 'ワイド1-2', 'ワイド1-3', 'ワイド1軸-2〜4', 'ワイドBOX2〜4', '馬連1-2', '馬連1軸-2〜4', '馬単1→2',
                  '3連複1-2-3', '3連複1軸-2〜5', '3連複BOX1〜4', '3連単1→2→3', '3連単1→2,3→2,3', '3連単1→2〜4→2〜4']:
            out[b] = tickets(b, a)
        p1 = pop.get(a[0], 99)
        favn = min(pop, key=pop.get)
        tag = '1番人気' if p1 == 1 else '2-3番人気' if p1 <= 3 else '4-6番人気' if p1 <= 6 else '7番人気以下'
        for k in ('1番人気', '2-3番人気', '4-6番人気', '7番人気以下'):
            out[f'単勝1(指数1位が{k})'] = ('単勝', [(a[0],)]) if tag == k else None
            out[f'複勝1(指数1位が{k})'] = ('複勝', [(a[0],)]) if tag == k else None
        out['ワイド 指数1位×1番人気(別の馬)'] = ('ワイド', [(a[0], favn)]) if a[0] != favn else None
        out['ワイド 指数1位-2位(どちらも1番人気でない)'] = ('ワイド', [(a[0], a[1])]) if favn not in a[:2] else None
        # 指数上位3頭のうち一番人気のない馬
        lp = max(a[:3], key=lambda n: pop.get(n, 99))
        out['複勝 指数上位3頭で一番人気のない馬'] = ('複勝', [(lp,)])
        out['単勝 指数上位3頭で一番人気のない馬'] = ('単勝', [(lp,)])
        return out

    rowsC = {'HORSE': [], '合成': []}
    RT = R.set_index('race')
    for rid, g in te.groupby('race'):
        if rid not in PAY or rid not in RT.index:
            continue
        pop = dict(zip(g.num.astype(int), g['pop'].fillna(99).astype(int)))
        base = RT.loc[rid, ['date', 'month', 'venue', 'dist', 'cls', 'field', 'going', 'rgrp', 'fav']].to_dict()
        for sc, nm in (('h', 'HORSE'), ('s2', '合成')):
            if g[sc].isna().any():
                continue
            a = list(g.sort_values(sc, ascending=False).num.astype(int))
            if len(a) < 6:
                continue
            row = dict(base, race=rid)
            for b, t in mbets(a, pop).items():
                if not t or not PAY[rid].get(t[0]):
                    row['c_' + b], row['p_' + b] = np.nan, np.nan; continue
                kind, cs = t
                row['c_' + b] = len(cs) * 100
                row['p_' + b] = sum(PAY[rid][kind].get(c if kind in ORD else tuple(sorted(c)), 0) for c in cs)
            rowsC[nm].append(row)
    for nm in ('HORSE', '合成'):
        T = pd.DataFrame(rowsC[nm])
        if not len(T):
            continue
        T['perC'] = np.where(T.date < C_SPLIT, 'D', 'C'); T['per'] = T.perC
        P(f'\n[C0] {nm} の順に買った実績（2025-11-17〜 {len(T)}R、アプリ公開後 {LIVE}〜 は別に）')
        bl = [c[2:] for c in T.columns if c.startswith('c_')]
        for b in bl:
            s = summ(T, b); s2 = summ(T[T.date >= LIVE], b)
            if s:
                P(f'  {b:<30} {fmt(s)}｜公開後 ' + (f'{s2["roi"]:4.0%}({s2["n"]}R)' if s2 else '-'))
        P(f'  月ごと（{nm}1位の単勝・複勝、1-2位ワイド、1-2-3位3連複）')
        for mth, g in T.groupby('month'):
            P(f'    {mth} ' + ' '.join(f'{b}:{summ(g, b)["roi"]:4.0%}' for b in ('単勝1', '複勝1', 'ワイド1-2', '3連複1-2-3') if summ(g, b)))
        P(f'\n---- {nm}：条件探し（発見 2025-11-17〜{C_SPLIT}より前 ／ 確認 {C_SPLIT}〜） ----')
        SC, selC = scan(T, 'per', 'D', 'C', 80, 60, f'C-{nm}')
        for _, x in selC[(selC.roiB >= 1.0) & (selC.ex1B >= 1.0)].sort_values('nB', ascending=False).head(5).iterrows():
            detail(T, x.dims, x.key, x.bet, f'{nm} 両期間で100%超え')
except Exception:  # noqa
    traceback.print_exc()
P('\n終わり')
