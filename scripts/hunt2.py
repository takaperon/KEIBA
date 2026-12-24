"""HUNT2：HUNT で両期間とも100%を超えた「笠松・確定単勝10〜15倍の馬の単勝」の深掘り（偏りの要因、締切前オッズで買えるか）。
集計値だけ出す（馬名・騎手名は出さない）。使い方：python3 scripts/hunt2.py nardata oddsdata
"""
import gzip, json, os, sys, re, collections
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from keiba import nar_features as NF
P = lambda *a: print(*a, flush=True)
NARD, ODD = sys.argv[1], sys.argv[2]
D1_END, LIVE = '20251117', '20261117'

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


rows = []
for r in races:
    pay = r.get('payouts') or {}
    W = {}
    for p in pay.get('単勝') or []:
        for n in re.findall(r'\d+', str(p.get('combo'))):
            W[int(n)] = W.get(int(n), 0) + (yen(p.get('yen')) or 0)
    PL = {}
    for p in pay.get('複勝') or []:
        for n in re.findall(r'\d+', str(p.get('combo'))):
            PL[int(n)] = PL.get(int(n), 0) + (yen(p.get('yen')) or 0)
    rn = [h for h in r['runners'] if h.get('num') and h.get('tan') and h.get('pop')]
    if len(rn) < 5 or not W:
        continue
    fav = min(h['tan'] for h in rn)
    for h in rn:
        sa = h.get('sexage') or ''
        rows.append(dict(race=r['id'], date=r['date'], month=r['date'][:6], venue=r.get('place_name'), dist=r.get('distance'), cls=cls_of(r.get('race_name')),
                         field=len(rn), going=r.get('going'), rno=r['rno'], num=h['num'], waku=h.get('waku'), pop=h['pop'], tan=h['tan'], pos=h.get('pos'),
                         w=W.get(h['num'], 0.0), pl=PL.get(h['num'], 0.0), jockey=h.get('jockey'), trainer=h.get('trainer'), sex=sa[:1], age=sa[1:],
                         hwd=h.get('hw_diff'), kg=h.get('kg'), fav=fav))
H = pd.DataFrame(rows)
H['per'] = np.where(H.date < D1_END, '発見', '確認')
P(f'出走 {len(H)}頭 {H.race.nunique()}R {H.date.min()}〜{H.date.max()}')

# ---- データの確かめ：1着馬の単勝払戻と確定オッズ ----
wn = H[H.w > 0].copy(); wn['ratio'] = wn.w / (wn.tan * 100)
P('\n[K0] 1着馬の 単勝払戻÷(確定オッズ×100)：場ごとの中央値・5%以上ずれた割合（データの読み違いがないか）')
for v, g in wn.groupby('venue'):
    P(f'  {v:<4} {len(g):>5}頭 中央値 {g.ratio.median():.3f} ずれ>5% {(abs(g.ratio - 1) > .05).mean():.1%}')


def roi(g, col='w'):
    return g[col].sum() / (100 * len(g)) if len(g) else np.nan


def line(g, nm):
    if not len(g):
        return f'  {nm:<22} 該当なし'
    a, b = g[g.per == '発見'], g[g.per == '確認']
    f = lambda d: f'{roi(d):4.0%}({len(d)}頭 的中{int((d.w > 0).sum())})' if len(d) else '   -'
    return f'  {nm:<22} 単 {roi(g):4.0%} 複 {roi(g, "pl"):4.0%}（{len(g)}頭）｜発見 {f(a)}｜確認 {f(b)}'


# ---- 場×細かいオッズ帯 ----
BANDS = [(3, 5), (5, 7), (7, 10), (10, 12), (12, 15), (15, 20), (20, 30), (30, 50)]
P('\n[K1] 場 × 確定単勝オッズ帯の単勝回収（発見／確認）。笠松だけが飛び抜けているか')
P('  場     ' + ''.join(f'{f"{a}-{b}倍":>16}' for a, b in BANDS))
for v, g in H.groupby('venue'):
    cells = []
    for a, b in BANDS:
        x = g[(g.tan >= a) & (g.tan < b)]
        cells.append(f'{roi(x[x.per == "発見"]):>6.0%}/{roi(x[x.per == "確認"]):<4.0%}({len(x):>4})')
    P(f'  {v:<5} ' + ''.join(f'{c:>16}' for c in cells))

