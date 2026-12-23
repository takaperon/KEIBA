"""血統の狙い目印（PM、2026-11-20 検証：テスト期間で同じHORSE見込みの馬より3着内率が0.5〜2.9ポイント高い。回収率は100%未満）。
父・母父それぞれ、条件（芝ダ×距離帯／芝ダ×馬場[良稍・重不良]／競馬場）ごとの3着内率を同じ条件の全馬平均に向けて縮め（k=50）、
n≥60 かつ 平均×1.3 以上なら得意条件（2026-11-20 PM-1b：検証期間で選び直し。旧 n≥30・×1.2 は印が半分以上の馬に付いた）。今回の条件で父・母父とも得意＝◎(2)、片方＝○(1)。"""
import collections

BANDN = {1: '〜1000', 2: '1100〜1300', 3: '1400〜1600', 4: '1700〜1900', 5: '2000〜'}
ASP = {'dist': '距離', 'going': '馬場', 'venue': '競馬場'}


def band(d):
    return 0 if not d else (1 if d <= 1000 else 2 if d <= 1300 else 3 if d <= 1600 else 4 if d <= 1900 else 5)


def conds(place, surface, distance, going):
    s = surface or '?'
    g = '重' if (going or '') in ('重', '不', '不良') else '良'
    return {'dist': f'{s}{band(distance)}', 'going': f'{s}{g}', 'venue': place}


def label(a, v, place_name=None):
    if a == 'dist':
        return f"{'ダ' if v[0] == 'ダ' else v[0]}{BANDN.get(int(v[1:]), '')}"
    if a == 'going':
        return f"{v[0]}・{'重/不良' if v[1] == '重' else '良/稍重'}"
    return place_name or v


def build(races, ped, until, k=50, nmin=60, ratio=1.3):
    cnt = collections.defaultdict(lambda: [0, 0]); base = collections.defaultdict(lambda: [0, 0])
    for r in races:
        if r['date'] >= until:
            continue
        c = conds(r['place'], r.get('surface'), r.get('distance'), r.get('going'))
        for h in r['runners']:
            if not h.get('pos') and not h.get('pos_text'):
                continue
            t3 = 1 if h.get('pos') and h['pos'] <= 3 else 0
            for a, v in c.items():
                b = base[(a, v)]; b[0] += 1; b[1] += t3
            p = ped.get(h.get('horse_id') or '')
            if not p:
                continue
            for who, nm in (('父', p[0]), ('母父', p[2])):
                if nm:
                    for a, v in c.items():
                        x = cnt[(who, nm, a, v)]; x[0] += 1; x[1] += t3
    good = {}
    for (who, nm, a, v), (n, t) in cnt.items():
        bn, bt = base[(a, v)]
        br = bt / bn if bn else 0
        if n >= nmin and (t + k * br) / (n + k) >= br * ratio:
            good[(who, nm, a, v)] = (n, t / n, br)
    return good


def mark(good, place, surface, distance, going, sire, damsire, place_name=None):
    c = conds(place, surface, distance, going)
    why, s_ok, m_ok = [], False, False
    for who, nm in (('父', sire), ('母父', damsire)):
        for a, v in c.items():
            g = good.get((who, nm, a, v))
            if g:
                why.append(f'{who} {nm}：{label(a, v, place_name)} 3着内{g[1]:.0%}（全馬平均{g[2]:.0%}・{g[0]}走）')
                s_ok |= who == '父'; m_ok |= who == '母父'
    return (2 if s_ok and m_ok else 1 if (s_ok or m_ok) else 0), why


# ---- 父の馬場別 複勝率（2026-12-23 オーナー「その日の馬場の父の複勝率も出して」）。数字を見せるだけで、指数や印には使わない ----
GO4 = {'良': '良', '稍': '稍重', '稍重': '稍重', '重': '重', '不': '不良', '不良': '不良'}


def sire_going(races, ped, until):
    """(芝ダ, 馬場4区分) ごとに、父 → [走, 3着内]。全馬平均は父名 None に入れる。until より前のレースだけ。取消・除外は数えない"""
    c = collections.defaultdict(lambda: [0, 0])
    for r in races:
        g = GO4.get(r.get('going') or '')
        if r['date'] >= until or not g or not r.get('surface'):
            continue
        for h in r['runners']:
            t = h.get('pos_text') or ''
            if not h.get('pos') and (not t or any(x in t for x in '取除')):
                continue
            t3 = 1 if h.get('pos') and h['pos'] <= 3 else 0
            p = ped.get(h.get('horse_id') or '')
            for nm in {None, (p[0] if p else None) or None}:
                x = c[(r['surface'], g, nm)]; x[0] += 1; x[1] += t3
    return dict(c)


def sire_going_put(SG, rr):
    """レース rr に sg_g（馬場）・sg_b（全馬平均%）、各馬に sg=[複勝率%, 走数] を付ける。付いた頭数を返す"""
    s, g = rr.get('surface'), GO4.get(rr.get('going') or '')
    b = SG.get((s, g, None))
    if not g or not b:
        return 0
    rr['sg_g'] = f"{s}・{g}"; rr['sg_b'] = round(100 * b[1] / b[0], 1); n = 0
    for h in rr['runners']:
        if h.get('sire'):
            x = SG.get((s, g, h['sire'])) or [0, 0]
            h['sg'] = [round(100 * x[1] / x[0], 1) if x[0] else None, x[0]]; n += x[0] > 0
    return n
