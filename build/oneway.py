# Which roads are one-way, for the road files of the app (docs/PLAN_NAV_GAPS.md): oneway/<cell>.json and oneway.json (cell -> sum).
#   python -X utf8 -I tool/roads/oneway.py <folder with OpenStreetMap roads [dir, highway, ref, name, line in 1e-5 degrees] as JSON> <road files> <new folder>
# Cell file: {"v":1,"o":[[x0, y0, dx, dy, d], ...]}: the road that starts at x0, y0 with this first step is one-way along its line (d 1) or against it (d -1).
# No line numbers: a changed road file then only loses a direction (= both ways), it never gets a wrong one.
# In doubt a road stays open both ways: one line of ours standing for both lanes of a divided highway, or a place that could not be reached or left any more.
import collections, glob, hashlib, json, math, os, sys
from concurrent.futures import ProcessPoolExecutor

CELL, B = 50000, 200  # bucket: about 220 m by 130 m


def segs(p):
    return [(a[0], a[1], b[0], b[1]) for a, b in zip(p, p[1:]) if a != b]


def buckets(s, pad=0):
    x0, y0, x1, y1 = s
    for x in range((min(x0, x1) - pad) // B, (max(x0, x1) + pad) // B + 1):
        for y in range((min(y0, y1) - pad) // B, (max(y0, y1) + pad) // B + 1): yield x, y


def near(grid, x, y, vx, vy, kx, reach, slack):
    """Lines around a place that run the same way or the opposite way: (metres, side +1/-1, what)."""
    out = {}
    for s, what in grid.get((x // B, y // B), ()):
        dx, dy = (s[2] - s[0]) * kx, (s[3] - s[1]) * 1.1132
        n = math.hypot(dx, dy); c = (dx * vx + dy * vy) / n
        if abs(c) < slack: continue
        px, py = (x - s[0]) * kx, (y - s[1]) * 1.1132
        t = max(0, min(1, (px * dx + py * dy) / n / n)); d = math.hypot(px - t * dx, py - t * dy)
        if d <= reach and d < out.get(what, (9e9,))[0]: out[what] = (d, 1 if c > 0 else -1, (s[0] + t * (s[2] - s[0]), s[1] + t * (s[3] - s[1])))
    return [(d, side, what, at) for what, (d, side, at) in out.items()]


def line(r):
    x, y = r[3], r[4]; p = [(x, y)]
    for i in range(5, len(r) - 1, 2): x += r[i]; y += r[i + 1]; p.append((x, y))
    return p


def samples(p, kx):
    total = sum(math.hypot((s[2] - s[0]) * kx, (s[3] - s[1]) * 1.1132) for s in segs(p))
    n = max(3, min(40, int(total // 25))); want = [total * (i + .5) / n for i in range(n)]; run = 0
    for s in segs(p):
        dx, dy = (s[2] - s[0]) * kx, (s[3] - s[1]) * 1.1132; l = math.hypot(dx, dy)
        while want and want[0] <= run + l:
            t = (want.pop(0) - run) / l; yield round(s[0] + (s[2] - s[0]) * t), round(s[1] + (s[3] - s[1]) * t), dx / l, dy / l
        run += l


def cell(job):
    roads, (cx, cy), ways = job
    kx = math.cos(math.radians((cy + .5) * .5)) * 1.1132
    osm, ours = collections.defaultdict(list), collections.defaultdict(list)
    for i, (d, big, p) in enumerate(ways):
        for s in segs(p):
            for b in buckets(s, 120): osm[b].append((s, (i, d, big)))
    touched = {(x + a, y + b) for (x, y), l in osm.items() if any(w[1] for _, w in l) for a in (-1, 0, 1) for b in (-1, 0, 1)}
    mine = []
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            f = f'{roads}/{cx + a}_{cy + b}.json'
            if not os.path.exists(f): continue
            for i, r in enumerate(json.load(open(f, encoding='utf-8'))['r']):
                p = line(r)
                if not any(k in touched for s in segs(p) for k in buckets(s)): continue
                if a == b == 0: mine.append((i, r, p))
                for s in segs(p):
                    for k in buckets(s, 30): ours[k].append((s, (a, b, i)))
    out, why = [], collections.Counter()
    for i, r, p in mine:
        votes, alone, other = collections.Counter(), 0, 0
        for x, y, vx, vy in samples(p, kx):
            l = sorted(near(osm, x, y, vx, vy, kx, 110, .9))
            if not l or l[0][0] > 22: votes[None] += 1; continue
            d, side, (_, way, big), _ = l[0]
            if not way: votes[0] += 1; continue
            go = way * side
            # The lanes the other way: as close as ours, this line stands for both.
            back = next((q for q in l if q[2][1] and q[2][1] * q[1] == -go and q[2][2] == big), None)
            if back and back[0] < d + 8: votes[0] += 1; continue
            votes[go] += 1
            if back:
                other += 1
                bx, by = back[3]
                if not any(q[2] != (0, 0, i) for q in near(ours, round(bx), round(by), vx, vy, kx, 14, .9)): alone += 1
        n = sum(votes.values()); d = 1 if votes[1] > votes[-1] else -1
        if not votes[d]: continue
        if votes[d] < .7 * n or votes[-d]: why['unclear'] += 1; continue
        if alone > .4 * other: why['our line stands for both lanes'] += 1; continue
        why['one-way'] += 1; out.append((i, d))
    return (cx, cy), out, why


def groups(n, edges):
    """Strongly connected parts (Tarjan, without recursion); edges = [(from, to, dir)]."""
    go = [[] for _ in range(n)]
    for a, b, d in edges:
        if d >= 0: go[a].append(b)
        if d <= 0: go[b].append(a)
    low, num, part, stack, t, c = [0] * n, [0] * n, [-1] * n, [], 0, 0
    for s in range(n):
        if num[s]: continue
        t += 1; num[s] = low[s] = t; stack.append(s); work = [(s, iter(go[s]))]
        while work:
            v, it = work[-1]
            for w in it:
                if not num[w]:
                    t += 1; num[w] = low[w] = t; stack.append(w); work.append((w, iter(go[w]))); break
                if part[w] < 0: low[v] = min(low[v], num[w])
            else:
                work.pop()
                if work: low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == num[v]:
                    while True:
                        w = stack.pop(); part[w] = c
                        if w == v: break
                    c += 1
    return part


if __name__ == '__main__':
    SRC, ROADS, OUT = sys.argv[1:4]
    ways, hot, seen = collections.defaultdict(list), set(), set()
    for f in sorted(glob.glob(os.path.join(SRC, '*.json'))):
        for d, kind, ref, name, p in json.load(open(f, encoding='utf-8')):
            if kind == 'track' or (key := (d, *p[0], *p[-1], len(p))) in seen: continue
            seen.add(key)
            at = {((x + a) // CELL, (y + b) // CELL) for x, y in p for a in (-300, 300) for b in (-300, 300)}
            big = kind.removesuffix('_link') in ('motorway', 'trunk', 'primary', 'secondary') and not kind.endswith('_link')
            for c in at: ways[c].append((d, big, p))
            if d: hot |= at
    jobs = [(ROADS, c, ways[c]) for c in sorted(hot) if os.path.exists(f'{ROADS}/{c[0]}_{c[1]}.json')]
    found, why = {}, collections.Counter()
    with ProcessPoolExecutor(max(2, os.cpu_count() // 2)) as ex:
        for c, out, w in ex.map(cell, jobs): found[c] = dict(out); why += w
    print('cells with one-way roads', len(jobs), dict(why), flush=True)
    # The whole network: nobody may be locked in or out.
    node, edges, at = {}, [], []
    for f in glob.glob(f'{ROADS}/*.json'):
        c = tuple(map(int, os.path.basename(f)[:-5].split('_')))
        if len(c) != 2: continue
        for i, r in enumerate(json.load(open(f, encoding='utf-8'))['r']):
            x, y = r[3] + sum(r[5::2]), r[4] + sum(r[6::2])
            edges.append((node.setdefault((r[3], r[4]), len(node)), node.setdefault((x, y), len(node)), found.get(c, {}).get(i, 0))); at.append((c, i, r))
    part = groups(len(node), edges)
    cells, locked, km = collections.defaultdict(list), 0, 0
    for (a, b, d), (c, i, r) in zip(edges, at):
        if not d: continue
        if part[a] != part[b]: locked += 1; continue
        cells[c].append([r[3], r[4], r[5], r[6], d]); p = line(r)
        km += sum(math.hypot((s[2] - s[0]) * .65 * 1.1132, (s[3] - s[1]) * 1.1132) for s in segs(p)) / 1000
    os.makedirs(os.path.join(OUT, 'oneway'), exist_ok=True); sums, size = {}, 0
    for (x, y), o in sorted(cells.items()):
        data = json.dumps({'v': 1, 'o': o}, separators=(',', ':')).encode()
        open(os.path.join(OUT, 'oneway', f'{x}_{y}.json'), 'wb').write(data)
        sums[f'{x}_{y}'] = hashlib.sha256(data).hexdigest()[:8]; size += len(data)
    json.dump(sums, open(os.path.join(OUT, 'oneway.json'), 'w'), separators=(',', ':'))
    print('roads', len(edges), 'one-way', sum(map(len, cells.values())), f'{km:.0f} km', 'left open (would lock a place in or out)', locked, 'cells', len(cells), size // 1000, 'kB')
