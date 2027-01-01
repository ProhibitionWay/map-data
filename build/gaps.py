# Roads that OpenStreetMap has and our road files don't: gaps/<cell>.json and gaps.json (cell -> sum). Own files: another licence (ODbL) than the roads.
#   python -X utf8 -I tool/roads/gaps.py <folder with OpenStreetMap roads [dir, highway, name, ref, surface, type, access, line] as JSON> <road files> <new folder>
# Cell file: {"v":1,"n":[names],"r":[rows like the road files],"j":[x, y, ...],"o":[one-way roads like oneway/]}: j = places ON a road of the road files where an added road joins it: the app cuts that road there.
# Left out: private and closed roads, driveways, winter and ice roads, tracks without a name or a firm surface, pieces under 300 m, and whatever joins none of our roads.
import collections, glob, hashlib, json, math, os, re, sys
from concurrent.futures import ProcessPoolExecutor

CELL, B, T = 50000, 200, 100000  # cell of the files; bucket of about 220 m; tile of the work, 1 degree
STEP, SAME, ANY, TIE, SHORT = 25.0, 60.0, 25.0, 90.0, 300.0  # metres
CLOSED = {'no', 'private', 'agricultural', 'forestry', 'customers', 'delivery', 'emergency', 'permit', 'military', 'foot', 'bicycle', 'official'}
SEASON = re.compile(r'winter|\bice\b|snow|seasonal|ferry|abandon|decommission|reclaim|deactivat|old alaska|trail\b(?! (road|rd))|pipeline|cutline|seismic', re.I)
FIRM = {'asphalt', 'paved', 'concrete', 'chipseal', 'gravel', 'fine_gravel', 'compacted', 'concrete:plates'}
HARD = {'asphalt', 'paved', 'concrete', 'chipseal', 'concrete:plates'}


def kind(h, name, ref, surface, typ, access):
    """2 paved, 3 gravel, 4 minor; 0 = not for us. Never 1: whether it is a numbered highway is for the governments to say."""
    if access in CLOSED or SEASON.search(name) or surface in ('ice', 'snow', 'grass', 'mud', 'sand') or 'abandoned' in typ: return 0
    if h == 'service': return 4 if re.search(r'\b(road|rd|fsr|mainline)\b', name, re.I) and not typ else 0
    if h == 'track': return 4 if typ in ('grade1', 'grade2') or surface in FIRM or re.search(r'\b(road|rd|fsr|mainline)\b', name, re.I) and typ not in ('grade4', 'grade5') else 0
    if surface in HARD or h.split('_')[0] in ('motorway', 'trunk', 'primary', 'secondary'): return 2
    return 3


def inside(x, y):
    """Alberta, British Columbia or Saskatchewan, roughly: the extracts run a little over the borders."""
    return y < 6000000 and x > -13905000 and not (y < 4900200 and x > -12330000) and not (x > -10136000 - max(0, (y - 4900000) * .06))


def load(f):
    j = json.load(open(f, encoding='utf-8'))
    for r in j['r']:
        p = [(r[3], r[4])]
        for i in range(5, len(r) - 1, 2): p.append((p[-1][0] + r[i], p[-1][1] + r[i + 1]))
        yield p


def simple(p, tol=3.0):
    if len(p) < 3: return p
    kx = math.cos(math.radians(p[0][1] / 1e5)) * 1.1132; keep = {0, len(p) - 1}; todo = [(0, len(p) - 1)]
    while todo:
        a, b = todo.pop(); best, at = 0, -1
        dx, dy = (p[b][0] - p[a][0]) * kx, (p[b][1] - p[a][1]) * 1.1132; n = dx * dx + dy * dy
        for i in range(a + 1, b):
            x, y = (p[i][0] - p[a][0]) * kx, (p[i][1] - p[a][1]) * 1.1132; t = max(0, min(1, (x * dx + y * dy) / n)) if n else 0
            d = math.hypot(x - t * dx, y - t * dy)
            if d > best: best, at = d, i
        if best > tol: keep.add(at); todo += [(a, at), (at, b)]
    return [p[i] for i in sorted(keep)]


def length(p): return sum(math.hypot((b[0] - a[0]) * math.cos(math.radians(a[1] / 1e5)) * 1.1132, (b[1] - a[1]) * 1.1132) for a, b in zip(p, p[1:]))


