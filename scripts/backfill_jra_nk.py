"""中央の結果を db.netkeiba から補う（2026-12-12：JRA公式が Actions を 403 で拒否。jradata は 11/15 まで）。

JRA公式の結果（jradata/races）と同じ形に直して {data}/races/nk_YYYYMM.jsonl に貯める（netkeiba 由来なのでキャッシュだけに置き、公開ブランチには入れない）。
調教師・騎手の名前は jradata の表記（『和田 勇介』）に合わせる（指数の厩舎成績・騎手の印が同じ人を指すように）。
間隔3秒、日ごとの一覧1回＋レースごと1回。使い方：python3 scripts/backfill_jra_nk.py --data jranku --start 20261116
"""
import argparse, datetime, json, os, re, sys, time, unicodedata, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bs4 import BeautifulSoup
from keiba import nk, nk_jra, jra
UA = 'Mozilla/5.0 (compatible; KEIBA-personal/0.1; +https://github.com/takaperon)'
GR = {'GIII': 'GⅢ', 'GII': 'GⅡ', 'GI': 'GⅠ', 'JpnIII': 'JpnⅢ', 'JpnII': 'JpnⅡ', 'JpnI': 'JpnⅠ'}
_last = [0.0]


def get(u, sleep):
    w = sleep - (time.time() - _last[0])
    if w > 0:
        time.sleep(w)
    _last[0] = time.time()
    with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=30) as r:
        return r.read()


