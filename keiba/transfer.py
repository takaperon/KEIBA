"""移籍初戦の狙い目の印（TR3、2026-12-11 検証・地方）。
前走と違う地区で初めて走る馬で、(1) その「移籍元→移籍先」の組が過去に人気から見込まれる3着内率より+4pt以上（40頭以上）、
(2) 乗るのが移籍先の地元の上位騎手（その地区で50騎乗以上・3着内40%以上）のとき「移◎」。
前半で選んだ基準を後半（テスト期間）で確かめた結果：279頭 3着内59.1%・見込みより+6.5pt・複回94%（最高1本除く90%）、差が＋の月 11/14。100%は超えない。"""
import collections, re
import numpy as np

ORG = {'30': '北海道', '35': '岩手', '36': '岩手', '42': '南関東', '43': '南関東', '44': '南関東', '45': '南関東', '46': '金沢', '47': '笠松',
       '48': '名古屋', '50': '兵庫', '51': '兵庫', '54': '高知', '55': '佐賀'}
NAME = {'30': '門別', '35': '盛岡', '36': '水沢', '42': '浦和', '43': '船橋', '44': '大井', '45': '川崎', '46': '金沢', '47': '笠松', '48': '名古屋',
        '50': '園田', '51': '姫路', '54': '高知', '55': '佐賀'}
jk = lambda s: re.sub(r'[▲△☆◇★\s]', '', s or '')


def build(hist):
    races = sorted([r for r in hist if r['place'] in ORG], key=lambda r: (r['date'], r['rno']))
    EXP = collections.defaultdict(list)
    for r in races:
        for h in r['runners']:
            if h.get('pos') and h.get('pop'):
                EXP[min(int(h['pop']), 14)].append(int(h['pos'] <= 3))
    EXP = {k: np.mean(v) for k, v in EXP.items()}
    last, pair, JL = {}, collections.defaultdict(list), collections.defaultdict(lambda: [0, 0])
    for r in races:
        o = ORG[r['place']]
        for h in r['runners']:
            if not (h.get('pos') and h.get('horse_id')):
                continue
            L = last.get(h['horse_id'])
            if L and ORG[L] != o and h.get('pop'):
                pair[(ORG[L], o)].append(int(h['pos'] <= 3) - EXP.get(min(int(h['pop']), 14), .1))
            last[h['horse_id']] = r['place']
            j = JL[(o, jk(h.get('jockey')))]; j[0] += 1; j[1] += int(h['pos'] <= 3)
    good = {k: (np.mean(v), len(v)) for k, v in pair.items() if len(v) >= 40 and np.mean(v) >= 0.04}
    return dict(last=last, good=good, JL=JL)


def mark(T, horse_id, place, jockey):
    L = T['last'].get(horse_id)
    if not L or place not in ORG or ORG[L] == ORG[place]:
        return None
    k = (ORG[L], ORG[place])
    if k not in T['good']:
        return None
    n, t = T['JL'].get((ORG[place], jk(jockey)), (0, 0))
    if n < 50 or t / n < 0.40:
        return None
    d, m = T['good'][k]
    return f'移◎ 移籍初戦（前走{NAME.get(L, L)}）：{k[0]}→{k[1]}は過去{m}頭で人気より3着内{d:+.0%}、地元の上位騎手（{jk(jockey)} 3着内{t / n:.0%}）'
