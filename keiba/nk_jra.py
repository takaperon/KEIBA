"""中央の出馬表を race.netkeiba.com から作る（2026-12-12：JRA公式が GitHub Actions からのアクセスを 12/8 ごろから 403（Akamai）で拒否。
回避はせず、取得元を netkeiba に切り替える）。jra.parse_card と同じ形の dict を返す（近走 past は無し）。"""
import re, unicodedata
from bs4 import BeautifulSoup
from keiba import jra

GRADE = {'1': 'GⅠ', '2': 'GⅡ', '3': 'GⅢ'}
REGION = ('美浦', '栗東', '地方', '海外')


def trainer_map(hist):
    """JRA公式の調教師名（『和田 勇介』）を netkeiba の短い表記（『和田』『和田勇』）から引く表"""
    full = {h.get('trainer') for r in hist for h in r['runners'] if h.get('trainer') and r.get('src') != 'netkeiba'}
    return sorted(full)


def sexage(s):
    s = unicodedata.normalize('NFKC', s or '')
    return re.sub(r'^セ', 'せん', s)


def match_trainer(short, fulls):
    s = re.sub(r'[\s▲△☆◇★]', '', unicodedata.normalize('NFKC', short or ''))
    if fulls and s in fulls:
        return s
    c0 = [f for f in fulls if re.sub(r'[\s▲△☆◇★]', '', f).startswith(s)] if re.match(r'^[A-Z]\.', s) else []
    if len(c0) == 1:
        return c0[0]
    s = re.sub(r'^[A-Z]\.', '', s)
    for p in REGION:
        if s.startswith(p):
            s = s[len(p):]
    if not s:
        return None
    c = [f for f in fulls if re.sub(r'^[A-Z]\.', '', re.sub(r'[\s▲△☆◇★]', '', f)).startswith(s)]
    if len(c) > 1:
        c2 = [f for f in c if f.split(' ')[0] == s]
        c = c2 if len(c2) == 1 else c
    return c[0] if len(c) == 1 else None


def race_ids(html, day=None):
    return [i for i in sorted(set(re.findall(r'race_id=(\d{12})', html)))]


def jockey_map(hist):
    return sorted({re.sub(r'^[▲△☆◇★]\s*', '', h['jockey']) for r in hist for h in r['runners'] if h.get('jockey') and r.get('src') != 'netkeiba'})


def parse(html, rid, date, odds_json=None, fulls=(), jfulls=()):
    s = BeautifulSoup(html, 'lxml')
    rd1 = s.find(class_='RaceData01'); t1 = rd1.get_text(' ', strip=True) if rd1 else ''
    rd2 = s.find(class_='RaceData02'); t2 = unicodedata.normalize('NFKC', rd2.get_text(' ', strip=True) if rd2 else '')
    nm = s.find(class_='RaceName')
    d = {'id': rid, 'date': date, 'place': rid[4:6], 'place_name': jra.PLACES.get(rid[4:6], rid[4:6]),
         'kai': int(rid[6:8]), 'day': int(rid[8:10]), 'rno': int(rid[10:12])}
    d['race_name'] = nm.get_text(' ', strip=True) if nm else ''
    g = re.search(r'Icon_GradeType(\d+)', str(nm or ''))
    d['grade'] = GRADE.get(g.group(1)) if g else None
    m = re.search(r'(\d{1,2}:\d{2})発走', t1); d['post_time'] = m.group(1) if m else None
    m = re.search(r'(芝|ダ|障)(\d+)m', t1)
    d['surface'] = m.group(1) if m else None; d['distance'] = int(m.group(2)) if m else None
    seg = t1.split('/')[1] if '/' in t1 else ''
    turn = '直線' if '直線' in seg else ('右' if '右' in seg else ('左' if '左' in seg else ''))
    d['course_detail'] = f"（{d['surface'] or ''}・{turn}）"
    m = re.search(r'馬場\s*[:：]\s*([良稍重不])', t1)
    gi = rd1.find(class_='Item03') if rd1 else None
    gv = m.group(1) if m else (re.sub(r'[^良稍重不]', '', gi.get_text()) if gi else '')
    gv = {'稍': '稍重', '不': '不良'}.get(gv[:1], gv[:1]) if gv else None
    d['going_turf'] = gv if d['surface'] == '芝' else None
    d['going_dirt'] = gv if d['surface'] == 'ダ' else None
    w = rd1.find(class_=re.compile('Icon_Weather')) if rd1 else None
    d['weather'] = w.get('title') if w else None
    d['cls'] = t2
    d['category'] = t2
    od = (((odds_json or {}).get('data') or {}).get('odds') or {}).get('1') or {}
    rows = []
    for tr in s.select('tr.HorseList'):
        tx = lambda el: el.get_text(' ', strip=True) if el else ''
        uma = tr.find('td', class_=re.compile(r'^Umaban'))
        if not tx(uma).isdigit():
            continue
        num = int(tx(uma))
        a = tr.select_one('.HorseName a')
        hid = re.search(r'/horse/(\w+)', a['href']).group(1) if a and a.get('href') else None
        waku = tr.find('td', class_=re.compile(r'^Waku'))
        kg = None
        for td in tr.find_all('td'):
            if (td.get('class') or []) == ['Txt_C'] and re.fullmatch(r'\d+\.\d', tx(td)):
                kg = float(tx(td)); break
        o = od.get(f'{num:02d}') or []
        odds = float(o[0]) if o and re.fullmatch(r'\d+(\.\d+)?', str(o[0])) and float(o[0]) > 0 else None
        pop = int(o[2]) if len(o) > 2 and str(o[2]).isdigit() else None
        cancel = 'Cancel' in ' '.join(tr.get('class') or []) or '取消' in tx(tr) or '除外' in tx(tr)
        hw = re.match(r'(\d+)\s*\(([+\-]?\d+)\)', tx(tr.find('td', class_='Weight')))
        rows.append({'num': num, 'waku': tx(waku), 'horse': tx(tr.select_one('.HorseName')) or tx(a), 'horse_id': hid,
                     'odds': odds, 'pop': pop, 'sire': '', 'damsire': '',
                     'trainer': match_trainer(tx(tr.find('td', class_='Trainer')), fulls) or tx(tr.find('td', class_='Trainer')),
                     'sexage': sexage(tx(tr.find('td', class_='Barei'))), 'kg': kg, 'jockey': match_trainer(tx(tr.find('td', class_='Jockey')), jfulls) or tx(tr.find('td', class_='Jockey')),
                     'hw': int(hw.group(1)) if hw else None, 'hw_diff': int(hw.group(2)) if hw else None,
                     'cancel': cancel, 'past': []})
    d['runners'] = [r for r in rows if not r['cancel']]
    return d


def past_pedigree(html):
    """馬柱ページ（shutuba_past）から 馬ID → (父, 母父)。新馬など血統データに無い馬のため（2026-12-13）"""
    s = BeautifulSoup(html, 'lxml'); out = {}
    for td in s.select('td.Horse_Info'):
        a = td.select_one('.Horse02 a'); f = td.select_one('.Horse01'); mf = td.select_one('.Horse04')
        m = re.search(r'/horse/(\w+)', a['href']) if a and a.get('href') else None
        if m:
            out[m.group(1)] = ((f.get_text(strip=True) if f else ''), re.sub(r'[()（）]', '', mf.get_text(strip=True)) if mf else '')
    return out
