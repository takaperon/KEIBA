"""VERIFY1（2026-12-24 オーナー「しましょう」）：keiba-verify の点検。集計値だけを出す。
候補1：水分ボンバーの順位が人気より6以上上・単勝15〜100倍の単勝。候補2：笠松・確定単勝10〜15倍の単勝。
疑い：hunt4/5 は結果ページの並び（着順）のまま順位を付けたので、指数が同点のとき着順の早い馬が上になる（結果の漏れ）。
使い方：python3 scripts/verify1.py nardata extdata oddsdata
"""
import collections, gzip, json, os, random, re, sys, time, urllib.request
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from keiba import ext, nk
P = lambda *a: print(*a, flush=True)
NARD, EXTD, ODD = sys.argv[1:4]
D1 = '20251117'

def lines(d):
    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        with gzip.open(f'{d}/{fn}', 'rt') as f:
            for l in f:
                yield json.loads(l)

K = {(x['date'], x['place'], int(x['rno'])): {int(k): (v.get('avg') if isinstance(v, dict) else v) for k, v in x['idx'].items()} for x in lines(f'{EXTD}/sbo')}
SN = {x['race_id']: x.get('win') or {} for x in lines(f'{ODD}/odds') if x['mark'] == 2}
LIVE = {x['race_id']: {int(k): v for k, v in x['idx'].items()} for x in lines(f'{ODD}/sbo')}
races, nline = {}, 0
for r in lines(f'{NARD}/races'):
    if r['place'] != '65':
        nline += 1; races[r['id']] = r          # 同じIDは後の行を優先
P(f'[V0] レース {len(races)}（重複行 {nline - len(races)}）')

def pay(r, kind):
    D = collections.Counter()
    for p in (r.get('payouts') or {}).get(kind) or []:
        for n in re.findall(r'\d+', str(p.get('combo'))):
            try: D[int(n)] += float(str(p.get('yen')).replace(',', ''))
            except Exception: pass
    return D

rng0 = random.Random(7)
def rank(vals, order):
    return {n: i + 1 for i, n in enumerate(sorted(order, key=lambda n: -vals[n]))}
NR = 20
miss = collections.Counter(); rows = []; tie_r = 0; used = 0; sorted_by_finish = 0
for r in races.values():
    W = pay(r, '単勝')
    rn = [h for h in r['runners'] if h.get('num') and h.get('tan') and h.get('pop')]
    if len(rn) < 6: miss['6頭未満'] += 1; continue
    if not W: miss['払戻なし'] += 1; continue
    used += 1
    pos = [h['pos'] for h in rn if h.get('pos')]
    sorted_by_finish += pos == sorted(pos)
    kv = K.get((r['date'], r['place'], r['rno'])) or {}
    vals = {h['num']: kv[h['num']] for h in rn if kv.get(h['num']) is not None}
    ok = len(vals) >= .8 * len(rn)
    if not ok: miss['水分ボンバー8割未満'] += 1
    rA = rB = rW = None; rR = []
    if ok:
        tie_r += len(set(vals.values())) < len(vals)
        rA = rank(vals, list(vals)); rB = rank(vals, sorted(vals)); 
        for _ in range(NR):
            o = list(vals); rng0.shuffle(o); rR.append(rank(vals, o))
        rW = {n: sum(v >= vals[n] for v in vals.values()) for n in vals}   # 同点は全員下の順位
    s2 = SN.get(r['id']) or {}
    for h in rn:
        n = h['num']; v = s2.get(f'{n:02d}') or s2.get(str(n))
        try: o2, p2 = float(v[0]), int(v[1])
        except Exception: o2 = p2 = np.nan
        q = ok and n in vals
        rows.append(dict(race=r['id'], date=r['date'], month=r['date'][:6], pt=r.get('post_time') or '', venue=r.get('place_name'), num=n, tan=h['tan'], pop=h['pop'],
            w=W[n], v=vals.get(n, np.nan) if ok else np.nan, top3=int(bool(h.get('pos') and h['pos'] <= 3)), o2=o2, p2=p2,
            A=rA[n] if q else np.nan, B=rB[n] if q else np.nan, C=rW[n] if q else np.nan, **{f'R{i}': (rR[i][n] if q else np.nan) for i in range(NR)}))
X = pd.DataFrame(rows).sort_values(['date', 'pt', 'race', 'num']).reset_index(drop=True)
X['per'] = np.where(X.date < D1, '探す', '確認')
P(f'  使えたレース {used}、除いた/欠け {dict(miss)}、期間 {X.date.min()}〜{X.date.max()}')
P(f'[V1] 元データの馬の並びが着順どおり {sorted_by_finish}/{used}R、水分ボンバーに同点のあるレース {tie_r}R')