K = H[(H.venue == '笠松')]
KB = K[(K.tan >= 10) & (K.tan < 15)].copy()
P(f'\n[K2] 笠松 確定単勝10〜15倍：{len(KB)}頭・{KB.race.nunique()}R、的中 {int((KB.w > 0).sum())}（{(KB.w > 0).mean():.1%}）')
P(line(KB, '全体'))
P('  細かい帯：' + ' / '.join(f'{a}-{b}倍 {roi(KB[(KB.tan >= a) & (KB.tan < b)]):.0%}({len(KB[(KB.tan >= a) & (KB.tan < b)])})' for a, b in ((10, 11), (11, 12), (12, 13), (13, 14), (14, 15))))
P('  まわりの帯（笠松）：' + ' / '.join(f'{a}-{b}倍 単{roi(K[(K.tan >= a) & (K.tan < b)]):.0%} 複{roi(K[(K.tan >= a) & (K.tan < b)], "pl"):.0%}({len(K[(K.tan >= a) & (K.tan < b)])})' for a, b in ((6, 8), (8, 10), (10, 15), (15, 18), (18, 22), (22, 30))))
# 他の場の同じ帯（比べ）
O = H[(H.venue != '笠松') & (H.tan >= 10) & (H.tan < 15)]
P(line(O, '笠松以外の10〜15倍'))

P('\n[K3] 分けて見る（偏りの要因）')
KB['dist_'] = KB.dist.astype(str) + 'm'
KB['field_'] = pd.cut(KB.field, [0, 8, 10, 12, 99], labels=['〜8頭', '9-10頭', '11-12頭', '13頭〜']).astype(str)
KB['rg'] = pd.cut(KB.rno, [0, 4, 8, 99], labels=['1-4R', '5-8R', '9R〜']).astype(str)
KB['popg'] = KB['pop'].clip(upper=8).astype(int).astype(str) + '番人気'
KB['favg'] = pd.cut(KB.fav, [0, 1.5, 2, 3, 99], labels=['1番人気〜1.4', '1.5-1.9', '2.0-2.9', '3倍〜']).astype(str)
KB['hwg'] = pd.cut(KB.hwd.astype(float), [-99, -6, 5, 99], labels=['体重−6以下', '±5', '体重+6以上']).astype(str)
KB['wakug'] = KB.waku.astype(str) + '枠'
# 騎手：発見期間の笠松での騎乗数上位5人とそれ以外（名前は出さない）
top = K[K.per == '発見'].groupby('jockey').size().nlargest(5).index
KB['jg'] = np.where(KB.jockey.isin(top), '騎乗数上位5人', 'それ以外')
# 騎手の腕：発見期間の笠松で勝率上位（50騎乗以上）
kj = K[K.per == '発見'].groupby('jockey').agg(n=('w', 'size'), win=('w', lambda s: (s > 0).mean()))
good = kj[kj.n >= 50].win.nlargest(5).index
KB['jw'] = np.where(KB.jockey.isin(good), '勝率上位5人', 'それ以外')
for col, nm in (('dist_', '距離'), ('cls', 'クラス'), ('field_', '頭数'), ('going', '馬場'), ('rg', 'R'), ('popg', '人気'), ('favg', '1番人気の単勝'),
                ('wakug', '枠'), ('sex', '性'), ('hwg', '馬体重の増減'), ('jg', '騎手（騎乗数）'), ('jw', '騎手（勝率）')):
    P(f'  ◇ {nm}')
    for k, g in KB.groupby(col):
        if len(g) >= 20:
            P(line(g, str(k)))