def tile(job):
    """The uncovered pieces of the OpenStreetMap roads that begin in one tile: [(kind, name, dir, points, tie at start, tie at end)]."""
    (tx, ty), ways, files = job
    grid = collections.defaultdict(list)
    for f in files:
        for p in load(f):
            for i, (a, b) in enumerate(zip(p, p[1:])):
                if a == b: continue
                # every bucket the segment passes, by walking along it
                n = max(1, int(max(abs(a[0] - b[0]), abs(a[1] - b[1])) // (B // 2)) + 1)
                s = (a, b, i == 0, i == len(p) - 2)
                for q in {(int((a[0] + (b[0] - a[0]) * k / n) // B), int((a[1] + (b[1] - a[1]) * k / n) // B)) for k in range(n + 1)}: grid[q].append(s)

    def around(x, y, reach):
        kx = math.cos(math.radians(y / 1e5)) * 1.1132; bx, by = int(x // B), int(y // B); seen = set()
        for gx in (bx - 1, bx, bx + 1):
            for gy in (by - 1, by, by + 1):
                for s in grid.get((gx, gy), ()):
                    if id(s) in seen: continue
                    seen.add(id(s)); a, b = s[0], s[1]
                    dx, dy = (b[0] - a[0]) * kx, (b[1] - a[1]) * 1.1132; px, py = (x - a[0]) * kx, (y - a[1]) * 1.1132
                    n = dx * dx + dy * dy; t = max(0, min(1, (px * dx + py * dy) / n)); d = math.hypot(px - t * dx, py - t * dy)
                    if d <= reach: yield d, t, s, dx / math.sqrt(n), dy / math.sqrt(n)

    def covered(x, y, vx, vy):
        return any(d <= ANY or abs(ux * vx + uy * vy) > .87 for d, _, _, ux, uy in around(x, y, SAME))

    def tie(x, y):
        """The place on our nearest road: (point, True when that road has to be cut there)."""
        best = min(around(x, y, TIE), key=lambda o: o[0], default=None)
        if best is None: return None
        _, t, (a, b, first, last), _, _ = best
        q = (round(a[0] + (b[0] - a[0]) * t), round(a[1] + (b[1] - a[1]) * t)); kx = math.cos(math.radians(y / 1e5)) * 1.1132
        for end, is_end in ((a, first), (b, last)):
            if is_end and math.hypot((q[0] - end[0]) * kx, (q[1] - end[1]) * 1.1132) < 10: return end, False
        return q, True

    out = []
    for k, name, way, p in ways:
        kx = math.cos(math.radians(p[0][1] / 1e5)) * 1.1132; line = []  # (point, is it a node of OpenStreetMap, covered)
        for a, b in zip(p, p[1:]):
            dx, dy = (b[0] - a[0]) * kx, (b[1] - a[1]) * 1.1132; m = math.hypot(dx, dy)
            if not m: continue
            n = max(1, math.ceil(m / STEP))
            if not line: line.append((tuple(a), True, covered(a[0], a[1], dx / m, dy / m)))
            line += [((tuple(b) if i == n else (a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n)), i == n, covered(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n, dx / m, dy / m)) for i in range(1, n + 1)]
        i = 0
        while i < len(line):
            if line[i][2]: i += 1; continue
            j = i
            while j + 1 < len(line) and not line[j + 1][2]: j += 1
            pts = [q for q, node, _ in line[i:j + 1] if node]; ties = [None, None]
            if i > 0:
                ties[0] = tie(*line[i - 1][0]); pts = [ties[0][0] if ties[0] else tuple(map(round, line[i - 1][0]))] + pts
            if j + 1 < len(line):
                ties[1] = tie(*line[j + 1][0]); pts.append(ties[1][0] if ties[1] else tuple(map(round, line[j + 1][0])))
            pts = [q for z, q in enumerate(pts) if z == 0 or q != pts[z - 1]]
            if len(pts) > 1: out.append((k, name, way, pts, ties[0], ties[1]))
            i = j + 1
    return out


def main():
    src, roads, new = sys.argv[1:4]; by = collections.defaultdict(list); why = collections.Counter(); seen = set()
    for f in sorted(glob.glob(src + '/*.json')):
        for d, h, name, ref, surface, typ, access, p in json.load(open(f, encoding='utf-8')):
            k = kind(h, name, ref, surface, typ, access)
            key = (tuple(p[0]), tuple(p[-1]), len(p))  # the extracts overlap at the borders
            if not k or key in seen or not inside(*p[0]) or not inside(*p[-1]): why['left out'] += 1; continue
            seen.add(key); by[(p[0][0] // T, p[0][1] // T)].append((k, (name or ('' if re.fullmatch(r'[\d;, ]*', ref) else ref)).replace(' Rd.', ' Road').strip(), d, [tuple(q) for q in p]))
    have = {tuple(map(int, os.path.basename(f)[:-5].split('_'))): f for f in glob.glob(roads + '/*.json') if re.fullmatch(r'-?\d+_\d+\.json', os.path.basename(f))}
    jobs = []
    for (tx, ty), ways in by.items():
        xs = [q[0] for w in ways for q in w[3]]; ys = [q[1] for w in ways for q in w[3]]
        # a road belongs to the cell of its first point and can run on into the next ones
        files = [f for (x, y), f in have.items() if min(xs) // CELL - 1 <= x <= max(xs) // CELL + 1 and min(ys) // CELL - 1 <= y <= max(ys) // CELL + 1]
        if files: jobs.append(((tx, ty), ways, files))
    jobs.sort(key=lambda j: -len(j[1]) - 20000 * len(j[2]))
    with ProcessPoolExecutor(min(10, os.cpu_count() or 4)) as pool: pieces = [x for part in pool.map(tile, jobs) for x in part]
    # OpenStreetMap roads meet at shared points: cut there, or the app would not know the crossing.
    count = collections.Counter(q for x in pieces for q in set(x[3])); ends = {q for x in pieces for q in (x[3][0], x[3][-1])}
    parts = []; cut = set()
    for k, name, way, p, a, b in pieces:
        for t in (a, b):
            if t and t[1]: cut.add(t[0])
        tied = {t[0] for t in (a, b) if t}; i = 0
        for j in range(1, len(p)):
            if j == len(p) - 1 or count[p[j]] > 1 or p[j] in ends: parts.append((k, name, way, p[i:j + 1], tied)); i = j
    # Groups that hang together; one without a tie to our roads can't be reached.
    up = {}
    def root(q):
        while up.setdefault(q, q) != q: up[q] = up[up[q]]; q = up[q]
        return q
    for x in parts: up[root(x[3][0])] = root(x[3][-1])
    good = {root(q) for x in parts for q in x[4] if q in up}; size = collections.Counter()
    for x in parts: size[root(x[3][0])] += length(x[3])
    cells = collections.defaultdict(lambda: ([], [], [], [])); km = collections.Counter(); used = set()
    for k, name, way, p, tied in parts:
        r = root(p[0]); m = length(p)
        if r not in good or size[r] < SHORT: why['alone or short, pieces'] += 1; continue
        names, rows, _, one = cells[(p[0][0] // CELL, p[0][1] // CELL)]
        if name not in names: names.append(name)
        if '' not in names: names.append('')
        s = simple(p); row = [names.index(name), names.index(''), k, *s[0]]
        for a, b in zip(s, s[1:]): row += [b[0] - a[0], b[1] - a[1]]
        if way and len(s) > 1: one.append([*s[0], s[1][0] - s[0][0], s[1][1] - s[0][1], way])
        rows.append(row); km[k] += m / 1000; used |= {p[0], p[-1]}
    for q in cut & used: cells[(q[0] // CELL, q[1] // CELL)][2].extend(q)
    os.makedirs(new + '/gaps', exist_ok=True); sums = {}; total = 0
    for (x, y), (names, rows, j, one) in sorted(cells.items()):
        if (x, y) not in have: why['cell without our roads'] += 1; continue
        t = json.dumps({'v': 1, 'n': names, 'r': rows, 'j': j, 'o': one}, ensure_ascii=False, separators=(',', ':')).encode(); total += len(t)
        open(f'{new}/gaps/{x}_{y}.json', 'wb').write(t); sums[f'{x}_{y}'] = hashlib.sha256(t).hexdigest()[:8]
    json.dump(sums, open(new + '/gaps.json', 'w'), separators=(',', ':'))
    print(len(sums), 'cells', total // 1000, 'kB; km by kind', {k: round(v) for k, v in sorted(km.items())}, 'junctions', len(cut & used), dict(why))


if __name__ == '__main__': main()