def roi(g): return g.w.sum() / (100 * len(g)) if len(g) else float('nan')
def boot(g, it=4000):
    d = g.groupby('date').w.agg(['sum', 'size']).values.astype(float); rg = np.random.default_rng(1)
    b = np.array([d[i, 0].sum() / (100 * d[i, 1].sum()) for i in (rg.integers(0, len(d), len(d)) for _ in range(it))])
    return np.percentile(b, 5), np.percentile(b, 95), (b > 1).mean()
def line(g):
    if not len(g): return '該当なし'
    s = np.sort(g.w.values)[::-1]; c = 100 * len(g); lo, hi, pr = boot(g)
    miss_run = best = 0
    for w in g.w: 
        miss_run = 0 if w > 0 else miss_run + 1; best = max(best, miss_run)
    cum = np.concatenate([[0], np.cumsum(g.w.values - 100)]); dd = (np.maximum.accumulate(cum) - cum).max()
    return (f'{g.race.nunique()}R {len(g)}点 的中{int((g.w > 0).sum())} 投資{c} 払戻{int(g.w.sum())} 回収{roi(g):.1%}'
            f' 除1本{(s.sum() - s[:1].sum()) / c:.1%} 除3本{(s.sum() - s[:3].sum()) / c:.1%} 除5本{(s.sum() - s[:5].sum()) / c:.1%}'
            f' 90%区間{lo:.1%}〜{hi:.1%} 連敗{best} 落込{int(dd)}円')
band = (X.tan >= 15) & (X.tan < 100)
P('\n[V2] 候補1：同点の扱いだけを変える（6以上上・確定15〜100倍）')
for c, nm in (('A', '元の計算（着順の並びのまま）'), ('B', '同点は馬番順＝本番と同じ'), ('C', '同点は全員下の順位')):
    for t in (5, 6):
        for per in ('探す', '確認'):
            P(f'  {nm}・{t}以上 {per}：{line(X[band & (X["pop"] - X[c] >= t) & (X.per == per)])}')
for t in (5, 6):
    for per in ('探す', '確認'):
        v = [roi(X[band & (X["pop"] - X[f"R{i}"] >= t) & (X.per == per)]) for i in range(NR)]
        P(f'  同点はくじ引き{NR}回・{t}以上 {per}：平均 {np.mean(v):.1%}（{min(v):.1%}〜{max(v):.1%}）')
M = X[X.v.notna()]
P('  比べ（市場だけ）：同じレースの15〜100倍を全部 ' + ' '.join(f'{p} {roi(M[(M.tan >= 15) & (M.tan < 100) & (M.per == p)]):.1%}' for p in ('探す', '確認'))
  + '、1番人気 ' + ' '.join(f'{p} {roi(M[(M["pop"] == 1) & (M.per == p)]):.1%}' for p in ('探す', '確認')))
G = X[band & (X['pop'] - X.B >= 6)]
def split(G, nm):
    P(f'\n[V3] {nm}の内訳（探す｜確認：点数・的中・回収）')
    for k, by in (('月', G.month), ('場', G.venue), ('オッズ', pd.cut(G.tan, [10, 12, 15, 20, 30, 50, 100], right=False))):
        P(f'  {k}：' + ' / '.join(f'{a} ' + '｜'.join(f'{len(q)}点{int((q.w > 0).sum())}中{roi(q):.0%}' if len(q) else '-' for q in (z[z.per == '探す'], z[z.per == '確認'])) for a, z in G.groupby(by, observed=True)))
    t = G[G.per == '確認'].nlargest(8, 'w')
    P('  確認の高い払戻：' + ' / '.join(f'{a.date} {a.venue}{int(a.race[-2:])}R {int(a.pop)}人気 {int(a.w)}円' for a in t.rename(columns={'pop': 'pop_'}).assign(pop=t['pop']).itertuples() if True) if False else
      '  確認の高い払戻：' + ' / '.join(f"{a['date']} {a['venue']}{int(a['race'][-2:])}R {int(a['pop'])}人気 {int(a['w'])}円" for a in t.to_dict('records')))
split(G, '候補1（同点は馬番順）')
P('\n[V4] 締切2分前のオッズ・人気で選ぶ（2026-11-17〜、払戻は確定）')
L = X[X.o2.notna() & X.p2.notna()]
P(f'  2分前の記録 {L.race.nunique()}R')
for c, nm in (('A', '元'), ('B', '馬番順')):
    P(f'  {nm}：{line(L[(L.o2 >= 15) & (L.o2 < 100) & (L.p2 - L[c] >= 6)])}')