P('\n[K4] 月ごと（笠松 確定10〜15倍の単勝を100円ずつ）')
for m, g in KB.groupby('month'):
    P(f'  {m} {g.race.nunique():>3}R {len(g):>3}頭 的中{int((g.w > 0).sum()):>2} 回収 {roi(g):5.0%} 収支 {int(g.w.sum() - 100 * len(g)):+6d}円')
mo = KB.groupby('month').apply(lambda g: roi(g), include_groups=False)
P(f'  100%を超えた月 {int((mo >= 1).sum())}/{len(mo)}、全体の収支 {int(KB.w.sum() - 100 * len(KB)):+d}円（{len(KB)}頭）')
# 1年ごとのブートストラップ
rng = np.random.default_rng(1)
for nm, g in (('全期間', KB), ('発見', KB[KB.per == '発見']), ('確認', KB[KB.per == '確認'])):
    gr = g.groupby('race').agg(w=('w', 'sum'), n=('w', 'size'))
    bs = []
    for _ in range(2000):
        i = rng.integers(0, len(gr), len(gr)); bs.append(gr.w.values[i].sum() / (100 * gr.n.values[i].sum()))
    P(f'  {nm}：回収 {roi(g):.1%}、95%の幅 {np.percentile(bs, 2.5):.0%}〜{np.percentile(bs, 97.5):.0%}、100%を下回る確率（ブートストラップ）{(np.array(bs) < 1).mean():.0%}')

# ---- 締切前オッズ ----
P('\n[K5] 締切前（2分前）のオッズで買えるか（2026-11-17〜の記録）')
SN = {}
d_ = f'{ODD}/odds'
for fn in sorted(os.listdir(d_)) if os.path.isdir(d_) else []:
    with gzip.open(f'{d_}/{fn}', 'rt') as f:
        for l in f:
            x = json.loads(l)
            SN[(x['race_id'], x['mark'])] = x.get('win') or {}


def o_at(rid, mk, num):
    v = (SN.get((rid, mk)) or {}).get(f'{int(num):02d}') or (SN.get((rid, mk)) or {}).get(str(int(num)))
    try:
        o = float(v[0]); return o if o > 0 else np.nan
    except Exception:  # noqa
        return np.nan


L = H[H.date >= LIVE].copy()
for mk in (60, 10, 5, 2):
    L[f'o{mk}'] = [o_at(a, mk, b) for a, b in zip(L.race, L.num)]
L = L[L.o2.notna()]
P(f'  記録のある出走 {len(L)}頭・{L.race.nunique()}R（笠松 {L[L.venue == "笠松"].race.nunique()}R）')
x = L[(L.tan >= 10) & (L.tan < 15)]
P(f'  確定10〜15倍の馬の2分前オッズ：中央値 {x.o2.median():.1f}、25〜75% {x.o2.quantile(.25):.1f}〜{x.o2.quantile(.75):.1f}、2分前も10〜15倍 {((x.o2 >= 10) & (x.o2 < 15)).mean():.0%}')
for a, b in ((10, 15), (11, 17), (12, 18)):
    y = L[(L.o2 >= a) & (L.o2 < b)]
    P(f'  2分前 {a}〜{b}倍の馬：確定でも10〜15倍 {((y.tan >= 10) & (y.tan < 15)).mean():.0%}、確定の中央値 {y.tan.median():.1f}（{len(y)}頭）')
for a, b in ((10, 15), (11, 17), (12, 18)):
    for v in ('笠松', None):
        y = L[(L.o2 >= a) & (L.o2 < b) & ((L.venue == v) if v else (L.venue != '笠松'))]
        P(f'  2分前 {a}〜{b}倍で買う（{v or "笠松以外"}）：{len(y)}頭 的中 {int((y.w > 0).sum())} 単 {roi(y):.0%} 複 {roi(y, "pl"):.0%}')
y = L[(L.venue == '笠松') & (L.tan >= 10) & (L.tan < 15)]
P(f'  比べ：同じ期間の笠松 確定10〜15倍 {len(y)}頭 単 {roi(y):.0%}')
P('\n終わり')
