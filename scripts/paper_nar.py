"""仮想購入（2026-12-24 オーナー「両方始める」）の突き合わせ。お金は使わない。
collect_nar_odds が締切2分前に決めた買い目（oddsdata/paper/）を、確定の単勝払戻（nardata）と突き合わせる。
規則：水分ボンバーの順位が2分前の人気より6以上上・2分前の単勝15〜100倍・1頭100円の単勝（検証：前半80%→後半96%。以前の112%は指数の同点を着順の並びのまま数えた過大な値、2027-01-01 訂正）。
出力は件数・金額の集計だけ（馬名は出さない）。使い方：python3 scripts/paper_nar.py oddsdata nardata out.json
"""
import gzip, json, os, re, sys, collections, datetime
PLACES = {'30': '門別', '35': '盛岡', '36': '水沢', '42': '浦和', '43': '船橋', '44': '大井', '45': '川崎', '46': '金沢', '47': '笠松', '48': '名古屋',
          '50': '園田', '51': '姫路', '54': '高知', '55': '佐賀'}


def summarize(O, NARD, exclude_day=None):
    """これまでの仮想購入の集計。exclude_day の日は数えない（アプリは今日の分を画面側で数える）"""
    dec = []
    for fn in sorted(os.listdir(f'{O}/paper')) if os.path.isdir(f'{O}/paper') else []:
        with gzip.open(f'{O}/paper/{fn}', 'rt') as f:
            for l in f:
                x = json.loads(l)
                if exclude_day and x['race_id'][:4] + x['race_id'][6:10] == exclude_day:
                    continue
                dec.append(x)
    need = {d['race_id'] for d in dec}
    res = {}
    for fn in sorted(os.listdir(f'{NARD}/races')) if os.path.isdir(f'{NARD}/races') else []:
        if fn[:6] < '202612':
            continue
        with gzip.open(f'{NARD}/races/{fn}', 'rt') as f:
            for l in f:
                r = json.loads(l)
                if r['id'] in need:
                    W, PL = collections.Counter(), collections.Counter()
                    for kind, D in (('単勝', W), ('複勝', PL)):
                        for p in (r.get('payouts') or {}).get(kind) or []:
                            for n in re.findall(r'\d+', str(p.get('combo'))):
                                try:
                                    D[int(n)] += float(str(p.get('yen')).replace(',', ''))
                                except Exception:  # noqa
                                    pass
                    ran = {h['num'] for h in r['runners'] if h.get('num') and h.get('pos')}
                    if W:
                        res[r['id']] = (W, PL, ran)
    PLACES = {'30': '門別', '35': '盛岡', '36': '水沢', '42': '浦和', '43': '船橋', '44': '大井', '45': '川崎', '46': '金沢', '47': '笠松', '48': '名古屋',
              '50': '園田', '51': '姫路', '54': '高知', '55': '佐賀'}
    tot = collections.Counter(); by_m = collections.defaultdict(collections.Counter); by_v = collections.defaultdict(collections.Counter)
    whys = collections.Counter(); days = set()
    for d in dec:
        days.add(d['race_id'][:4] + d['race_id'][6:10])
        whys[d['why'].split(' ')[0]] += 1
        tot['races'] += 1
        for p in d['picks']:
            k = (d['race_id'], p['num'])
            if d['race_id'] not in res:
                tot['pending'] += 1; continue
            W, PL, ran = res[d['race_id']]
            if p['num'] not in ran and W.get(p['num'], 0) == 0:
                tot['void'] += 1; continue   # 取消・除外は返還扱いで数えない
            m = d['race_id'][:4] + d['race_id'][6:8]; v = PLACES.get(d['race_id'][4:6], d['race_id'][4:6])
            for c in (tot, by_m[m], by_v[v]):
                c['bets'] += 1; c['stake'] += 100; c['ret'] += W.get(p['num'], 0); c['hits'] += W.get(p['num'], 0) > 0
                c['place_ret'] += PL.get(p['num'], 0)
    roi = lambda c: round(c['ret'] / c['stake'], 3) if c['stake'] else None
    out = {'rule': '水分ボンバーの順位が2分前の人気より6以上上・2分前の単勝15〜100倍・単勝100円',
           'updated': datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime('%Y-%m-%d %H:%M'),
           'days': sorted(days), 'races_checked': tot['races'], 'race_reasons': dict(whys),
           'bets': tot['bets'], 'hits': tot['hits'], 'stake': tot['stake'], 'return': tot['ret'], 'roi': roi(tot),
           'profit': tot['ret'] - tot['stake'], 'pending': tot['pending'], 'void': tot['void'],
           'place_roi_same_horses': round(tot['place_ret'] / tot['stake'], 3) if tot['stake'] else None,
           'by_month': {k: {'bets': v['bets'], 'hits': v['hits'], 'roi': roi(v)} for k, v in sorted(by_m.items())},
           'by_venue': {k: {'bets': v['bets'], 'hits': v['hits'], 'roi': roi(v)} for k, v in sorted(by_v.items())}}
    # 馬連・ワイドのオッズ記録の件数
    pc = collections.Counter()
    for fn in sorted(os.listdir(f'{O}/pair')) if os.path.isdir(f'{O}/pair') else []:
        with gzip.open(f'{O}/pair/{fn}', 'rt') as f:
            for l in f:
                x = json.loads(l); pc[fn[:8]] += 1
                pc['wide_pairs'] += len(x.get('wide') or {}); pc['umaren_pairs'] += len(x.get('umaren') or {})
    out['pair_odds'] = {'races_by_day': {k: v for k, v in pc.items() if k.isdigit()}, 'wide_pairs': pc['wide_pairs'], 'umaren_pairs': pc['umaren_pairs']}
    return out


def decisions(O, day):
    """その日に2分前で決めた買い目：{race_id: {'why':…, 'picks':[…]}}"""
    out = {}
    fn = f'{O}/paper/{day}.jsonl.gz'
    if os.path.exists(fn):
        with gzip.open(fn, 'rt') as f:
            for l in f:
                x = json.loads(l)
                out[x['race_id']] = x
    return out


if __name__ == '__main__':
    o = summarize(sys.argv[1], sys.argv[2])
    json.dump(o, open(sys.argv[3], 'w'), ensure_ascii=False, indent=1)
    print(json.dumps(o, ensure_ascii=False))
