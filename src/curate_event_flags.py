# -*- coding: utf-8 -*-
"""给每个事件页补「判定与旗标」：这一幕牵涉的旗标读写、选项判定、读取条件。

按事件在剧本里的行段（seq 窗口）取数：同一剧本有多个事件时，
各事件只显示自己那一段的旗标与判定，不再整本剧本全搬。
"""
import sqlite3, json, os, sys, re, collections
sys.stdout.reconfigure(encoding='utf-8')
BASE = os.getcwd()
db = sqlite3.connect(os.path.join(BASE, 'data', 'wiki.db'))
db.row_factory = sqlite3.Row
c = db.cursor()

LIB = {}
_libp = os.path.join(BASE, 'data', 'cond_lib.json')
if os.path.exists(_libp):
    LIB = json.load(open(_libp, encoding='utf-8'))

FI = {}
for r in c.execute("select flag,label from flaginfo"):
    if (r['label'] or '').strip():
        FI[r['flag']] = r['label'].strip()
DICT = {}
try:
    for r in c.execute("select flag,label,label_tw from flag_dict"):
        lab = (r['label'] or '').strip() or (r['label_tw'] or '').strip()
        if lab:
            DICT[r['flag']] = re.sub(r'\s+', '', lab)
except Exception:
    DICT = {}


def ctext(cid):
    a = (LIB.get(cid) or {}).get('attrs') or []
    return a[0] if a else ''


def flag_name(f):
    if f in FI:
        return '旗标 %s（%s）' % (f, FI[f])
    lab = DICT.get(f, '')
    if not lab:
        return '旗标 %s（无名称）' % f
    m = re.match(r'^旗标暂存(\d+)$', lab)
    if m:
        return '旗标 %s（暂存槽 %s，无正式名）' % (f, m.group(1))
    return '旗标 %s（%s）' % (f, lab)


W, O, R = {}, {}, {}
for r in c.execute("select script,seq,flag,value from flags"):
    W.setdefault(r['script'], []).append((r['seq'], r['flag'], r['value']))
for r in c.execute("select script,seq,checkpoint from choices"):
    O.setdefault(r['script'], []).append((r['seq'], r['checkpoint']))
for r in c.execute("select script,seq,cond from branch_nodes where coalesce(cond,'')<>''"):
    R.setdefault(r['script'], []).append((r['seq'], r['cond']))

NL = {r[0]: r[1] for r in c.execute("select script,count(*) from lines group by script")}

# 先收集所有事件页的（剧本, 起点）
evt = []
for r in c.execute("select slug,sections from pages where type='事件'"):
    try:
        secs = json.loads(r['sections'] or '[]')
    except Exception:
        continue
    prim = []
    for s in secs:
        if s.get('h') == '发生场景':
            for row in (s.get('rows') or []):
                sc = (row.get('script') or '').strip()
                if sc:
                    prim.append((sc, int(row.get('seq') or 0)))
    evt.append((r['slug'], secs, prim))

starts = collections.defaultdict(set)
for _slug, _secs, prim in evt:
    for sc, sq in prim:
        starts[sc].add(sq)


def window(sc, lo):
    ss = sorted(starts.get(sc, {lo}))
    lo2 = 0 if ss and lo == ss[0] else lo
    nxt = [x for x in ss if x > lo]
    hi = nxt[0] if nxt else (NL.get(sc, 10 ** 6) + 1)
    return lo2, hi


n = 0
for slug, secs, prim in evt:
    wins = {}
    for sc, sq in prim:
        wins[sc] = window(sc, sq)
    rows = []
    for sc, (lo, hi) in wins.items():
        for seq, f, v in W.get(sc, []):
            q = int(seq or 0)
            if lo <= q < hi:
                rows.append({'note': '写入：%s＝%s（%s 第 %d 行）' % (flag_name(f), v, sc, q),
                             'quote': '', 'script': sc, 'title': '', 'seq': q, 'routes': []})
        for seq, cp in O.get(sc, []):
            q = int(seq or 0)
            cp = (cp or '').strip()
            if not (lo <= q < hi) or not cp:
                continue
            t = ctext(cp)
            rows.append({'note': '选项判定「%s」%s（%s 第 %d 行）' % (
                cp, ('：' + t) if t else '（脚本只留编号，没有条件原文）', sc, q),
                'quote': '', 'script': sc, 'title': '', 'seq': q, 'routes': []})
        for seq, cond in R.get(sc, []):
            q = int(seq or 0)
            if not (lo <= q < hi):
                continue
            parts = []
            for x in str(cond).split('|'):
                x = x.strip()
                if not x:
                    continue
                t = ctext(x)
                parts.append('%s（%s）' % (x, t) if t else x)
            if parts:
                rows.append({'note': '读取：%s（%s 第 %d 行）' % ('；'.join(parts[:4]), sc, q),
                             'quote': '', 'script': sc, 'title': '', 'seq': q, 'routes': []})
    seen, uniq = set(), []
    for x in rows:
        k = x['note']
        if k in seen:
            continue
        seen.add(k)
        uniq.append(x)
    if not uniq:
        uniq = [{'note': '这一幕没有读写旗标，也没有选项或属性判定，按剧情顺序直接发生。',
                 'quote': '', 'script': '', 'title': '', 'seq': 0, 'routes': []}]
    secs = [s for s in secs if s.get('h') != '判定与旗标']
    secs.append({'h': '判定与旗标', 'rows': uniq[:40]})
    c.execute("update pages set sections=? where slug=?",
              (json.dumps(secs, ensure_ascii=False), slug))
    n += 1

db.commit()
print('事件页补判定与旗标 %d 页' % n)