P(f'  比べ：同じレースを確定で選ぶ（馬番順） {line(L[(L.tan >= 15) & (L.tan < 100) & (L["pop"] - L.B >= 6)])}')
J = X[(X.venue == '笠松') & (X.tan >= 10) & (X.tan < 15)]
P('\n[V5] 候補2：笠松・確定10〜15倍')
for p in ('探す', '確認'): P(f'  {p}：{line(J[J.per == p])}')
split(J, '候補2')
LJ = L[L.venue == '笠松']
P(f'  2分前10〜15倍で選ぶ：{line(LJ[(LJ.o2 >= 10) & (LJ.o2 < 15)])}')

P('\n[V6] 水分ボンバーの値がレース後に変わっていないか')
def auc(g):
    a, b = g[g.top3 == 1].v.rank, None
    r = g.v.rank(); n1 = g.top3.sum(); n0 = len(g) - n1
    return (r[g.top3 == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)
for lab, a, b in (('まとめて過去分を取った期間 2026-08〜10', '20260801', '20261101'), ('翌日に取った期間 2026-11-20〜', '20261120', '20991231')):
    g = M[(M.date >= a) & (M.date < b)]; P(f'  {lab}：3着内AUC {auc(g):.3f}（{g.race.nunique()}R）')
UA = 'Mozilla/5.0 (compatible; KEIBA-personal/0.1; +https://github.com/takaperon)'
def get(u):
    time.sleep(3)
    with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=30) as f: return f.read()
def cmp(a, b):
    k = set(a) | set(b); return sum(a.get(n) == b.get(n) for n in k), len(k)
try:
    same = tot = nr = 0
    c = [r for r in races.values() if '20261001' <= r['date'] <= '20261110' and (r['date'], r['place'], r['rno']) in K]
    for r in random.Random(11).sample(c, 12):
        u = {(p, q): z for p, q, z in ext.sbo_day(get(f'https://nar.k-ba.net/{r["date"]}/').decode('utf-8', 'replace'), r['date'])}.get((r['place'], r['rno']))
        if not u: continue
        now = {n: v.get('avg') for n, v in ext.sbo_race(get(u).decode('utf-8', 'replace')).items()}
        a, b = cmp(K[(r['date'], r['place'], r['rno'])], now); same += a; tot += b; nr += 1
    P(f'  10月〜11/10 の保存値と今のページ：{nr}R {same}/{tot}頭 一致')
except Exception as e: P('  再取得は途中で終了', type(e).__name__, str(e)[:80])
try:
    same = tot = nr = 0; days = {}
    for rid, v in list(LIVE.items())[:15]:
        d = rid[:4] + rid[6:10]
        if d not in days: days[d] = {(p, q): z for p, q, z in ext.sbo_day(get(f'https://nar.k-ba.net/{d}/').decode('utf-8', 'replace'), d)}
        u = days[d].get((rid[4:6], int(rid[10:12])))
        if not u: continue
        a, b = cmp(v, {n: q.get('avg') for n, q in ext.sbo_race(get(u).decode('utf-8', 'replace')).items()}); same += a; tot += b; nr += 1
    P(f'  レース前に記録した値と今のページ：{nr}R {same}/{tot}頭 一致（記録 {len(LIVE)}R）')
except Exception as e: P('  レース前後の比較は途中で終了', type(e).__name__, str(e)[:80])

P('\n[V7] 元ページとの照合（確認期間の対象レースから無作為：的中4・外れ4）')
gc = G[G.per == '確認']; hit = sorted(gc[gc.w > 0].race.unique()); mis = sorted(set(gc.race) - set(hit)); rg = random.Random(3)
okn = bad = 0
for rid in rg.sample(hit, 4) + rg.sample(mis, 4):
    try: q = nk.parse_race(nk.decode(get(f'https://db.netkeiba.com/race/{rid}/')), rid)
    except Exception as e: P('  取得できず中止', str(e)[:80]); break
    f = lambda r: ({h['num']: (h['pos'], h['tan'], h['pop']) for h in r['runners']}, dict(pay(r, '単勝')))
    if not q['runners']: P(f'  {rid} 中身なし'); continue
    m = f(q) == f(races[rid]); okn += m; bad += not m
P(f'  着順・オッズ・人気・単勝払戻が全頭一致 {okn}R、不一致 {bad}R')
P('終わり')
