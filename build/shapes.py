# The true shape of roads that the governments' files draw crudely (straight pieces across curves), from OpenStreetMap:
# shapes/<cell>.json and shapes.json (cell -> sum). Its own file: another licence than the roads.
#   python -X utf8 -I tool/roads/shapes.py <folder with OpenStreetMap roads, as for oneway.py> <road files> <one-way files> <added roads> <speed limits> <new folder> [cells...]
# Cell file: {"v":1,"s":[[x0, y0, dx, dy, xn, yn, then steps], ...]} in 1e-5 degrees: the road that starts at x0, y0 with this first
# step and ends at xn, yn runs through these places between its two ends (each step from the one before, the first from x0, y0).
# The lines of the speed limits get their shapes in the same file: a limit must stay on its road.
# The ends stay, so the roads hang together as before. In doubt a road keeps its line.
# "h": [[x0, y0, dx, dy, a, b, ...], ...] the roads the background map draws by itself, which need no line of ours over it: all of the
# road with nothing after the four, else the pieces from place a to place b of its line (the shaped one, where it has a shape).
import collections, glob, hashlib, heapq, json, math, os, sys
from concurrent.futures import ProcessPoolExecutor

CELL, B = 50000, 200  # bucket: about 220 m by 130 m
STEP = 40  # OpenStreetMap lines are cut into pieces no longer than this (m)
REACH = 150  # how far the true road may lie from the crude line (m)
BIG = ('motorway', 'trunk', 'primary', 'secondary', 'tertiary')


def line(r):
    x, y = r[3], r[4]; p = [(x, y)]
    for i in range(5, len(r) - 1, 2): x += r[i]; y += r[i + 1]; p.append((x, y))
    return p


