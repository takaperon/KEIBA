"""JC（2026-12-05 オーナー「中央の騎手の競馬場・距離別の複回収率って検証できる？出来るなら良い騎手に印」）。

騎手ごとに、競馬場（場＋芝ダ）・距離帯（芝ダ＋〜1400／〜1800／〜2400／2500〜）での成績を、そのレースより前だけで数える。
成績の物差し：同じ人気から見込まれる3着内率との差（差）と、複勝回収率（複回）。
印の基準は検証期間（2025-09〜12）で選び、テスト期間（2026年）で確かめる。騎手全体の腕だけで説明できるか（条件別が上乗せか）も見る。
出力は集計値だけ。使い方：python3 scripts/jockey_cond.py jra ／ python3 scripts/jockey_cond.py nar nardata
"""
import gzip, json, os, sys, re, collections
import numpy as np
P = print
MODE = sys.argv[1]
if MODE == 'jra':
    import importlib.util
    sp_ = importlib.util.spec_from_file_location('jm', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'jra_model.py'))
    JM = importlib.util.module_from_spec(sp_); sp_.loader.exec_module(JM)
    races = JM.load(); TRAIN_END, VALID_END = JM.TRAIN_END, JM.VALID_END
    ven = lambda r: (r.get('place_name') or r['place_code']) + (r.get('surface') or '')
else:
    rs = {}
    for fn in sorted(os.listdir(f'{sys.argv[2]}/races')):
        with gzip.open(f'{sys.argv[2]}/races/{fn}', 'rt') as f:
            for l in f:
                r = json.loads(l)
                if r['place'] != '65':
                    rs[r['id']] = r
    races = list(rs.values()); TRAIN_END, VALID_END = '20250816', '20251117'
    ven = lambda r: r.get('place_name') or r['place']
races.sort(key=lambda r: (r['date'], r['rno']))
jk = lambda s: re.sub(r'[▲△☆◇★\s]', '', s or '')


def band(r):
    d = r.get('distance') or 0
    return (r.get('surface') or '') + ('〜1400' if d <= 1400 else '〜1800' if d <= 1800 else '〜2400' if d <= 2400 else '2500〜')


EXP = collections.defaultdict(list)
for r in races:
    if r['date'] < TRAIN_END:
        for h in r['runners']:
            if h.get('pos') and h.get('pop'):
                EXP[min(int(h['pop']), 14)].append(int(h['pos'] <= 3))
EXP = {k: np.mean(v) for k, v in EXP.items()}
ST = {'all': collections.defaultdict(lambda: [0, 0.0, 0.0]), 'ven': collections.defaultdict(lambda: [0, 0.0, 0.0]), 'dist': collections.defaultdict(lambda: [0, 0.0, 0.0])}
rows = []
by = collections.defaultdict(list)
for r in races:
    by[r['date']].append(r)
for day in sorted(by):
    for r in by[day]:
        fin = [h for h in r['runners'] if h.get('pos') and h.get('pop')]
        if len(fin) < 5:
            continue
        fk = {}
        for p in (r.get('payouts') or {}).get('複勝') or []:
            try:
                fk[int(p['combo'])] = float(p['yen'])
            except Exception:  # noqa
                pass
        for h in fin:
            j = jk(h.get('jockey')); t3 = int(h['pos'] <= 3)
            o = dict(date=r['date'], j=j, t3=t3, e=t3 - EXP.get(min(int(h['pop']), 14), .1), fk=fk.get(h['num'], 0) if t3 else 0, pop=int(h['pop']))
            for k, key in (('all', j), ('ven', (j, ven(r))), ('dist', (j, band(r)))):
                n, se, sf = ST[k][key]; o[k] = (n, se, sf)
            o['venue'] = ven(r); o['band'] = band(r)
            rows.append(o)
    for r in by[day]:
        fk = {}
        for p in (r.get('payouts') or {}).get('複勝') or []:
            try:
                fk[int(p['combo'])] = float(p['yen'])
            except Exception:  # noqa
                pass
        for h in r['runners']:
            if not (h.get('pos') and h.get('pop')):
                continue
            j = jk(h.get('jockey')); t3 = int(h['pos'] <= 3); e = t3 - EXP.get(min(int(h['pop']), 14), .1); f = fk.get(h['num'], 0) if t3 else 0
            for k, key in (('all', j), ('ven', (j, ven(r))), ('dist', (j, band(r)))):
                ST[k][key][0] += 1; ST[k][key][1] += e; ST[k][key][2] += f
va = [x for x in rows if TRAIN_END <= x['date'] < VALID_END]; te = [x for x in rows if x['date'] >= VALID_END]
P(f'{MODE}：騎乗 {len(rows)}（検証 {len(va)}・テスト {len(te)}）')


def ev(xs):
    if not xs:
        return None
    return dict(n=len(xs), d=np.mean([x['e'] for x in xs]), fk=np.mean([x['fk'] for x in xs]), pop=np.mean([x['pop'] for x in xs]))


def mark(x, k, nmin, dmin, fmin, rel):
    n, se, sf = x[k]
    if n < nmin:
        return False
    d = se / (n + 20)
    if rel:  # 騎手全体の腕を引いた分（条件別の上乗せ）
        na, sa, _ = x['all']; d -= sa / (na + 20)
    return d >= dmin and sf / n >= fmin


