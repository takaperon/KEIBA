"""NAR-L2：地方の締切前オッズのスナップショットを記録する（市場がまだ織り込めていない「オッズの動き」を取るため）。

各レースについて、発走の 60・45・30・15・10・5・2 分前（60・45分前は 2026-11-18 オーナーの提案で追加）と、発走 3 分後に単勝オッズ（全頭）を記録する。
2026-12-24 オーナー「両方始める」：
  - 2分前には馬連・ワイドのオッズ（オッズのページ）も記録する（pair/）
  - 発走60分前〜発走に、水分ボンバーの指数（平均指数）を各レース1回だけ記録する（sbo/）
  - 2分前に仮想購入を決めて記録する（paper/）。規則：水分ボンバーの順位が2分前の人気より6以上上、2分前の単勝15〜100倍、
    水分ボンバーのある馬が出走の8割以上。1頭100円の単勝。お金は使わない。結果の突き合わせは scripts/paper_nar.py
1 リクエストは小さな JSON で、間隔は最低 3 秒。データは公開の場所に置かない（Actions キャッシュ）。
"""
import argparse, gzip, json, os, re, sys, time, datetime, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from keiba import ext
UA = 'Mozilla/5.0 (compatible; KEIBA-personal/0.1; +https://github.com/takaperon)'
N = 'https://nar.netkeiba.com'
MARKS = [60, 45, 30, 15, 10, 5, 2, -3]  # 発走の何分前（マイナスは発走後）
JST = datetime.timezone(datetime.timedelta(hours=9))
last_req = [0.0]


def get(u):
    w = 3.0 - (time.time() - last_req[0])
    if w > 0:
        time.sleep(w)
    last_req[0] = time.time()
    with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=30) as r:
        b = r.read()
    return b.decode('utf-8', errors='replace')


PAPER = dict(gap=6, omin=15.0, omax=100.0, cover=0.8)


def pair_odds(html):
    """オッズのページ（馬連 b4・ワイド b5）→ {"a-b": odds} / {"a-b": [下限, 上限]}"""
    out = {}
    for m in re.finditer(r'id="chk_[^"]*_b([45])_c0_(\d+)_(\d+)"[^>]*>\s*([\d.]+)(?:\s*-\s*([\d.]+))?', html):
        a, b = sorted((int(m.group(2)), int(m.group(3))))
        if a == b:
            continue
        k = f'{a}-{b}'
        out[k] = float(m.group(4)) if m.group(1) == '4' else [float(m.group(4)), float(m.group(5) or m.group(4))]
    return out


def paper_pick(win, sbo):
    """win：{馬番(2桁): [オッズ, 人気]}、sbo：{馬番: 平均指数}。(買う馬のリスト, 理由) を返す"""
    run = {}
    for k, v in (win or {}).items():
        try:
            o, p = float(v[0]), int(v[1])
            if o > 0:
                run[int(k)] = (o, p)
        except Exception:  # noqa
            pass
    if not run:
        return [], 'no_odds'
    vals = {n: sbo.get(n) for n in run if sbo.get(n) is not None}
    if len(vals) < PAPER['cover'] * len(run):
        return [], f'sbo_cover {len(vals)}/{len(run)}'
    rk = {n: i + 1 for i, n in enumerate(sorted(vals, key=lambda n: -vals[n]))}
    picks = []
    for n, (o, p) in sorted(run.items()):
        if n in rk and p - rk[n] >= PAPER['gap'] and PAPER['omin'] <= o < PAPER['omax']:
            picks.append({'num': n, 'o2': o, 'p2': p, 'sbo_rank': rk[n], 'gap': p - rk[n]})
    return picks, 'ok'