class Flat:
    """Metres around one cell."""
    def __init__(self, cy): self.kx = math.cos(math.radians((cy + .5) * .5)) * 1.1132

    def m(self, a, b): return math.hypot((b[0] - a[0]) * self.kx, (b[1] - a[1]) * 1.1132)

    def long(self, p): return sum(self.m(a, b) for a, b in zip(p, p[1:]))

    def off(self, q, a, b):
        ax, ay = (a[0] - q[0]) * self.kx, (a[1] - q[1]) * 1.1132; vx, vy = (b[0] - a[0]) * self.kx, (b[1] - a[1]) * 1.1132
        n = vx * vx + vy * vy; t = max(0, min(1, -(ax * vx + ay * vy) / n)) if n else 0
        return math.hypot(ax + vx * t, ay + vy * t)

    def walk(self, p, every):
        for a, b in zip(p, p[1:]):
            n = max(1, int(self.m(a, b) // every) + 1)
            for i in range(n): yield a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n
        yield p[-1]


class Index:
    """Segments by bucket, to ask how far a place is from a line."""
    def __init__(self, flat, segs, reach):
        self.f, self.g, pad = flat, collections.defaultdict(list), int(reach / .7) + 1
        for a, b in segs:
            for x in range((min(a[0], b[0]) - pad) // B, (max(a[0], b[0]) + pad) // B + 1):
                for y in range((min(a[1], b[1]) - pad) // B, (max(a[1], b[1]) + pad) // B + 1): self.g[x, y].append((a, b))

    def off(self, q):
        return min((self.f.off(q, a, b) for a, b in self.g.get((int(q[0]) // B, int(q[1]) // B), ())), default=9e9)


def on_map(f, wide, p):
    """What of a line the background map draws: True = all, else [from, to, ...] places of the line."""
    parts, all_n, all_ok = [], 0, 0
    for i, (a, b) in enumerate(zip(p, p[1:])):
        w = [wide.off(q) <= 30 for q in f.walk([a, b], 15)]
        all_n += len(w); all_ok += sum(w)
        if sum(w) < .9 * len(w): continue
        if parts and parts[-1] == i: parts[-1] = i + 1
        else: parts += [i, i + 1]
    if all_n and all_ok >= .9 * all_n: return True
    return [x for a, b in zip(parts[::2], parts[1::2]) if f.long(p[a:b + 1]) >= 100 for x in (a, b)]


def thin(f, p, by):
    """Douglas and Peucker: leaves out places that lie within [by] metres of the line without them."""
    keep, todo = {0, len(p) - 1}, [(0, len(p) - 1)]
    while todo:
        i, j = todo.pop()
        if j - i < 2: continue
        d, k = max((f.off(p[k], p[i], p[j]), k) for k in range(i + 1, j))
        if d > by: keep.add(k); todo += [(i, k), (k, j)]
    return [p[i] for i in sorted(keep)]


class Osm:
    """The OpenStreetMap roads around one cell as a network of short pieces."""
    def __init__(self, f, ways):
        self.f, self.next, self.at = f, collections.defaultdict(dict), collections.defaultdict(set)
        for d, kind, p in ways:
            p = [tuple(q) for q in p]
            full = [p[0]]
            for a, b in zip(p, p[1:]):
                n = int(f.m(a, b) // STEP) + 1
                full += [(round(a[0] + (b[0] - a[0]) * i / n), round(a[1] + (b[1] - a[1]) * i / n)) for i in range(1, n + 1)]
            for a, b in zip(full, full[1:]):
                if a == b: continue
                # (class, way: 1 = one-way from the first to the second place, -1 = against)
                self.next[a][b] = (kind, d); self.next[b][a] = (kind, -d)
                for q in (a, b): self.at[q[0] // B, q[1] // B].add(q)

    def around(self, q, reach):
        x, y = q[0] // B, q[1] // B
        return [(m, n) for i in (-1, 0, 1) for j in (-1, 0, 1) for n in self.at.get((x + i, y + j), ()) if (m := self.f.m(q, n)) <= reach]

    def path(self, a, b, ours, allowed, most):
        """The way from a to b that stays closest to the crude line."""
        goal = dict((n, m) for m, n in self.around(b, 35))
        todo = [(3 * m, 0.0, n, None) for m, n in self.around(a, 35)]
        if not goal or not todo: return None
        heapq.heapify(todo)
        came, best, end, far = {}, 9e18, None, {}
        while todo:
            cost, long, n, prev = heapq.heappop(todo)
            if cost >= best: break
            if n in came: continue
            came[n] = prev
            if n in goal and cost + 3 * goal[n] < best: best, end = cost + 3 * goal[n], n
            for m, (kind, _) in self.next[n].items():
                if m in came or not allowed(kind): continue
                if m not in far: far[m] = ours.off(m)
                if far[m] > REACH: continue
                step = self.f.m(n, m)
                if long + step > most: continue
                heapq.heappush(todo, (cost + step * (1 + far[m] / 40), long + step, m, n))
        if end is None: return None
        out = [end]
        while came[out[-1]] is not None: out.append(came[out[-1]])
        return out[::-1]

    def middle(self, p):
        """One line of ours for both lanes of a divided highway: between the two, not on one of them."""
        out = []
        for i, q in enumerate(p):
            a, b = p[max(0, i - 1)], p[min(len(p) - 1, i + 1)]
            vx, vy = (b[0] - a[0]) * self.f.kx, (b[1] - a[1]) * 1.1132; n = math.hypot(vx, vy)
            here = self.next.get(q, {})
            if not n or not any(d and k.removesuffix('_link') in ('motorway', 'trunk') for k, d in here.values()): out.append(q); continue
            other = None
            for m, o in self.around(q, 45):
                if m < 5: continue
                for o2, (k, d) in self.next[o].items():
                    if not d or k.removesuffix('_link') not in ('motorway', 'trunk'): continue
                    wx, wy = (o2[0] - o[0]) * self.f.kx * d, (o2[1] - o[1]) * 1.1132 * d
                    # its traffic runs against ours: the other lane
                    along = (wx * vx + wy * vy) / n / (math.hypot(wx, wy) or 1)
                    ours_d = next((dd for nb, (_, dd) in here.items() if dd and ((nb[0] - q[0]) * vx * self.f.kx + (nb[1] - q[1]) * vy * 1.1132) > 0), 0)
                    if ours_d and along * ours_d < -.9 and (other is None or m < other[0]): other = (m, o)
            out.append(((q[0] + other[1][0]) // 2, (q[1] + other[1][1]) // 2) if other else q)
        return out


def cell(job):
    roads, oneway, gaps, limits, (cx, cy), ways, out_dir = job
    f = Flat(cy)
    names = f'{cx}_{cy}'
    data = json.load(open(f'{roads}/{names}.json', encoding='utf-8'))
    near = Index(f, [(tuple(a), tuple(b)) for _, _, p in ways for a, b in zip(p, p[1:]) if a != b], 8)
    osm = None
    one = set()
    if os.path.exists(f'{oneway}/{names}.json'):
        one = {tuple(v[:4]) for v in json.load(open(f'{oneway}/{names}.json'))['o']}
    joins, added = collections.defaultdict(list), []
    if os.path.exists(f'{gaps}/{names}.json'):
        g = json.load(open(f'{gaps}/{names}.json', encoding='utf-8'))
        added = [line(a) for a in g['r']]
        j = g.get('j', [])
        for q in zip(j[::2], j[1::2]): joins[q[0] // B, q[1] // B].append(q)
    out, why, most_off = [], collections.Counter(), []
    lines = [(r, True) for r in data['r']]
    if os.path.exists(f'{limits}/{names}.json'):
        lines += [(r, False) for r in json.load(open(f'{limits}/{names}.json', encoding='utf-8'))['r']]
    done = set()
    for r, road in lines:
        kind, p = r[2], line(r)
        if len(p) < 2 or kind > 3: continue
        long = f.long(p)
        if road: why['roads'] += 1; why['km'] += long / 1000
        if (p[0], p[1], p[-1]) in done: continue
        done.add((p[0], p[1], p[-1]))
        if long < 40 or all(near.off(q) <= 8 for q in f.walk(p, 20)): continue
        if osm is None: osm = Osm(f, ways)
        segs = list(zip(p, p[1:]))
        ours = Index(f, segs, REACH)
        allowed = (lambda k: k.removesuffix('_link') in BIG) if kind == 1 else (lambda k: k != 'track') if kind == 2 else (lambda k: True)
        path = osm.path(p[0], p[-1], ours, allowed, long * 1.25 + 60)
        if not path: why['no way beside it'] += 1; continue
        key = (p[0][0], p[0][1], p[1][0] - p[0][0], p[1][1] - p[0][1])
        if key not in one: path = osm.middle(path)
        new = [p[0]] + [q for q in path if f.m(q, p[0]) > 15 and f.m(q, p[-1]) > 15] + [p[-1]]
        new = thin(f, new, 3)
        if not (long * .96 <= f.long(new) <= long * 1.2 + 40): why['another length'] += 1; continue
        theirs = Index(f, list(zip(new, new[1:])), REACH)
        if any(theirs.off(q) > REACH for q in f.walk(p, 25)): why['another road'] += 1; continue
        moved = max(ours.off(q) for q in f.walk(new, 15))
        if moved <= 8: continue
        x0, y0, x1, y1 = min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p)
        here = {q for bx in range(x0 // B, x1 // B + 1) for by in range(y0 // B, y1 // B + 1) for q in joins.get((bx, by), ())
                if road and min(f.off(q, a, b) for a, b in segs) <= 6 and f.m(q, p[0]) > 6 and f.m(q, p[-1]) > 6}
        def beside(q): return min(f.off(q, a, b) for a, b in zip(new, new[1:]))
        def repeats(a):
            """A road added from OpenStreetMap that only draws this very curve: from our line, along the true road, back to our line."""
            if any(min(f.off(x, c, d) for c, d in segs) > 6 for x in (a[0], a[-1])): return False
            w = [beside(x) for x in f.walk(a, 15)]
            return sum(x <= 5 for x in w) >= .5 * len(w)
        # An added road that joins in the middle must still meet it.
        if any(beside(q) > 5 and any(min(f.m(q, a[0]), f.m(q, a[-1])) <= 12 and not repeats(a) for a in added) for q in here):
            why['an added road joins it there'] += 1; continue
        v = [*key, *p[-1]]
        at = p[0]
        for q in new[1:-1]: v += [q[0] - at[0], q[1] - at[1]]; at = q
        out.append(v)
        if road: why['shaped'] += 1; why['shaped km'] += long / 1000; most_off.append((round(moved), p[0][1] / 1e5, p[0][0] / 1e5))
        else: why['limit lines shaped'] += 1
    # Tracks do not count: the background map hardly shows them.
    wide = Index(f, [(tuple(a), tuple(b)) for _, kind, p in ways if kind != 'track' for a, b in zip(p, p[1:]) if a != b], 30)
    shaped = {}
    for v in out:
        q = [(v[0], v[1])]
        for i in range(6, len(v), 2): q.append((q[-1][0] + v[i], q[-1][1] + v[i + 1]))
        shaped[tuple(v[:4])] = q + [(v[4], v[5])]
    hidden = []
    for r in data['r']:
        p = line(r)
        if len(p) < 2: continue
        key = (p[0][0], p[0][1], p[1][0] - p[0][0], p[1][1] - p[0][1])
        h = on_map(f, wide, shaped.get(key, p))
        if not h: continue
        hidden.append([*key] if h is True else [*key, *h])
        why['on the background map' if h is True else 'partly on it'] += 1
    sums = None
    if out or hidden:
        blob = json.dumps({'v': 1, 's': out, 'h': hidden}, separators=(',', ':')).encode()
        open(f'{out_dir}/shapes/{names}.json', 'wb').write(blob)
        sums = hashlib.sha256(blob).hexdigest()[:8]
        why['kB'] += len(blob) / 1000
    return names, sums, why, sorted(most_off, reverse=True)[:3]


if __name__ == '__main__':
    SRC, ROADS, ONEWAY, GAPS, LIMITS, OUT = sys.argv[1:7]
    only = set(sys.argv[7:])
    have = {tuple(map(int, os.path.basename(x)[:-5].split('_'))) for x in glob.glob(f'{ROADS}/*_*.json')}
    if only: have = {c for c in have if f'{c[0]}_{c[1]}' in only}
    ways, seen = collections.defaultdict(list), set()
    for file in sorted(glob.glob(os.path.join(SRC, '*.json'))):
        for d, kind, ref, name, p in json.load(open(file, encoding='utf-8')):
            if (key := (kind, *p[0], *p[-1], len(p))) in seen: continue
            seen.add(key)
            xs, ys = [q[0] for q in p], [q[1] for q in p]
            for x in range((min(xs) - 300) // CELL, (max(xs) + 300) // CELL + 1):
                for y in range((min(ys) - 300) // CELL, (max(ys) + 300) // CELL + 1):
                    if (x, y) in have: ways[x, y].append((d, kind, p))
    os.makedirs(f'{OUT}/shapes', exist_ok=True)
    jobs = [(ROADS, ONEWAY, GAPS, LIMITS, c, ways.pop(c), OUT) for c in sorted(ways)]
    sums, why, far = {}, collections.Counter(), []
    with ProcessPoolExecutor(max(2, os.cpu_count() // 2)) as ex:
        for names, s, w, off in ex.map(cell, jobs):
            if s: sums[names] = s
            why += w; far += off
    json.dump(sums, open(f'{OUT}/shapes.json', 'w'), separators=(',', ':'))
    print({k: round(v) for k, v in why.items()}, 'cells', len(sums))
    print('moved farthest (m, place):', sorted(far, reverse=True)[:8])