P('\n[JC-0] 騎手全体の腕（前の成績の差が大きい騎手ほど、その後も同じ人気より来るか）テスト期間')
for lo, hi, lab in ((-1, -0.03, '下手'), (-0.03, 0.03, '普通'), (0.03, 1, '上手')):
    xs = [x for x in te if x['all'][0] >= 100 and lo <= x['all'][1] / (x['all'][0] + 20) < hi]
    s = ev(xs)
    P(f'  {lab}（全体の差 {lo:+.2f}〜{hi:+.2f}）{s["n"]}騎乗 差{s["d"]:+.1%} 複回{s["fk"]:.0f}%')
CH = {}
for k, lab in (('ven', '競馬場'), ('dist', '距離')):
    for rel in (False, True):
        best = None
        for nmin in (20, 40, 80):
            for dmin in (0.03, 0.05, 0.08):
                for fmin in (0, 80, 100):
                    s = ev([x for x in va if mark(x, k, nmin, dmin, fmin, rel)])
                    if s and s['n'] >= 300 and (best is None or s['fk'] > best[0]):
                        best = (s['fk'], nmin, dmin, fmin, s)
        if not best:
            continue
        _, nmin, dmin, fmin, s = best; CH[(k, rel)] = (nmin, dmin, fmin)
        t = ev([x for x in te if mark(x, k, nmin, dmin, fmin, rel)])
        mo = collections.defaultdict(list)
        for x in te:
            if mark(x, k, nmin, dmin, fmin, rel):
                mo[x['date'][:6]].append(x['fk'])
        P(f'\n[JC-1] {lab}別{"（騎手全体の腕を引いた上乗せ分）" if rel else ""}：検証で選んだ基準 {nmin}騎乗以上・差{dmin:+.0%}以上・複回{fmin}%以上')
        P(f'  検証 {s["n"]}騎乗 差{s["d"]:+.1%} 複回{s["fk"]:.0f}%  →  テスト {t["n"] if t else 0}騎乗 ' + (f'差{t["d"]:+.1%} 複回{t["fk"]:.0f}% 平均人気{t["pop"]:.1f} 100%超えた月 {sum(np.mean(v) >= 100 for v in mo.values())}/{len(mo)}' if t else ''))
        z = ev([x for x in te if not mark(x, k, nmin, dmin, fmin, rel)])
        P(f'  （比べ）印なし テスト {z["n"]}騎乗 差{z["d"]:+.1%} 複回{z["fk"]:.0f}%')
# 両方の条件で印
for rel in (False, True):
    if ('ven', rel) in CH and ('dist', rel) in CH:
        t = ev([x for x in te if mark(x, 'ven', *CH[('ven', rel)], rel) and mark(x, 'dist', *CH[('dist', rel)], rel)])
        if t:
            P(f'\n[JC-2] 競馬場・距離とも印{"（上乗せ分）" if rel else ""}：テスト {t["n"]}騎乗 差{t["d"]:+.1%} 複回{t["fk"]:.0f}% 平均人気{t["pop"]:.1f}')
json.dump({f'{k}|{int(rel)}': v for (k, rel), v in CH.items()}, open(f'jc_rule_{MODE}.json', 'w'))

# ---- JC-3 跳ねの確認：競馬場別の印（全体の腕を含む）----
if ('ven', False) in CH:
    xs = [x for x in te if mark(x, 'ven', *CH[('ven', False)], False)]
    f = sorted([x['fk'] for x in xs], reverse=True)
    P(f'\n[JC-3] 競馬場別の印 テスト {len(xs)}騎乗：複回 {np.mean(f):.0f}%、最高1本除く {(sum(f) - f[0]) / len(f):.0f}%、上位1%除く {(sum(f) - sum(f[:max(1, len(f) // 100)])) / len(f):.0f}%、最高 {f[0]:.0f}円')
    mo = collections.defaultdict(list)
    for x in xs:
        mo[x['date'][:6]].append(x['fk'])
    P('  月ごと：' + '  '.join(f'{k} {np.mean(v):.0f}%({len(v)})' for k, v in sorted(mo.items())))
    jc = collections.defaultdict(list)
    for x in xs:
        jc[(x['j'], x['venue'])].append(x)
    top = sorted(jc.items(), key=lambda kv: -len(kv[1]))[:15]
    P('  多い組（騎手・競馬場：騎乗数 差 複回）：' + '  '.join(f'{j}・{v} {len(g)} {np.mean([x["e"] for x in g]):+.0%} {np.mean([x["fk"] for x in g]):.0f}%' for (j, v), g in top))
    P(f'  印のついた組の数 {len(jc)}、騎手の数 {len({j for j, _ in jc})}')
    # 同じ騎手の印なしの騎乗（騎手の腕だけの分）
    js = {j for j, _ in jc}
    ys = [x for x in te if x['j'] in js and not mark(x, 'ven', *CH[('ven', False)], False)]
    s = ev(ys)
    P(f'  （比べ）同じ騎手の印なしの騎乗 {s["n"]} 差{s["d"]:+.1%} 複回{s["fk"]:.0f}%')