def now():
    return datetime.datetime.now(JST)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--max-minutes', type=float, default=340)
    a = ap.parse_args()
    deadline = time.time() + a.max_minutes * 60
    os.makedirs(f'{a.data}/odds', exist_ok=True)
    os.makedirs(f'{a.data}/knavi', exist_ok=True)
    for d_ in ('pair', 'sbo', 'paper'):
        os.makedirs(f'{a.data}/{d_}', exist_ok=True)
    day = None; races = {}; done = set(); n_snap = 0; errors = 0; next_list = 0
    sbo_now, sbo_urls, next_sbo_list, n_pair, n_paper = {}, {}, 0, 0, 0
    while time.time() < deadline:
        t = now()
        d = t.strftime('%Y%m%d')
        if d != day:
            day, races, done = d, {}, set()
            fn = f'{a.data}/odds/{day}.jsonl.gz'
            if os.path.exists(fn):
                with gzip.open(fn, 'rt') as f:
                    for l in f:
                        x = json.loads(l); done.add((x['race_id'], x['mark']))
            kf = f'{a.data}/knavi/{day}.jsonl.gz'
            if os.path.exists(kf):
                with gzip.open(kf, 'rt') as f:
                    for l in f:
                        done.add((json.loads(l)['race_id'], 'knavi'))
            sbo_now, sbo_urls, next_sbo_list = {}, {}, 0
            for kind in ('sbo', 'pair', 'paper'):
                fn_ = f'{a.data}/{kind}/{day}.jsonl.gz'
                if os.path.exists(fn_):
                    with gzip.open(fn_, 'rt') as f:
                        for l in f:
                            x = json.loads(l); done.add((x['race_id'], kind))
                            if kind == 'sbo':
                                sbo_now[x['race_id']] = {int(k): v for k, v in x['idx'].items()}
            next_list = 0
        if time.time() >= next_list:
            try:
                h = get(f'{N}/top/race_list_sub.html?kaisai_date={day}')
                for rid in sorted(set(re.findall(r'race_id=(\d{12})', h))):
                    if rid[4:6] == '65' or rid in races:
                        continue
                    s = get(f'{N}/race/shutuba.html?race_id={rid}')
                    m = re.search(r'(\d{1,2}):(\d{2})\s*発走', s)
                    if m:
                        races[rid] = t.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
            except Exception as e:  # noqa
                errors += 1
            next_list = time.time() + 1800
        # 記録すべきスナップショット
        todo = []
        for rid, post in races.items():
            for mk in MARKS:
                at = post - datetime.timedelta(minutes=mk)
                if (rid, mk) not in done and at <= t < at + datetime.timedelta(minutes=2):
                    todo.append((rid, mk, post))
        for rid, mk, post in todo:
            try:
                j = json.loads(get(f'{N}/api/api_get_nar_odds.html?race_id={rid}&type=1&action=update'))
                rec = {'race_id': rid, 'mark': mk, 'post': post.strftime('%H:%M'), 'at': now().strftime('%H:%M:%S'),
                       'odds_status': j.get('odds_status'),
                       'win': {k: [v.get('Odds'), v.get('Ninki')] for k, v in (j.get('ary_odds') or {}).items()}}
                with gzip.open(f'{a.data}/odds/{day}.jsonl.gz', 'at') as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + '\n')
                done.add((rid, mk)); n_snap += 1
            except Exception:  # noqa
                errors += 1
                continue
            if mk != 2:
                continue
            # 仮想購入（2分前のオッズ・人気と、発走前に記録した水分ボンバーだけで決める）
            if (rid, 'paper') not in done:
                try:
                    picks, why = paper_pick(rec['win'], sbo_now.get(rid) or {})
                    with gzip.open(f'{a.data}/paper/{day}.jsonl.gz', 'at') as f:
                        f.write(json.dumps({'race_id': rid, 'at': rec['at'], 'post': rec['post'], 'rule': PAPER, 'why': why, 'picks': picks}, ensure_ascii=False) + '\n')
                    done.add((rid, 'paper')); n_paper += len(picks)
                except Exception:  # noqa
                    errors += 1
            # 馬連・ワイドのオッズ
            if (rid, 'pair') not in done:
                try:
                    pr = {'race_id': rid, 'mark': 2, 'post': rec['post']}
                    for tp, nm in (('b4', 'umaren'), ('b5', 'wide')):
                        pr[nm] = pair_odds(get(f'{N}/odds/index.html?type={tp}&race_id={rid}'))
                    pr['at'] = now().strftime('%H:%M:%S')
                    with gzip.open(f'{a.data}/pair/{day}.jsonl.gz', 'at') as f:
                        f.write(json.dumps(pr, ensure_ascii=False) + '\n')
                    done.add((rid, 'pair')); n_pair += 1
                except Exception:  # noqa
                    errors += 1
        # 競馬ナビのAI指数（当日しか見られないので、発走60分前〜発走までに各レース1回だけ記録）
        for rid, post in races.items():
            if (rid, 'knavi') in done or not (post - datetime.timedelta(minutes=60) <= t < post):
                continue
            try:
                idx = ext.knavi_race(get(ext.knavi_url(day, rid[4:6], int(rid[10:12]))))
                if idx:
                    with gzip.open(f'{a.data}/knavi/{day}.jsonl.gz', 'at') as f:
                        f.write(json.dumps({'race_id': rid, 'at': now().strftime('%H:%M'), 'idx': idx}) + '\n')
                done.add((rid, 'knavi'))
            except Exception:  # noqa
                errors += 1
                done.add((rid, 'knavi'))
        # 水分ボンバー（発走60分前〜発走までに各レース1回。日付ページは30分ごとに見直す）
        if races and time.time() >= next_sbo_list and any((rid, 'sbo') not in done for rid in races):
            try:
                sbo_urls = {(c, r_): u for c, r_, u in ext.sbo_day(get(f'https://nar.k-ba.net/{day}/'), day)}
            except Exception:  # noqa
                errors += 1
            next_sbo_list = time.time() + 1800
        for rid, post in races.items():
            if (rid, 'sbo') in done or not (post - datetime.timedelta(minutes=60) <= t < post - datetime.timedelta(minutes=3)):
                continue
            u = sbo_urls.get((rid[4:6], int(rid[10:12])))
            if not u:
                continue
            try:
                idx = {n: (v or {}).get('avg') for n, v in ext.sbo_race(get(u)).items()}
                if idx:
                    sbo_now[rid] = idx
                    with gzip.open(f'{a.data}/sbo/{day}.jsonl.gz', 'at') as f:
                        f.write(json.dumps({'race_id': rid, 'at': now().strftime('%H:%M'), 'idx': idx}) + '\n')
                    done.add((rid, 'sbo'))
            except Exception:  # noqa
                errors += 1
        # 今日のレースが全部終わったら、翌日の朝まで待つ（ただし max-minutes 内）
        if races and all((rid, MARKS[-1]) in done or races[rid] + datetime.timedelta(minutes=10) < t for rid in races):
            if t.hour >= 21:
                break
        time.sleep(15)
    st = {'day': day, 'races': len(races), 'snapshots_this_run': n_snap, 'pair_this_run': n_pair, 'paper_picks_this_run': n_paper,
          'sbo_races_today': len(sbo_now), 'errors': errors, 'ended': now().strftime('%Y-%m-%d %H:%M')}
    json.dump(st, open(f'{a.data}/collector_status.json', 'w'))
    print(st)


if __name__ == '__main__':
    main()
