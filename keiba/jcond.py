"""騎手の競馬場別の印（JC、2026-12-05 検証・中央だけ）。その騎手のその競馬場（場＋芝ダ）での成績（今日より前）が、
80騎乗以上・同じ人気から見込まれる3着内率より+3%以上（縮めた値）・複勝回収率100%以上 のとき ◎。
テスト2026年：印 1292騎乗 3着内 見込み+2.8pt（同じ騎手の印なしの騎乗は+0.3pt）、複回94%（ただし上位1%の払戻を除くと70%で、印なしの71%と同じ）。
→ 当たりやすさの補助。回収率が上がる根拠はない。距離別・地方は効きが弱く出さない。"""
import collections, re
import numpy as np

jk = lambda s: re.sub(r'[▲△☆◇★\s]', '', s or '')
NMIN, DMIN, FMIN = 80, 0.03, 100


def build(races, ven):
    EXP = collections.defaultdict(list)
    for r in races:
        for h in r['runners']:
            if h.get('pos') and h.get('pop'):
                EXP[min(int(h['pop']), 14)].append(int(h['pos'] <= 3))
    EXP = {k: np.mean(v) for k, v in EXP.items()}
    S = collections.defaultdict(lambda: [0, 0.0, 0.0])
    for r in races:
        fk = {}
        for p in (r.get('payouts') or {}).get('複勝') or []:
            try:
                fk[int(p['combo'])] = float(p['yen'])
            except Exception:  # noqa
                pass
        v = ven(r)
        for h in r['runners']:
            if h.get('pos') and h.get('pop'):
                t3 = int(h['pos'] <= 3); s = S[(jk(h.get('jockey')), v)]
                s[0] += 1; s[1] += t3 - EXP.get(min(int(h['pop']), 14), .1); s[2] += fk.get(h['num'], 0) if t3 else 0
    return S


def mark(S, jockey, venue):
    n, se, sf = S.get((jk(jockey), venue), (0, 0, 0))
    if n >= NMIN and se / (n + 20) >= DMIN and sf / n >= FMIN:
        return f'騎◎ {jk(jockey)}は{venue}で{n}騎乗、同じ人気の馬より3着内が{se / n:+.0%}・複回{sf / n:.0f}%'
    return None
