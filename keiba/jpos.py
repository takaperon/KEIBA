"""騎手の「前に行かせる度」（JP、2026-11-30 検証）。経験の浅い馬（0〜2走）に乗ったときの1コーナーの位置を、
人気・馬番・頭数・芝ダ・キャリアから見込まれる位置と比べた差の平均（縮めたもの）。マイナス＝見込みより前に行かせる。
前半と後半の相関：中央 +0.59・地方 +0.48（新馬だけ +0.30・+0.45）で、騎手のクセとして続く。
ただし前に行かせる騎手の馬が、同じ人気の馬より3着内に多く来るわけではない（中央 −0.9pt・地方 −0.2pt）→ 展開を読む材料として表示だけ。"""
import collections, re
import numpy as np
from sklearn.linear_model import LinearRegression

jk = lambda s: re.sub(r'[▲△☆◇★\s]', '', s or '')
K = 15


def build(races):
    """races（日付順・そのレースより前だけ）→ {騎手: (度, 騎乗数)}"""
    nprev = collections.Counter(); rows = []
    for r in sorted(races, key=lambda r: (r['date'], r['rno'])):
        fin = [h for h in r['runners'] if h.get('pos') and h.get('corners') and h.get('pop')]
        n = len(fin)
        if n >= 6:
            for h in fin:
                k = nprev[h.get('horse_id')]
                if k <= 2:
                    rows.append((jk(h.get('jockey')), [(int(h['pop']) - 1) / (n - 1), (h['num'] - 1) / (n - 1), n, 1 if r.get('surface') == '芝' else 0, k, int(k == 0),
                                                       ((int(h['pop']) - 1) / (n - 1)) ** 2], (h['corners'][0] - 1) / (n - 1)))
        for h in r['runners']:
            if h.get('pos') and h.get('horse_id'):
                nprev[h['horse_id']] += 1
    if len(rows) < 1000:
        return {}
    reg = LinearRegression().fit(np.array([x[1] for x in rows]), np.array([x[2] for x in rows]))
    pr = reg.predict(np.array([x[1] for x in rows]))
    d = collections.defaultdict(lambda: [0, 0.0])
    for (j, _, c), p in zip(rows, pr):
        d[j][0] += 1; d[j][1] += c - p
    return {j: (v[1] / (v[0] + K), v[0]) for j, v in d.items()}


def label(v):
    if not v or v[1] < 30:
        return None
    s = v[0]
    if s <= -0.04:
        return f'前に行かせる騎手（経験の浅い馬で見込みより{-s:.0%}前・{v[1]}騎乗）'
    if s >= 0.05:
        return f'控える騎手（経験の浅い馬で見込みより{s:.0%}後ろ・{v[1]}騎乗）'
    return None