def convert(html, rid, date, tf, jf):
    d = nk.parse_race(html, rid)
    s = BeautifulSoup(html, 'lxml')
    rd = s.find(class_='racedata'); t = unicodedata.normalize('NFKC', rd.get_text(' ', strip=True) if rd else '')
    m = re.search(r'(芝|ダ|障)\s*(右|左|直線)?', t)
    turn = (m.group(2) or '') if m else ''
    name = unicodedata.normalize('NFKC', d.get('race_name') or '')
    g = re.search(r'\((G|Jpn)(I{1,3})\)', name)
    grade = GR.get(g.group(1) + g.group(2)) if g else None
    meta = unicodedata.normalize('NFKC', d.get('meta') or '')
    gv = d.get('going')
    gv = {'稍': '稍重', '不': '不良'}.get((gv or '')[:1], (gv or '')[:1]) or None
    r = {'id': f"{date}-{rid[4:6]}-{rid[10:12]}", 'date': date, 'place': rid[4:6], 'place_name': jra.PLACES.get(rid[4:6], rid[4:6]),
         'kai': int(rid[6:8]), 'day': int(rid[8:10]), 'rno': int(rid[10:12]), 'post_time': d.get('post_time'), 'weather': d.get('weather'),
         'going_turf': gv if d.get('surface') == '芝' else None, 'going_dirt': gv if d.get('surface') == 'ダ' else None,
         'race_name': re.sub(r'\((G|Jpn)I{1,3}\)', '', name).strip(), 'grade': grade, 'category': meta, 'cls': meta,
         'distance': d.get('distance'), 'course_detail': f"（{d.get('surface') or ''}・{turn}）", 'surface': d.get('surface'),
         'payouts': d.get('payouts'), 'src': 'netkeiba'}
    if d.get('surface') == 'ダ':
        r['going_turf'] = None
    runners, odds = [], {}
    for h in d['runners']:
        if h.get('num') is None:
            continue
        odds[str(h['num'])] = {'tan': h.get('tan')}
        runners.append({'pos': h['pos'], 'pos_text': h['pos_text'], 'waku': h['waku'], 'num': h['num'], 'horse': h['horse'], 'horse_id': h['horse_id'],
                        'sexage': nk_jra.sexage(h['sexage']), 'kg': h['kg'],
                        'jockey': nk_jra.match_trainer(h.get('jockey'), jf) or h.get('jockey'), 'jockey_id': None,
                        'time': h['time'], 'margin': h['margin'], 'corners': h['corners'], 'last3f': h['last3f'], 'hw': h['hw'], 'hw_diff': h['hw_diff'],
                        'trainer': nk_jra.match_trainer(re.sub(r'\[.*?\]', '', h.get('trainer') or ''), tf) or h.get('trainer'), 'trainer_id': None,
                        'pop': h['pop']})
    r['runners'] = runners; r['odds'] = odds
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--jra', default='jradata/races')
    ap.add_argument('--start', default='20261116')
    ap.add_argument('--sleep', type=float, default=3.0)
    ap.add_argument('--max-minutes', type=float, default=60)
    ap.add_argument('--check', default=None, help='この日（jradata にある日）の数レースを netkeiba から取り、JRA公式の記録と突き合わせる')
    a = ap.parse_args()
    os.makedirs(f'{a.data}/races', exist_ok=True)
    sp = f'{a.data}/state.json'
    st = json.load(open(sp)) if os.path.exists(sp) else {'dates_done': [], 'errors': []}
    hist = []
    for fn in [f for f in sorted(os.listdir(a.jra)) if not f.startswith('nk_')]:
        hist += [json.loads(l) for l in open(f'{a.jra}/{fn}')]
    tf, jf = nk_jra.trainer_map(hist), nk_jra.jockey_map(hist)
    if a.check:
        J = {r['id']: r for r in hist if r['date'] == a.check}
        ids = nk_jra.race_ids(get(f'https://race.netkeiba.com/top/race_list_sub.html?kaisai_date={a.check}', a.sleep).decode('utf-8', 'replace'))
        bad = tot = 0
        for rid in ids[::6][:6]:
            r = convert(nk.decode(get(f'https://db.netkeiba.com/race/{rid}/', a.sleep)), rid, a.check, tf, jf)
            j = J.get(r['id'])
            if not j:
                print('JRA記録なし', r['id']); continue
            for k in ('surface', 'distance', 'going_turf', 'going_dirt', 'grade', 'post_time', 'kai', 'day'):
                tot += 1
                if r.get(k) != j.get(k):
                    bad += 1; print('レース', r['id'], k, 'nk=', r.get(k), 'jra=', j.get(k))
            print('  クラス', r['id'], 'nk=', r['cls'][:40], '| jra=', j.get('cls'), j.get('race_name'))
            JR = {h['num']: h for h in j['runners']}
            for h in r['runners']:
                x = JR.get(h['num']) or {}
                for k in ('pos', 'horse_id', 'kg', 'jockey', 'time', 'corners', 'last3f', 'hw', 'hw_diff', 'trainer', 'pop', 'sexage'):
                    tot += 1
                    if h.get(k) != x.get(k):
                        bad += 1; print('  馬', r['id'], h['num'], k, 'nk=', h.get(k), 'jra=', x.get(k))
            for n, o in r['odds'].items():
                tot += 1
                if o.get('tan') != ((j.get('odds') or {}).get(n) or {}).get('tan'):
                    bad += 1; print('  単勝', r['id'], n, o.get('tan'), ((j.get('odds') or {}).get(n) or {}).get('tan'))
        print(f'突き合わせ：{tot}項目中 不一致 {bad}')
        return
    jst = datetime.datetime.utcnow() + datetime.timedelta(hours=9)
    end = jst.date() - datetime.timedelta(days=1)  # 昨日まで（今日の分は確定してから）
    d0 = datetime.date(int(a.start[:4]), int(a.start[4:6]), int(a.start[6:]))
    deadline = time.time() + a.max_minutes * 60
    n_race = n_req = 0
    while d0 <= end and time.time() < deadline:
        ds = d0.strftime('%Y%m%d'); d0 += datetime.timedelta(days=1)
        if ds in st['dates_done']:
            continue
        try:
            ids = nk_jra.race_ids(get(f'https://race.netkeiba.com/top/race_list_sub.html?kaisai_date={ds}', a.sleep).decode('utf-8', 'replace')); n_req += 1
        except Exception as e:  # noqa
            print('list ERR', ds, e); st['errors'].append([ds, str(e)[:100]]); break
        recs, ok = [], True
        for rid in ids:
            try:
                html = nk.decode(get(f'https://db.netkeiba.com/race/{rid}/', a.sleep)); n_req += 1
                r = convert(html, rid, ds, tf, jf)
                if not r['runners'] or not any(h['pos'] for h in r['runners']):
                    ok = False; continue  # まだ結果が無い
                recs.append(r)
            except Exception as e:  # noqa
                print('race ERR', rid, e); st['errors'].append([rid, str(e)[:100]])
                if '403' in str(e) or '429' in str(e) or '503' in str(e):
                    ok = False; deadline = 0; break
                ok = False
        if recs:
            with open(f'{a.data}/races/nk_{ds[:6]}.jsonl', 'a') as f:
                for r in recs:
                    f.write(json.dumps(r, ensure_ascii=False) + '\n')
            n_race += len(recs)
        if ok:
            st['dates_done'].append(ds)
        json.dump(st, open(sp, 'w'), ensure_ascii=False)
        print(ds, len(ids), 'races', len(recs), 'saved', 'ok' if ok else 'retry later')
    # 重複（やり直した日）を除く
    for fn in os.listdir(f'{a.data}/races'):
        rs = {}
        for l in open(f'{a.data}/races/{fn}'):
            x = json.loads(l); rs[x['id']] = x
            for h in x['runners']:  # 2026-12-12 突き合わせで見つかった表記の違い（セ→せん、Ｃ．デム→C.デムーロ）を直す
                h['sexage'] = nk_jra.sexage(h.get('sexage'))
                h['jockey'] = nk_jra.match_trainer(h.get('jockey'), jf) or h.get('jockey')
        with open(f'{a.data}/races/{fn}', 'w') as f:
            for x in rs.values():
                f.write(json.dumps(x, ensure_ascii=False) + '\n')
    print(f'requests={n_req} races={n_race} dates_done={len(st["dates_done"])}')


if __name__ == '__main__':
    main()
