"""馬自身の得意条件の印（AM、2026-11-30 検証）。馬場（良・稍重／重・不良）・距離（同じ芝ダで±200m）・競馬場で、
その条件での3着内率が高く、ほかの条件より明らかに良いとき ◎。✕（苦手）は検証で効かなかったので出さない。
テスト期間（人気から見込まれる3着内率との差）：地方 馬場+2.8pt（11/13か月）・距離+3.2pt（12/13）・競馬場+4.2pt（13/13）、
中央 馬場+2.3pt（9/11）。中央の距離・競馬場は差が無かったので出さない。"""
import collections

RULES = {'nar': {'going': (2, .7, .25), 'dist': (2, .7, .35), 'venue': (2, .7, .35)},
         'jra': {'going': (2, .7, .35)}}
LAB = {'going': '馬場', 'dist': '距離', 'venue': '場'}


def gg(g):
    return None if not g else ('重' if g[0] in '重不' else '良')


def history(races, venue_key):
    """horse_id → [(surface, distance, venue, gg, top3)]（races は日付順・そのレースより前だけを渡す）"""
    H = collections.defaultdict(list)
    for r in sorted(races, key=lambda r: (r['date'], r['rno'])):
        v = venue_key(r)
        for h in r['runners']:
            if h.get('horse_id') and h.get('pos'):
                H[h['horse_id']].append((r.get('surface'), r.get('distance'), v, gg(r.get('going')), int(h['pos'] <= 3)))
    return H


def marks(past, surface, distance, venue, going, mode):
    """[(種類, 理由)]。past は history の1頭分"""
    out = []
    if len(past) < 2:
        return out
    g = gg(going); ds = distance or 0
    cond = {'going': (lambda x: x[3] == g and x[0] == surface, lambda x: x[3] is not None and x[3] != g and x[0] == surface,
                      f"{'重・不良' if g == '重' else '良・稍重'}（{surface or ''}）"),
            'dist': (lambda x: x[0] == surface and abs((x[1] or 0) - ds) <= 200, lambda x: not (x[0] == surface and abs((x[1] or 0) - ds) <= 200),
                     f'{surface or ""}{ds - 200}〜{ds + 200}m'),
            'venue': (lambda x: x[2] == venue, lambda x: x[2] != venue, 'この競馬場')}
    for k, (nmin, rmin, gap) in RULES[mode].items():
        if k == 'going' and not g:
            continue
        f, fo, lab = cond[k]
        a = [x[4] for x in past if f(x)]; b = [x[4] for x in past if fo(x)]
        if len(a) >= nmin and sum(a) / len(a) >= rmin and (not b or sum(a) / len(a) - sum(b) / len(b) >= gap):
            out.append((k, f'{LAB[k]}◎ {lab}で{len(a)}走{sum(a)}回3着内' + (f'（ほかは{len(b)}走{sum(b)}回）' if b else '')))
    return out
